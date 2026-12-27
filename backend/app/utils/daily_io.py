"""Bounded metadata pages and local-only file handles for daily ingestion."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import stat
import time

REPARSE = 0x400
RECALL = 0x1000 | 0x40000 | 0x400000
HIDDEN = 2


def plain(path, directory=False):
    st = path.lstat()
    attrs = getattr(st, "st_file_attributes", 0)
    if attrs & (REPARSE | RECALL) or not (stat.S_ISDIR if directory else stat.S_ISREG)(st.st_mode):
        raise OSError("not_local_or_reparse")
    if not directory and (attrs & HIDDEN or st.st_nlink != 1):
        raise OSError("hidden_or_link")
    return st


def root_identity(directory):
    root = Path(directory)
    if not root.is_absolute() or root == root.parent or str(root).startswith("\\\\") or ".." in root.parts:
        raise OSError("unsafe_root")
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(root.anchor) != 3:
            raise OSError("local_volume_required")
    for ancestor in (*reversed(root.parents), root):
        st = plain(ancestor, True)
    if root.resolve(strict=True) != root or not st.st_ino:
        raise OSError("aliased_root")
    return hashlib.sha256(f"{st.st_dev}:{st.st_ino}:{os.path.normcase(root)}".encode()).hexdigest()


def check_path(root, relative, fingerprint, size, mtime_ns, fid=None):
    root = Path(root)
    if root_identity(root) != fingerprint:
        raise OSError("root_changed")
    rel = Path(relative)
    if rel.suffix.lower() in (".heic", ".heif"):
        raise OSError("excluded_format")
    if not rel.parts or rel.anchor or any(p.startswith(".") or ":" in p or p.endswith((" ", ".")) for p in rel.parts):
        raise OSError("unsafe_relative_path")
    target = root / rel
    for part in reversed(rel.parents):
        if part != Path("."):
            plain(root / part, True)
    st = plain(target)
    if (fid and os.name == "nt" and int.from_bytes(bytes.fromhex(fid), "little") != st.st_ino):
        raise OSError("source_file_identity_changed")
    if ((st.st_size, st.st_mtime_ns) != (size, mtime_ns) or target.resolve(strict=True) != target
            or st.st_mtime_ns > time.time_ns() - 2_000_000_000):
        raise OSError("source_version_changed")
    return target, st


@contextmanager
def local_handle(path, before):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        import msvcrt

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                           wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        create.restype = wintypes.HANDLE
        # Read, share read-only, OPEN_EXISTING, OPEN_NO_RECALL, OPEN_REPARSE_POINT.
        handle = create(str(path), 0x80000000, 1, None, 3, 0x00100000 | 0x00200000, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            final = kernel.GetFinalPathNameByHandleW
            final.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
            buf = ctypes.create_unicode_buffer(32768)
            n = final(handle, buf, len(buf), 0)
            if not 0 < n < len(buf) or Path(buf.value.removeprefix("\\\\?\\")) != path:
                raise OSError("source_handle_escape")
            fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            kernel.CloseHandle(wintypes.HANDLE(handle))
            raise
    else:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        actual = os.fstat(stream.fileno())
        if (not os.path.samestat(actual, before) or not os.path.samestat(plain(path), before)
                or actual.st_size != before.st_size or actual.st_mtime_ns != before.st_mtime_ns
                or getattr(actual, "st_file_attributes", 0) & (REPARSE | RECALL)):
            raise OSError("source_handle_changed")
        yield stream


def verify_jfif(stream, size):
    """Validate the exact bytes before even a duplicate may be linked."""
    from PIL import Image
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        stream.seek(0, os.SEEK_END)
        if stream.tell() != size or stream.read(1):
            raise OSError("length_changed")
        stream.seek(0)
        try:
            with Image.open(stream, formats=("JPEG",)) as im:
                if im.format != "JPEG" or getattr(im, "n_frames", 1) != 1:
                    raise OSError("jfif_not_jpeg")
                im.load()
        except (OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            raise OSError("jfif_invalid_jpeg") from exc
        stream.seek(0)


def local_digest(proof):
    target, st = check_path(**proof)
    with local_handle(target, st) as stream:
        if target.suffix.lower() == ".jfif":
            verify_jfif(stream, st.st_size)
        result = hashlib.file_digest(stream, "md5").hexdigest()
        check_path(**proof)
        return result


def page(entries, limit):
    result = []
    for _ in range(limit):
        entry = next(entries, None)
        if entry is None:
            break
        try:
            st = entry.stat(follow_symlinks=False)
            result.append((entry.name, st.st_mode, getattr(st, "st_file_attributes", 0),
                           st.st_size, st.st_mtime_ns))
        except OSError:
            result.append((entry.name, 0, 0, 0, 0))
    return result
