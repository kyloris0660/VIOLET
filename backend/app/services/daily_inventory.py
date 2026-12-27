"""Count every member once. Discovery never calls a data-read operation on the source."""
from __future__ import annotations

from collections import Counter
import hashlib
import os
from pathlib import Path
import stat
import time

from ..config import settings
from ..utils.bounded_source_io import SourceIOWorker
from ..utils.daily_handles import MAX_DEPTH, _part, cloud_tag
from ..utils.daily_io import HIDDEN, RECALL, REPARSE, plain, local_handle
from ..utils.local_library_scanner import SUPPORTED_EXTENSIONS
from .daily import digest, sql

MAX_MEMBERS = 300_000
MAX_RESPONSE_BYTES = 256_000_000
MAX_OPERATIONS = 30_000
MAX_SECONDS = 180
MAX_FILE = settings.SCAN_MAX_FILE_SIZE_MB * 1024 * 1024
DAILY_EXTENSIONS = frozenset(SUPPORTED_EXTENSIONS) | {".jfif"}


def classify(name, mode, attrs, size, ns, fid, tag, threshold):
    if not stat.S_ISDIR(mode or 0) and name.lower().endswith(".heic"):
        return "heic_excluded"
    if not mode:
        return "stat_error"
    if attrs & (HIDDEN | 4) or name.startswith("."):
        return "hidden"
    try:
        _part(name)
        name.encode("utf8")
    except (OSError, UnicodeError):
        return "bad_name"
    if not fid or not int(fid, 16):
        return "identity"
    if stat.S_ISLNK(mode) or ((tag or attrs & REPARSE) and not cloud_tag(tag)):
        return "reparse"
    if stat.S_ISDIR(mode):
        return "directory" if not attrs & (RECALL | REPARSE) and not tag else "cloud_directory"
    if not stat.S_ISREG(mode) or attrs & (64 | 256):
        return "not_file"
    suffix = Path(name).suffix.lower()
    if suffix not in DAILY_EXTENSIONS:
        return "unsupported"
    if not 0 < size <= MAX_FILE:
        return "size"
    if ns <= 0 or ns > threshold:
        return "unstable"
    return "cloud" if attrs & RECALL or cloud_tag(tag) else "local"


def inventory(directory, fingerprint, cancelled, *, seconds=60, cursor=None, worker_factory=SourceIOWorker):
    """Breadth-first pages, with explicit debts even on a partial directory.

    Never persist an OS iterator between opens. Resume by rereading the
    interrupted directory against a new cut, keeping already admitted work.
    """
    start = time.monotonic()
    cut = time.time_ns()
    counts = Counter()
    members, debts = {}, []
    todo = [("", [])]
    if cursor:
        todo = [(str(p), list(chain)) for p, chain in cursor] + todo
    visited = set()
    worker = worker_factory()
    nt = os.name == "nt"
    try:
        def call(op, *args):
            counts["ops"] += 1
            if cancelled():
                raise RuntimeError("scan_interrupted")
            left = MAX_SECONDS - (time.monotonic() - start)
            if counts["ops"] > MAX_OPERATIONS or left <= 0:
                raise TimeoutError("scan_budget")
            return worker.call(op, *args, timeout=min(10, left), cancelled=cancelled)

        if call("daily_root", str(directory)) != fingerprint:
            raise ValueError("root_changed")
        index = 0
        while index < len(todo):
            rel, lineage = todo[index]
            index += 1
            if (rel, tuple(lineage)) in visited:
                continue
            visited.add((rel, tuple(lineage)))
            depth = len(Path(rel).parts)
            if depth != len(lineage) or depth > MAX_DEPTH:
                counts["depth"] += 1
                debts.append((rel, lineage))
                continue
            try:
                if nt:
                    call("daily_open", str(directory), fingerprint, rel, lineage)
                else:
                    where = Path(directory) / rel
                    call("daily_root", str(where))
                    call("scan_open", str(where))
                while True:
                    page = call("daily_page" if nt else "scan_page")
                    if not page:
                        break
                    counts["pages"] += 1
                    for entry in page:
                        name, mode, attrs, size, ns = entry[:5]
                        fid, tag = entry[5:] if nt else (digest([rel, name, size, ns]), 0)
                        counts["listed"] += 1
                        counts["metadata_bytes"] += 96 + len(name.encode("utf-16-le","surrogatepass"))
                        if counts["listed"] > MAX_MEMBERS or counts["metadata_bytes"] > MAX_RESPONSE_BYTES:
                            raise TimeoutError("scan_budget")
                        kind = classify(name, mode, attrs, size, ns, fid, tag, cut-seconds*1_000_000_000)
                        counts[kind] += 1
                        if kind == "heic_excluded":
                            # Count only. The ephemeral key prevents an existing ledger
                            # member from being reported as absent. No path or job.
                            key = hashlib.sha256((Path(rel)/name).as_posix().encode()).hexdigest()
                            if key in members:
                                raise ValueError("relative_path_collision")
                            members[key] = {"kind":kind}
                            continue
                        if Path(name).suffix.lower() == ".jfif" and kind in ("local","cloud"):
                            counts["jfif_" + kind] += 1
                        counts["recall_marked"] += int(bool(attrs & RECALL))
                        counts["reparse_marked"] += int(bool(attrs & REPARSE))
                        if attrs & RECALL:
                            counts["marked_" + kind] += 1
                        if kind == "bad_name":
                            continue
                        current = (Path(rel)/name).as_posix()
                        key = hashlib.sha256(current.encode("utf8", "surrogatepass")).hexdigest()
                        if key in members:
                            raise ValueError("relative_path_collision")
                        counts["max_depth"] = max(counts["max_depth"], len(Path(current).parts))
                        if kind == "directory":
                            if depth < MAX_DEPTH:
                                todo.append((current, lineage+[fid]))
                            else:
                                counts["depth"] += 1
                                debts.append((current, lineage+[fid]))
                        elif kind in ("cloud_directory", "stat_error"):
                            counts["incomplete_members"] += 1
                        members[key] = dict(rel=current, ns=ns, size=size, fid=fid, tag=tag, attrs=attrs,
                                            lineage=lineage, kind=kind)
            except (OSError, TimeoutError) as exc:
                if cancelled():
                    raise RuntimeError("scan_interrupted") from exc
                debts.append((rel, lineage))
                worker.close()
                if isinstance(exc, TimeoutError):
                    counts["budget_stop"] += 1
                    debts.extend(todo[index:])
                    break
                counts["directory_error"] += 1
        if cancelled():
            raise RuntimeError("scan_interrupted")
        if worker.call("daily_root", str(directory),timeout=10,cancelled=cancelled) != fingerprint:
            raise ValueError("root_changed")
    finally:
        worker.close()
    counts["unscanned"] = len(debts) + counts["incomplete_members"]
    counts["source_payload_bytes"] = 0
    return cut, counts, members, debts


def ledger(db, root_id):
    records = {i["h"]: dict(i) for i in sql(db, """
        SELECT d.id,d.relative_path_hash h,d.file_size,d.mtime_ns,d.media_id,d.import_status,d.failure_reason,
          d.metadata_json->>'current_source_version_pending' pending,d.content_hash,
          d.metadata_json->'manual_sync_recovery' recovery, d.first_seen_at,
          m.path,m.thumbnail_path,m.hash,m.file_size app_size
        FROM blombooru_dynamic_source_items d LEFT JOIN blombooru_media m ON m.id=d.media_id
        WHERE d.source_root_id=:rid""", rid=root_id).mappings()}
    for event in sql(db, """SELECT d.relative_path_hash h,x.sync_run_id,x.current_metadata_json->>'file_size' sz,
              x.current_metadata_json->>'mtime_ns' ns,x.created_at,x.reason
            FROM blombooru_dynamic_sync_run_items x JOIN blombooru_dynamic_source_items d ON d.id=x.source_item_id
            WHERE d.source_root_id=:rid AND x.action IN ('import','retry_source','attempt')
            AND (x.item_state='attempt_in_progress' OR (x.item_state='failed' AND x.reason IN
            ('read_timeout','read_error','copy_read_error','copied_image_decode','attempt_in_progress')))
            ORDER BY x.id""", rid=root_id).mappings():
        records[event["h"]].setdefault("attempts", []).append(dict(event))
    return records


def previous(old, member):
    if not old:
        return 0, False
    rec = old.get("recovery") or {}
    version = dict(file_size=member["size"], mtime_ns=member["ns"])
    same = rec.get("file_version") == version
    ids = {x["sync_run_id"] for x in old.get("attempts", [])
           if (x["sz"], x["ns"]) == (str(member["size"]), str(member["ns"]))}
    if same:
        ids.update(rec.get("version_failure_run_ids") or [])
    blocked = same and rec.get("disposition") in ("deferred_diagnosis", "ignored", "terminal")
    return len(ids), blocked


def asset(storage, rel, group):
    path = Path(rel or "")
    if (path.anchor or path.parts[:2] != ("media", group) or len(path.parts) < 3
            or any(_part(part) != part for part in path.parts)):
        raise OSError("bad_asset")
    root = Path(storage)
    for parent in reversed(path.parents):
        plain(root / parent, directory=True)
    return root / path


def asset_metadata(storage, cancelled):
    """Two flat, app-owned metadata listings. No payload reads on steady-state scans."""
    index = {}
    for group in ("original", "thumbnails"):
        folder = asset(storage, "media/"+group+"/bulk", group).parent
        with os.scandir(folder) as entries:
            for pos, entry in enumerate(entries):
                if pos % 1024 == 0 and (cancelled() or pos >= MAX_MEMBERS):
                    raise RuntimeError("scan_interrupted")
                try:
                    st = entry.stat(follow_symlinks=False)
                    if stat.S_ISREG(st.st_mode) and not getattr(st,"st_file_attributes",0) & (RECALL | REPARSE):
                        index["media/"+group+"/"+entry.name] = st.st_size
                except OSError:
                    continue
    return index


def verified_copy(old, storage, *, hashes=None, index=None):
    if not old or not old["media_id"]:
        return "unbound"
    if (not old["path"] or not old["hash"] or old["content_hash"] not in (None, old["hash"])
            or old["import_status"] not in ("imported", "skipped") or old["pending"] == "true"):
        return "binding_review"
    if (index is not None and hashes is None and old["path"] in index and old["thumbnail_path"] in index
            and old["path"].startswith("media/original/") and old["thumbnail_path"].startswith("media/thumbnails/")):
        return ("valid" if index[old["path"]] == old["app_size"] and old["app_size"] > 0
                and index[old["thumbnail_path"]] > 0 else "asset_review")
    try:
        target = asset(storage, old["path"], "original")
        thumb = asset(storage, old["thumbnail_path"], "thumbnails")
        try:
            st = plain(target)
        except FileNotFoundError:
            return "missing"
        if st.st_size != old["app_size"] or not st.st_size:
            return "copy_review"
        if not plain(thumb).st_size:
            return "thumb_review"
        if hashes is not None:
            key = (str(target), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
            if key not in hashes:
                with local_handle(target, st) as stream:
                    hashes[key] = hashlib.file_digest(stream, "md5").hexdigest()
            if old["hash"] != hashes[key]:
                return "copy_review"
        return "valid"
    except OSError:
        return "asset_review"


def verdict(m, old, copy, live=None):
    """Mutually exclusive reasons. Size/time never authorize another path."""
    if m["kind"] not in ("local","cloud"):
        return m["kind"]
    same = bool(old and (old["file_size"], old["mtime_ns"]) == (m["size"], m["ns"]))
    if m["kind"]=="cloud" and old and (copy!="valid" or not same):
        attempts,blocked=previous(old,m)
        if attempts>=3 or blocked:
            return "exhausted" if attempts>=3 else "manual_hold"
    if live and (live["size_bytes"], live["mtime_ns"]) == (m["size"], m["ns"]):
        trusted = live["facts"].get("fid")
        if trusted and trusted != m["fid"]:
            if m["kind"]=="cloud" and copy=="valid":
                return "identity_review"
            return "changed"
    if old and old["media_id"]:
        if not old["file_size"] or not old["mtime_ns"]:
            return "identity_review"
        if not same:
            if m["kind"] == "cloud" and old["file_size"] == m["size"] and copy == "valid":
                # An old mtime alone doesn't distinguish cloud eviction and a replacement.
                return "identity_review"
            return "changed"
        if copy == "valid" and old["app_size"] == m["size"]:
            return "reuse"
        return "restore" if copy == "missing" else "binding_review"
    attempts, blocked = previous(old, m)
    # A naturally ready local file has no recall cost. It may recover a prior
    # transport failure, but never override a manual ignore or a decode rejection.
    if (m["kind"] == "local" and old and old.get("recovery")
            and old["recovery"].get("disposition") == "deferred_diagnosis"
            and old.get("failure_reason") in ("read_error","read_timeout")):
        return "ready_again"
    if attempts >= 3 or blocked:
        return "exhausted" if attempts >= 3 else "manual_hold"
    return "historical_gap" if old else "unregistered"
