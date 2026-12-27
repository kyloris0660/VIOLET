"""No-recall inventory and single-version Cloud Files reads on Windows.

The directory ABI and bounds checks match scripts/fl1_i2_source_backends.py.
Keep every ancestor open without FILE_SHARE_DELETE until the last check.
No pin, dehydrate, write, timestamp or reparse mutation on source handles.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import stat
import struct
import time
import warnings

from .daily_io import HIDDEN, RECALL, REPARSE, plain, root_identity

FILE_ATTRIBUTE_REPARSE_POINT = 0x400
FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
FILE_ID_INFO_CLASS = 0x12
FILE_ID_EXTD_DIRECTORY_INFO_CLASS = 0x13
FILE_ID_EXTD_DIRECTORY_RESTART_INFO_CLASS = 0x14
FILE_BASIC_INFO_CLASS = 0
FILE_STANDARD_INFO_CLASS = 1
FILE_ATTRIBUTE_TAG_INFO_CLASS = 9
ERROR_NO_MORE_FILES = 18
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
OBJ_CASE_INSENSITIVE = 0x40
OBJ_DONT_REPARSE = 0x1000
FILE_OPEN = 1
FILE_SYNCHRONOUS_IO_NONALERT = 0x20
FILE_DIRECTORY_FILE = 0x01
FILE_NON_DIRECTORY_FILE = 0x40
FILE_OPEN_REPARSE_POINT = 0x00200000
FILE_OPEN_NO_RECALL = 0x00400000


class FILE_ID_128(ctypes.Structure):
    _fields_ = [("Identifier", ctypes.c_ubyte * 16)]


class FILE_ID_INFO(ctypes.Structure):
    _fields_ = [("VolumeSerialNumber", ctypes.c_ulonglong), ("FileId", FILE_ID_128)]


class FILE_BASIC_INFO(ctypes.Structure):
    _fields_ = [("CreationTime", ctypes.c_longlong), ("LastAccessTime", ctypes.c_longlong), ("LastWriteTime", ctypes.c_longlong), ("ChangeTime", ctypes.c_longlong), ("FileAttributes", wintypes.DWORD)]


class FILE_STANDARD_INFO(ctypes.Structure):
    _fields_ = [("AllocationSize", ctypes.c_longlong), ("EndOfFile", ctypes.c_longlong), ("NumberOfLinks", wintypes.DWORD), ("DeletePending", ctypes.c_ubyte), ("Directory", ctypes.c_ubyte)]


class FILE_ATTRIBUTE_TAG_INFO(ctypes.Structure):
    _fields_ = [("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD)]


class FILE_ID_EXTD_DIR_INFO(ctypes.Structure):
    _fields_ = [("NextEntryOffset", wintypes.ULONG), ("FileIndex", wintypes.ULONG), ("CreationTime", ctypes.c_longlong), ("LastAccessTime", ctypes.c_longlong), ("LastWriteTime", ctypes.c_longlong), ("ChangeTime", ctypes.c_longlong), ("EndOfFile", ctypes.c_longlong), ("AllocationSize", ctypes.c_longlong), ("FileAttributes", wintypes.ULONG), ("FileNameLength", wintypes.ULONG), ("EaSize", wintypes.ULONG), ("ReparsePointTag", wintypes.ULONG), ("FileId", FILE_ID_128), ("FileName", wintypes.WCHAR * 1)]


def _validated_next_entry_offset(
    *,
    current_offset: int,
    next_entry_offset: int,
    file_name_length: int,
    buffer_size: int,
) -> int | None:
    if next_entry_offset == 0:
        return None
    minimum = FILE_ID_EXTD_DIR_INFO.FileName.offset + file_name_length
    if next_entry_offset % 8 or next_entry_offset < minimum:
        raise OSError("same_handle_record_out_of_bounds")
    new_offset = current_offset + next_entry_offset
    if new_offset <= current_offset or new_offset >= buffer_size:
        raise OSError("same_handle_record_out_of_bounds")
    return new_offset


class UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT), ("Buffer", wintypes.LPWSTR)]


class OBJECT_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Length", wintypes.ULONG), ("RootDirectory", wintypes.HANDLE), ("ObjectName", ctypes.POINTER(UNICODE_STRING)), ("Attributes", wintypes.ULONG), ("SecurityDescriptor", wintypes.LPVOID), ("SecurityQualityOfService", wintypes.LPVOID)]


class IO_STATUS_BLOCK_UNION(ctypes.Union):
    _fields_ = [("Status", wintypes.LONG), ("Pointer", wintypes.LPVOID)]


class IO_STATUS_BLOCK(ctypes.Structure):
    _anonymous_ = ("Result",)
    _fields_ = [("Result", IO_STATUS_BLOCK_UNION), ("Information", ctypes.c_size_t)]


MAX_DEPTH = 32
BLOCK = 1024 * 1024


def cloud_tag(tag):
    return tag & 0xFFFF0FFF == 0x9000001A


def _part(name):
    reserved = getattr(os.path, "isreserved", lambda n: Path(n).is_reserved())
    if (not name or name.startswith(".") or name.endswith((" ", ".")) or
            any(c in name for c in "\0:\\/") or reserved(name)):
        raise OSError("unsafe_component")
    return name


def _filetime(t):
    return (t - 116444736000000000) * 100


def _check(v, reason):
    if not v:
        raise OSError(reason)


class Win:
    def __init__(self):
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.ntdll = ctypes.WinDLL("ntdll")
        self._configure()
        self.create = self.kernel32.CreateFileW
        self.create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
        self.create.restype = wintypes.HANDLE
        self.ntdll.RtlNtStatusToDosError.argtypes = (wintypes.LONG,)
        self.ntdll.RtlNtStatusToDosError.restype = wintypes.ULONG

    def _configure(self) -> None:
        self.kernel32.GetFileInformationByHandleEx.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
        self.kernel32.GetFileInformationByHandleEx.restype = wintypes.BOOL
        self.kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.kernel32.CloseHandle.restype = wintypes.BOOL
        self.kernel32.ReadFile.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID)
        self.kernel32.ReadFile.restype = wintypes.BOOL
        self.ntdll.NtCreateFile.argtypes = (ctypes.POINTER(wintypes.HANDLE), wintypes.ULONG, ctypes.POINTER(OBJECT_ATTRIBUTES), ctypes.POINTER(IO_STATUS_BLOCK), ctypes.POINTER(ctypes.c_longlong), wintypes.ULONG, wintypes.ULONG, wintypes.ULONG, wintypes.ULONG, wintypes.LPVOID, wintypes.ULONG)
        self.ntdll.NtCreateFile.restype = wintypes.LONG

    def _query(self, handle: int, information_class: int, structure: type[ctypes.Structure]) -> ctypes.Structure:
        value = structure()
        if not self.kernel32.GetFileInformationByHandleEx(handle, information_class, ctypes.byref(value), ctypes.sizeof(value)):
            raise OSError("source_handle_observation_failed")
        return value

    def relative(self, stack, parent, name, *, directory=True, listing=False, data=False, cloud=False):
        _part(name)
        buf = ctypes.create_unicode_buffer(name)
        n = ctypes.sizeof(buf) - 2
        _check(0 < n <= 510, "name_length")
        value = UNICODE_STRING(n, n+2, ctypes.cast(buf, wintypes.LPWSTR))
        attr = OBJECT_ATTRIBUTES(ctypes.sizeof(OBJECT_ATTRIBUTES), parent, ctypes.pointer(value),
                                 OBJ_CASE_INSENSITIVE | (0 if cloud and data else OBJ_DONT_REPARSE), None, None)
        out = wintypes.HANDLE()
        ios = IO_STATUS_BLOCK()
        # Metadata opens never ask for FILE_READ_DATA. A data open is allowed
        # only after the metadata handle below pins the exact same object.
        access = 0x100080 | int(listing or data)
        opts = FILE_DIRECTORY_FILE if directory else FILE_NON_DIRECTORY_FILE
        opts |= FILE_SYNCHRONOUS_IO_NONALERT
        if not (data and cloud):
            # FILE_DIRECTORY_FILE rejects FILE_OPEN_NO_RECALL on NTFS.
            # Pin ordinary ancestors with OBJ_DONT_REPARSE, never list a cloud directory.
            opts |= FILE_OPEN_REPARSE_POINT | (0 if directory else FILE_OPEN_NO_RECALL)
        status = self.ntdll.NtCreateFile(ctypes.byref(out), access, ctypes.byref(attr), ctypes.byref(ios),
                                         None, 0, 1 if data else 3, FILE_OPEN, opts, None, 0)
        if status < 0:
            raise ctypes.WinError(self.ntdll.RtlNtStatusToDosError(status))
        stack.callback(self.kernel32.CloseHandle, out)
        return out

    def info(self, handle):
        i = self._query(handle, FILE_ID_INFO_CLASS, FILE_ID_INFO)
        b = self._query(handle, FILE_BASIC_INFO_CLASS, FILE_BASIC_INFO)
        s = self._query(handle, FILE_STANDARD_INFO_CLASS, FILE_STANDARD_INFO)
        t = self._query(handle, FILE_ATTRIBUTE_TAG_INFO_CLASS, FILE_ATTRIBUTE_TAG_INFO)
        _check(i.VolumeSerialNumber and any(i.FileId.Identifier) and not s.DeletePending, "file_identity")
        return dict(volume=i.VolumeSerialNumber, fid=bytes(i.FileId.Identifier).hex(), attrs=b.FileAttributes,
                    tag=t.ReparseTag, ns=_filetime(b.LastWriteTime), size=s.EndOfFile, links=s.NumberOfLinks,
                    directory=bool(s.Directory))

    def cf(self, handle, op):
        fn = getattr(ctypes.WinDLL("cldapi"), op)
        fn.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
                       ctypes.POINTER(wintypes.DWORD))
        fn.restype = wintypes.LONG
        result = ctypes.create_string_buffer(16384)
        used = wintypes.DWORD()
        hr = fn(handle, 1, result, len(result), ctypes.byref(used))
        if hr < 0:
            raise OSError("cf_metadata_%08x" % (hr & 0xffffffff))
        _check(0 < used.value <= len(result), "cf_length")
        return result.raw[:used.value]

    def provider(self, handle):
        raw = self.cf(handle, "CfGetSyncRootInfoByHandle")
        _check(len(raw) >= 1056 and any(raw[:8]), "sync_root")
        name = raw[28:540].decode("utf-16-le").split("\0", 1)[0].lower()
        length = struct.unpack_from("<I", raw, 1052)[0]
        _check(1056 + length <= len(raw), "sync_root_metadata")
        status = struct.unpack_from("<I", raw, 24)[0]
        return dict(icloud="icloud" in name or "apple" in name, sync=raw[:8].hex(), status=status,
                    key=hashlib.sha256(raw[:8] + raw[28:540] + raw[1056:1056+length]).hexdigest())

    def placeholder(self, handle, fid, provider):
        raw = self.cf(handle, "CfGetPlaceholderInfo")
        _check(len(raw) >= 60 and raw[40:48].hex() == fid[:16] and raw[48:56].hex() == provider["sync"],
               "cloud_file_identity")
        n = struct.unpack_from("<I", raw, 56)[0]
        _check(0 < n <= 4096 and n + 60 <= len(raw), "cloud_file_revision")
        return dict(revision=hashlib.sha256(raw[60:60+n]).hexdigest(), on_disk=int.from_bytes(raw[:8], "little"),
                    pin=int.from_bytes(raw[32:36], "little"), synced=int.from_bytes(raw[36:40], "little") == 1)

    @contextmanager
    def directory(self, directory, fingerprint, relative="", *, listing=False, lineage=()):
        directory = Path(directory)
        _check(root_identity(directory) == fingerprint, "root_changed")
        with ExitStack() as stack:
            parent = self.create(directory.anchor, 0x80, 3, None, 3, 0x02300000, None)
            if parent == INVALID_HANDLE_VALUE:
                raise ctypes.WinError(ctypes.get_last_error())
            stack.callback(self.kernel32.CloseHandle, parent)
            volume = self.info(parent)["volume"]
            parts = directory.parts[1:]
            below = Path(relative)
            _check(not below.anchor and len(below.parts) <= MAX_DEPTH and len(below.parts) == len(lineage),
                   "invalid_lineage")
            names = parts + below.parts
            for j, name in enumerate(names):
                parent = self.relative(stack, parent, name, listing=listing and j == len(names)-1)
                d = self.info(parent)
                _check(d["directory"] and d["volume"] == volume and not d["attrs"] & (RECALL | REPARSE)
                       and not d["tag"], "unsafe_ancestor")
                if j == len(parts)-1:
                    st = plain(directory, True)
                    _check(st.st_dev == volume and st.st_ino == int.from_bytes(bytes.fromhex(d["fid"]), "little")
                           and root_identity(directory) == fingerprint, "root_replaced")
                if j >= len(parts):
                    _check(not d["attrs"] & HIDDEN and d["fid"] == lineage[j-len(parts)], "ancestor_changed")
            yield stack, parent, volume

    def pages(self, *args, **kwargs):
        with self.directory(*args, **kwargs, listing=True) as (_, parent, _):
            mode = FILE_ID_EXTD_DIRECTORY_RESTART_INFO_CLASS
            buf = ctypes.create_string_buffer(65536)
            while True:
                ctypes.memset(buf, 0, len(buf))
                if not self.kernel32.GetFileInformationByHandleEx(parent, mode, buf, len(buf)):
                    code = ctypes.get_last_error()
                    if code == ERROR_NO_MORE_FILES:
                        return
                    raise ctypes.WinError(code)
                mode = FILE_ID_EXTD_DIRECTORY_INFO_CLASS
                offset = 0
                page = []
                while offset is not None:
                    _check(offset + ctypes.sizeof(FILE_ID_EXTD_DIR_INFO) <= len(buf), "directory_record")
                    record = FILE_ID_EXTD_DIR_INFO.from_buffer(buf, offset)
                    n = int(record.FileNameLength)
                    start = offset + FILE_ID_EXTD_DIR_INFO.FileName.offset
                    _check(0 < n <= 510 and n % 2 == 0 and start+n <= len(buf), "name_bounds")
                    name = buf[start:start+n].decode("utf-16-le", errors="surrogatepass")
                    if name not in (".", ".."):
                        attr = record.FileAttributes
                        page.append((name, stat.S_IFDIR if attr & 16 else stat.S_IFREG, attr, record.EndOfFile,
                                     _filetime(record.LastWriteTime), bytes(record.FileId.Identifier).hex(),
                                     record.ReparsePointTag if attr & REPARSE else 0))
                    offset = _validated_next_entry_offset(current_offset=offset, next_entry_offset=record.NextEntryOffset,
                                                           file_name_length=n, buffer_size=len(buf))
                if page:
                    yield page

    def verify(self, parent, handle, spec, volume, *, fresh=False):
        meta = self.info(handle)
        _check(meta["volume"] == volume and not meta["directory"] and meta["links"] == 1
               and not meta["attrs"] & (HIDDEN | 4 | 64 | 256) and
               all(meta[k] == spec[k] for k in ("fid", "ns", "size")), "file_changed")
        if meta["attrs"] & REPARSE or meta["tag"]:
            _check(cloud_tag(meta["tag"]), "untrusted_tag")
        provider = self.provider(handle)
        _check(provider["icloud"] and provider["key"] == spec["provider"], "provider_mismatch")
        if fresh:
            _check(0 < provider["status"] < 64, "provider_offline")
        cf = self.placeholder(handle, meta["fid"], provider)
        _check(cf["synced"] and (not spec.get("revision") or cf["revision"] == spec["revision"]),
               "cloud_revision_changed")
        return dict(**cf, attrs=meta["attrs"], tag=meta["tag"], status=provider["status"])

    @contextmanager
    def guarded(self, spec, *, fresh=False):
        rel = Path(spec["rel"])
        _check(rel.suffix.lower() not in (".heic",".heif"), "excluded_format")
        with self.directory(spec["root"], spec["fingerprint"], rel.parent, lineage=spec["lineage"]) as (
                stack, parent, volume):
            pin = self.relative(stack, parent, rel.name, directory=False)
            proof = self.verify(parent, pin, spec, volume, fresh=fresh)
            yield stack, parent, pin, volume, proof

    def preview(self, spec):
        with self.guarded(spec) as (_, _, _, _, meta):
            return meta

    def pull(self, spec, folder, identity, *, bound):
        _check(0 < spec["size"] <= bound and spec.get("revision") and spec["ns"] < time.time_ns()-2_000_000_000,
               "invalid_length")
        _check(root_identity(folder) == identity, "private_stage_changed")
        with self.guarded(spec, fresh=True) as (stack, parent, pin, volume, before):
            data = self.relative(stack, parent, Path(spec["rel"]).name, directory=False, data=True, cloud=True)
            self.verify(parent, data, spec, volume)
            target = Path(folder) / _part(Path(spec["rel"]).name)
            buf = ctypes.create_string_buffer(BLOCK)
            got = wintypes.DWORD()

            def read(n):
                if not self.kernel32.ReadFile(data, buf, n, ctypes.byref(got), None):
                    raise ctypes.WinError(ctypes.get_last_error())
                return buf.raw[:got.value]

            result = whole(read, target, spec["size"])
            after = self.verify(parent, pin, spec, volume)
            _check(before["pin"] == after["pin"] and after["on_disk"] >= spec["size"]
                   and root_identity(folder) == identity, "cache_incomplete")
            return dict(result, before=before, after=after)


def timestamp_stage(folder, fingerprint, name, ns):
    """Apply the source mtime only to a non-linked regular file in our private stage."""
    folder=Path(folder)
    _check(folder.parent.name=="daily-stage-v274" and folder.parent.parent.name=="data"
           and len(folder.name)==32 and all(c in "0123456789abcdef" for c in folder.name),
           "invalid_stage")
    target=folder/_part(name)
    st=plain(target)
    win=Win()
    with win.directory(folder,fingerprint) as (stack,parent,volume):
        handle=win.create(str(target),0x180,1,None,3,FILE_OPEN_REPARSE_POINT|0x00100000,None)
        if handle==INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        stack.callback(win.kernel32.CloseHandle,handle)
        d=win.info(handle)
        _check(not d["directory"] and d["links"]==1 and not d["tag"] and not d["attrs"] & (RECALL|REPARSE)
               and volume==d["volume"]==st.st_dev and int.from_bytes(bytes.fromhex(d["fid"]),"little")==st.st_ino
               and os.path.samestat(plain(target),st) and root_identity(folder)==fingerprint,"private_stage_changed")
        stamp=ctypes.c_ulonglong(ns//100+116444736000000000)
        op=win.kernel32.SetFileTime
        op.argtypes=(wintypes.HANDLE,wintypes.LPVOID,wintypes.LPVOID,wintypes.LPVOID)
        op.restype=wintypes.BOOL
        if not op(handle,None,None,ctypes.byref(stamp)):
            raise ctypes.WinError(ctypes.get_last_error())
    _check(plain(target).st_mtime_ns==ns,"stage_time")


def whole(read, target, size):
    """Stage exactly one private copy. Never pass source write handles to a codec."""
    from PIL import Image
    _check(target.suffix.lower() not in (".heic",".heif"), "excluded_format")
    md5 = hashlib.md5(usedforsecurity=False)
    sha = hashlib.sha256()
    with target.open("xb") as stream:
        remaining = size
        while remaining:
            chunk = read(min(remaining, BLOCK))
            _check(0 < len(chunk) <= min(remaining, BLOCK), "partial_read")
            stream.write(chunk)
            md5.update(chunk)
            sha.update(chunk)
            remaining -= len(chunk)
        _check(read(1) == b"", "length_changed")
        stream.flush()
        os.fsync(stream.fileno())
    _check(plain(target).st_size == size, "stage_length")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        if target.suffix.lower() == ".jfif":
            from .daily_io import verify_jfif
            with target.open("rb") as stream:
                verify_jfif(stream, size)
        with Image.open(target) as im:
            _check(im.format in {"JPEG", "PNG", "GIF", "WEBP", "BMP", "TIFF", "AVIF"}, "not_image")
            im.verify()
        with Image.open(target) as im:
            pixels = 0
            frames = getattr(im, "n_frames", 1)
            _check(0 < frames <= 1024, "frame_count")
            for j in range(frames):
                im.seek(j)
                pixels += im.width * im.height
                _check(0 < pixels <= 250_000_000, "pixel_limit")
                im.load()
        with target.open("rb") as f:
            _check(hashlib.file_digest(f, "sha256").digest() == sha.digest(), "stage_changed")
    return dict(length=size, md5=md5.hexdigest(), sha256=sha.hexdigest(), eof=True, decoded=frames)


def root_provider(directory, fingerprint):
    win = Win()
    with win.directory(directory, fingerprint) as (_, handle, volume):
        return dict(win.provider(handle), volume=volume)
