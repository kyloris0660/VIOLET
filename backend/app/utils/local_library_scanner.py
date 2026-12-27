import json
import multiprocessing
import os
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session

from ..config import settings
from ..models import Media, ScanJob, ScanJobMedia
from ..schemas import RatingEnum
from .logger import logger
from .media_helpers import get_unique_filename
from .media_processor import calculate_file_hash
from .cloud_files import (
    FILE_ATTRIBUTE_HIDDEN as _FILE_ATTRIBUTE_HIDDEN,
)
from ..services.source_ingestion_gate import SourceIngestionGate

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

SKIP_EXTENSIONS = {".icloud"}

MAX_FAILED_REPORT = 50

_PROGRESS_FLUSH_INTERVAL = 10

_BLOCKED_DIR_NAMES = {"venv", "data", "media", "storage", ".git", "__pycache__"}

_SKIP_REASON_STAT_MAP = {
    "icloud_placeholder": "skipped_cloud_placeholder",
    "cloud_placeholder": "skipped_cloud_placeholder",
    "zero_byte_file": "skipped_zero_byte",
    "hidden": "skipped_hidden",
    "too_large": "skipped_too_large",
}


# ---------------------------------------------------------------------------
# Robust error conversion helpers (Fix C)
# ---------------------------------------------------------------------------

def _exception_to_message(exc: Exception, *, max_length: int = 2000) -> str:
    """Convert any exception to a safe, loggable string.

    Handles HTTPException.detail being str, list, tuple, or dict without
    crashing.  The result is always a plain string, truncated to
    *max_length* characters.
    """
    raw: object = str(exc)

    if hasattr(exc, "detail"):
        raw = exc.detail  # type: ignore[union-attr]

    if isinstance(raw, str):
        msg = raw
    elif isinstance(raw, (list, tuple)):
        try:
            msg = json.dumps(raw, ensure_ascii=False, default=str)
        except Exception:
            msg = "; ".join(str(item) for item in raw)
    elif isinstance(raw, dict):
        try:
            msg = json.dumps(raw, ensure_ascii=False, default=str)
        except Exception:
            msg = str(raw)
    else:
        msg = str(raw)

    return msg[:max_length] if len(msg) > max_length else msg


def _is_duplicate_error(message: str) -> bool:
    """Return True if *message* indicates a duplicate/already-exists error.

    Expects a plain string (use ``_exception_to_message`` first).
    """
    lower = message.lower()
    return "duplicate" in lower or "already exists" in lower


def _hash_file_in_subprocess(file_path: str, conn):
    """Target function for subprocess-based hash calculation.

    Sends result via a multiprocessing.Connection (Pipe child end).
    """
    import hashlib
    try:
        hash_md5 = hashlib.md5()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        conn.send(("ok", hash_md5.hexdigest()))
    except Exception as e:
        from .source_read_diagnostics import exception_detail
        conn.send(("error", exception_detail(e, stage="source_hash")))
    finally:
        conn.close()


def _calculate_file_hash_with_timeout(file_path: Path, timeout_sec: int) -> tuple:
    """Return a hash or stable string reason carrying private worker diagnostics."""
    from .source_read_diagnostics import SourceReadReason
    status, value = _calculate_file_hash_result(file_path, timeout_sec)
    if status == "ok":
        return status, value
    return status, SourceReadReason("read_timeout" if status == "timeout" else "read_error", value)


def _calculate_file_hash_result(file_path: Path, timeout_sec: int) -> tuple:
    """Calculate file hash with hard timeout via subprocess.

    Uses multiprocessing.Pipe for reliable result delivery — unlike Queue,
    Pipe.recv() is synchronous once the child has exited and closed its end,
    so there is no feeder-thread race condition.

    The private result is a hash on success or structured diagnostics on failure.
    """
    import time
    from .source_read_diagnostics import worker_detail
    started = time.monotonic()
    parent_conn, child_conn = multiprocessing.Pipe(duplex=False)
    proc = multiprocessing.Process(
        target=_hash_file_in_subprocess,
        args=(str(file_path), child_conn),
        daemon=True,
    )
    try:
        proc.start()
    except Exception as exc:
        from .source_read_diagnostics import exception_detail
        parent_conn.close()
        child_conn.close()
        return ("error", worker_detail({**exception_detail(exc, stage="hash_worker_start"),
            "shared_dependency": "source_worker_start"}, stage="hash_worker_start", status="start_failed",
            started=started, timeout=timeout_sec, exitcode=None))
    child_conn.close()

    proc.join(timeout=timeout_sec)

    if proc.is_alive():
        proc.terminate()
        proc.join(timeout=5)
        if proc.is_alive():
            proc.kill()
            proc.join(timeout=2)
        parent_conn.close()
        return ("timeout", worker_detail(None, stage="source_hash", status="timeout", started=started, timeout=timeout_sec, exitcode=proc.exitcode))

    try:
        if parent_conn.poll(timeout=2.0):
            status, value = parent_conn.recv()
            parent_conn.close()
            if status != "ok":
                value = worker_detail(value, stage="source_hash", status=status, started=started, timeout=timeout_sec, exitcode=proc.exitcode)
            return (status, value)
        else:
            parent_conn.close()
            return ("error", worker_detail(None, stage="source_hash", status="no_result", started=started, timeout=timeout_sec, exitcode=proc.exitcode))
    except (EOFError, OSError):
        parent_conn.close()
        return ("error", worker_detail(None, stage="source_hash", status="no_result", started=started, timeout=timeout_sec, exitcode=proc.exitcode))


def _is_cloud_only(file_path: Path) -> bool:
    from .bounded_source_io import _local, source_io
    if getattr(_local, "worker", None) is not None:
        return source_io("cloud_only", str(file_path))
    return _is_cloud_only_unbounded(file_path)


def _is_cloud_only_unbounded(file_path: Path) -> bool:
    """Check if a file is cloud-only (not locally hydrated) on Windows.

    Uses the shared Source Ingestion Gate, which delegates to Cloud Files
    metadata helpers without opening or hydrating file contents.
    """
    gate = SourceIngestionGate.evaluate_path_source(
        file_path,
        safe_label=file_path.name,
        hydration_policy_enabled=False,
    )
    return gate.blocked and gate.reason.startswith("cloud_")


def _is_hidden(file_path: Path) -> bool:
    """Check if a file is hidden (dotfile or Windows hidden attribute)."""
    if file_path.name.startswith("."):
        return True
    if os.name == "nt":
        try:
            import ctypes
            attrs = ctypes.windll.kernel32.GetFileAttributesW(str(file_path))
            if attrs != -1 and (attrs & _FILE_ATTRIBUTE_HIDDEN):
                return True
        except Exception:
            pass
    return False


def validate_scan_paths(paths: List[Path]) -> Optional[str]:
    """Return an error message if any path is unsafe, else None."""
    base = settings.BASE_DIR.resolve()
    blocked = [base / n for n in _BLOCKED_DIR_NAMES]
    blocked.append(base)

    for p in paths:
        try:
            from .bounded_source_io import source_resolve
            resolved = source_resolve(p)
        except OSError:
            continue
        for b in blocked:
            try:
                if resolved == b or resolved.is_relative_to(b):
                    return f"Refused to scan project-internal path: {p}"
            except (ValueError, TypeError):
                pass
    return None


def _is_scannable_file(file_path: Path, *, hydrated_only: bool = True) -> str | None:
    from .bounded_source_io import _local, source_io
    if getattr(_local, "worker", None) is not None:
        return source_io("scannable", str(file_path), hydrated_only, settings.SCAN_MAX_FILE_SIZE_MB * 1024 * 1024)
    return _is_scannable_file_unbounded(file_path, hydrated_only=hydrated_only)


def _is_scannable_file_unbounded(file_path: Path, *, hydrated_only: bool = True, max_bytes=None, daily=False) -> str | None:
    """Return None if the file is scannable, or a skip-reason string."""
    if file_path.is_symlink():
        return "symlink"

    if not file_path.is_file():
        return "not_a_file"

    if _is_hidden(file_path):
        return "hidden"

    if file_path.suffix.lower() in SKIP_EXTENSIONS:
        return "icloud_placeholder"

    if file_path.suffix.lower() not in SUPPORTED_EXTENSIONS and not (daily and file_path.suffix.lower() == ".jfif"):
        return "unsupported_extension"

    if hydrated_only and _is_cloud_only(file_path):
        return "cloud_placeholder"

    try:
        size = file_path.stat().st_size
    except OSError as e:
        return f"stat_error: {e}"

    if size == 0:
        return "zero_byte_file"

    max_bytes = settings.SCAN_MAX_FILE_SIZE_MB * 1024 * 1024 if max_bytes is None else max_bytes
    if size > max_bytes:
        return "too_large"

    return None


def _map_skip_reason(stats: Dict[str, Any], reason: str) -> None:
    """Increment the appropriate skip counter based on the reason string."""
    stat_key = _SKIP_REASON_STAT_MAP.get(reason)
    if stat_key and stat_key in stats:
        stats[stat_key] += 1
    elif reason.startswith("stat_error"):
        stats["skipped_unreadable"] += 1
    else:
        stats["skipped_unsupported"] += 1


def scan_and_import(
    db: Session,
    paths: List[Path],
    *,
    dry_run: bool = False,
    max_files: Optional[int] = None,
    hydrated_only: bool = True,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Scan external directories and import supported images.

    This function is used by both the legacy synchronous endpoint and the
    background job runner.

    *cancel_check*: callable returning True when the job should abort.
    *progress_callback*: called periodically with the current stats dict.

    The returned stats dict includes ``imported_media_ids`` — a list of
    Media.id values for successfully imported items (empty during dry-run).
    """
    if not dry_run:
        from ..routes.media import process_and_save_media

    stats: Dict[str, Any] = {
        "dry_run": dry_run,
        "max_files": max_files,
        "total_seen": 0,
        "processed": 0,
        "imported": 0,
        "skipped_duplicate": 0,
        "skipped_unsupported": 0,
        "skipped_limit": 0,
        "skipped_cloud_placeholder": 0,
        "skipped_zero_byte": 0,
        "skipped_timeout": 0,
        "skipped_unreadable": 0,
        "skipped_hidden": 0,
        "skipped_too_large": 0,
        "failed": 0,
        "limit_reached": False,
        "failed_files": [],
        "imported_media_ids": [],
    }

    candidates_processed = 0
    files_since_flush = 0

    existing_hashes: set = set()
    for row in db.query(Media.hash).all():
        if row[0]:
            existing_hashes.add(row[0])

    valid_paths: List[Path] = []
    for p in paths:
        if not p.exists():
            stats["failed"] += 1
            _record_failure(stats, str(p), "directory does not exist")
            continue
        if not p.is_dir():
            stats["failed"] += 1
            _record_failure(stats, str(p), "path is not a directory")
            continue
        valid_paths.append(p)

    def _should_cancel() -> bool:
        return cancel_check is not None and cancel_check()

    def _maybe_flush_progress():
        nonlocal files_since_flush
        files_since_flush += 1
        if files_since_flush >= _PROGRESS_FLUSH_INTERVAL and progress_callback:
            progress_callback(stats)
            files_since_flush = 0

    for scan_dir in valid_paths:
        if _should_cancel():
            break
        if stats["limit_reached"]:
            break

        logger.info(f"Scanning local library: {scan_dir} (dry_run={dry_run})")

        try:
            entries = scan_dir.rglob("*")
        except OSError as e:
            _record_failure(stats, str(scan_dir), f"rglob error: {e}")
            stats["failed"] += 1
            continue

        for file_path in entries:
            if _should_cancel():
                break

            if max_files is not None and candidates_processed >= max_files:
                stats["limit_reached"] = True
                break

            stats["total_seen"] += 1

            skip_reason = _is_scannable_file(file_path, hydrated_only=hydrated_only)
            if skip_reason:
                _map_skip_reason(stats, skip_reason)
                _maybe_flush_progress()
                continue

            candidates_processed += 1
            stats["processed"] = candidates_processed

            copied_path: Path | None = None
            unique_name: str | None = None
            try:
                timeout_sec = settings.SCAN_FILE_OPEN_TIMEOUT_SECONDS
                hash_status, hash_value = _calculate_file_hash_with_timeout(
                    file_path, timeout_sec
                )
                if hash_status == "timeout":
                    stats["skipped_timeout"] += 1
                    _record_failure(stats, str(file_path), hash_value)
                    _maybe_flush_progress()
                    continue
                elif hash_status == "error":
                    stats["skipped_unreadable"] += 1
                    _record_failure(stats, str(file_path), hash_value)
                    _maybe_flush_progress()
                    continue
                file_hash = hash_value

                if file_hash in existing_hashes:
                    stats["skipped_duplicate"] += 1
                    _maybe_flush_progress()
                    continue

                if db.query(Media.id).filter(Media.hash == file_hash).first():
                    existing_hashes.add(file_hash)
                    stats["skipped_duplicate"] += 1
                    _maybe_flush_progress()
                    continue

                if dry_run:
                    existing_hashes.add(file_hash)
                    stats["imported"] += 1
                    logger.debug(f"Dry-run would import: {file_path.name}")
                    _maybe_flush_progress()
                    continue

                unique_name = get_unique_filename(
                    settings.ORIGINAL_DIR, file_path.name
                )
                copied_path = settings.ORIGINAL_DIR / unique_name

                shutil.copy2(str(file_path), str(copied_path))

                source_uri = f"file://{file_path}"

                from ..services.media_commit_boundary import MediaCommittedError, recover_committed_media
                try:
                    media_resp = process_and_save_media(
                        db=db,
                        file_path=copied_path,
                        unique_filename=unique_name,
                        rating=RatingEnum.safe,
                        tags="",
                        album_ids=None,
                        source=source_uri,
                        category_hints=None,
                    )
                except MediaCommittedError as exc:
                    media_resp = recover_committed_media(db, exc, expected_hash=file_hash)
                    stats.setdefault('imported_recovery_pending_ids', []).append(media_resp.id)

                existing_hashes.add(file_hash)
                stats["imported"] += 1
                if hasattr(media_resp, "id") and media_resp.id:
                    stats["imported_media_ids"].append(media_resp.id)
                logger.debug(f"Imported: {file_path.name}")

            except Exception as e:
                # --- Per-file rollback (requirement #2) ---
                # After a failed db.flush() inside process_and_save_media(),
                # the SQLAlchemy session is in a broken transaction state.
                # We must rollback before any further DB operations.
                try:
                    db.rollback()
                except Exception:
                    pass

                # --- Orphan file cleanup (Fix E) ---
                if not getattr(e, 'media_committed', False) and copied_path and copied_path.exists():
                    try:
                        copied_path.unlink()
                    except OSError:
                        pass

                # NOTE: Thumbnail cleanup is now handled inside
                # process_and_save_media() which tracks whether it created the
                # thumbnail and only deletes its own artifacts.  The scanner
                # must NOT delete thumbnails because the naive
                # stem + ".jpg" path may collide with an existing thumbnail
                # belonging to a different media file.

                # --- Robust error conversion (Fix C) ---
                error_msg = _exception_to_message(e)
                if _is_duplicate_error(error_msg):
                    existing_hashes.add(file_hash if "file_hash" in dir() else "")
                    stats["skipped_duplicate"] += 1
                else:
                    stats["failed"] += 1
                    _record_failure(stats, str(file_path), error_msg)

            _maybe_flush_progress()

    if progress_callback:
        progress_callback(stats)

    if not dry_run:
        from ..services.pixiv_metadata_ingestion_service import summarize_batch_closure

        stats["pixiv_metadata_closure"] = summarize_batch_closure(
            db, stats.get("imported_media_ids", [])
        )

    return stats


def _record_failure(stats: Dict[str, Any], path: str, reason: str):
    if len(stats["failed_files"]) < MAX_FAILED_REPORT:
        row = {"path": path, "reason": str(reason)}
        if getattr(reason, "diagnostic", None):
            row["private_diagnostic"] = reason.diagnostic
        stats["failed_files"].append(row)


def preflight_analyze(
    paths: List[Path],
    *,
    hydrated_only: bool = True,
    max_files: Optional[int] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Stat-only analysis of scan directories.  Never calls open().

    Returns the same-shape stats dict as scan_and_import (minus import fields)
    plus ``estimated_size_bytes``, ``extensions``, and ``largest_file_bytes``.
    """
    stats: Dict[str, Any] = {
        "dry_run": True,
        "max_files": max_files,
        "total_seen": 0,
        "processed": 0,
        "imported": 0,
        "skipped_duplicate": 0,
        "skipped_unsupported": 0,
        "skipped_limit": 0,
        "skipped_cloud_placeholder": 0,
        "skipped_zero_byte": 0,
        "skipped_timeout": 0,
        "skipped_unreadable": 0,
        "skipped_hidden": 0,
        "skipped_too_large": 0,
        "failed": 0,
        "limit_reached": False,
        "failed_files": [],
        "imported_media_ids": [],
        "estimated_size_bytes": 0,
        "largest_file_bytes": 0,
        "extensions": {},
    }

    candidates_processed = 0
    files_since_flush = 0

    def _should_cancel() -> bool:
        return cancel_check is not None and cancel_check()

    def _maybe_flush():
        nonlocal files_since_flush
        files_since_flush += 1
        if files_since_flush >= _PROGRESS_FLUSH_INTERVAL and progress_callback:
            progress_callback(stats)
            files_since_flush = 0

    valid_paths: List[Path] = []
    for p in paths:
        if not p.exists():
            stats["failed"] += 1
            _record_failure(stats, str(p), "directory does not exist")
            continue
        if not p.is_dir():
            stats["failed"] += 1
            _record_failure(stats, str(p), "path is not a directory")
            continue
        valid_paths.append(p)

    for scan_dir in valid_paths:
        if _should_cancel():
            break
        if stats["limit_reached"]:
            break

        try:
            entries = scan_dir.rglob("*")
        except OSError as e:
            _record_failure(stats, str(scan_dir), f"rglob error: {e}")
            stats["failed"] += 1
            continue

        for file_path in entries:
            if _should_cancel():
                break

            if max_files is not None and candidates_processed >= max_files:
                stats["limit_reached"] = True
                break

            stats["total_seen"] += 1

            skip_reason = _is_scannable_file(file_path, hydrated_only=hydrated_only)
            if skip_reason:
                _map_skip_reason(stats, skip_reason)
                _maybe_flush()
                continue

            candidates_processed += 1
            stats["processed"] = candidates_processed

            try:
                size = file_path.stat().st_size
            except OSError:
                size = 0

            stats["estimated_size_bytes"] += size
            if size > stats["largest_file_bytes"]:
                stats["largest_file_bytes"] = size

            ext = file_path.suffix.lower()
            stats["extensions"][ext] = stats["extensions"].get(ext, 0) + 1

            stats["imported"] += 1
            _maybe_flush()

    if progress_callback:
        progress_callback(stats)

    return stats


# ---------------------------------------------------------------------------
# Background job runner
# ---------------------------------------------------------------------------

_active_job_lock = threading.Lock()
_active_job_cancel: Dict[int, bool] = {}


def is_job_active() -> bool:
    """Check if a scan job is currently running (thread-safe)."""
    with _active_job_lock:
        return bool(_active_job_cancel)


def request_cancel(job_id: int) -> None:
    """Signal a running job to stop.

    Works even if the worker hasn't registered yet — the flag is pre-set
    so that when the worker registers it will see the cancellation immediately.
    """
    with _active_job_lock:
        _active_job_cancel[job_id] = True


def run_scan_job(job_id: int) -> None:
    """Execute a scan job in a background thread with its own DB session."""
    from ..database import SessionLocal

    db: Session = SessionLocal()
    try:
        job: ScanJob = db.query(ScanJob).get(job_id)
        if job is None:
            logger.error(f"Scan job {job_id} not found")
            return

        # Check if cancel was requested before the worker started (race fix).
        # The cancel endpoint persists status='cancelling' to DB and pre-sets
        # the in-memory flag via request_cancel().
        with _active_job_lock:
            already_cancelled = _active_job_cancel.get(job_id, False)
            _active_job_cancel[job_id] = already_cancelled

        if already_cancelled or job.status == "cancelling":
            job.status = "cancelled"
            job.finished_at = datetime.now(timezone.utc)
            job.error_message = "Cancelled before scan started"
            db.commit()
            return

        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        db.commit()

        paths = [Path(p) for p in json.loads(job.paths_json)]

        def cancel_check() -> bool:
            with _active_job_lock:
                return _active_job_cancel.get(job_id, False)

        def progress_callback(stats: Dict[str, Any]) -> None:
            try:
                j = db.query(ScanJob).get(job_id)
                if j is None:
                    return
                j.total_seen = stats["total_seen"]
                j.processed = stats["processed"]
                j.imported = stats["imported"]
                j.skipped_duplicate = stats["skipped_duplicate"]
                j.skipped_unsupported = stats["skipped_unsupported"]
                j.skipped_limit = stats["skipped_limit"]
                j.skipped_cloud_placeholder = stats["skipped_cloud_placeholder"]
                j.skipped_zero_byte = stats["skipped_zero_byte"]
                j.skipped_timeout = stats["skipped_timeout"]
                j.skipped_unreadable = stats["skipped_unreadable"]
                j.skipped_hidden = stats["skipped_hidden"]
                j.skipped_too_large = stats["skipped_too_large"]
                j.failed = stats["failed"]
                j.limit_reached = stats.get("limit_reached", False)
                j.failed_files_json = json.dumps(stats["failed_files"][:MAX_FAILED_REPORT])
                db.commit()
            except Exception as e:
                logger.warning(f"Failed to flush scan job progress: {e}")
                try:
                    db.rollback()
                except Exception:
                    pass

        result = scan_and_import(
            db, paths,
            dry_run=job.dry_run,
            max_files=job.max_files,
            hydrated_only=job.hydrated_only if job.hydrated_only is not None else True,
            cancel_check=cancel_check,
            progress_callback=progress_callback,
        )

        was_cancelled = cancel_check()

        job = db.query(ScanJob).get(job_id)
        job.total_seen = result["total_seen"]
        job.processed = result["processed"]
        job.imported = result["imported"]
        job.skipped_duplicate = result["skipped_duplicate"]
        job.skipped_unsupported = result["skipped_unsupported"]
        job.skipped_limit = result["skipped_limit"]
        job.skipped_cloud_placeholder = result["skipped_cloud_placeholder"]
        job.skipped_zero_byte = result["skipped_zero_byte"]
        job.skipped_timeout = result["skipped_timeout"]
        job.skipped_unreadable = result["skipped_unreadable"]
        job.skipped_hidden = result["skipped_hidden"]
        job.skipped_too_large = result["skipped_too_large"]
        job.failed = result["failed"]
        job.limit_reached = result.get("limit_reached", False)
        job.failed_files_json = json.dumps(result["failed_files"][:MAX_FAILED_REPORT])
        job.finished_at = datetime.now(timezone.utc)
        pixiv_closure = result.get("pixiv_metadata_closure") or {}
        source_metadata_blocked = bool(pixiv_closure and not pixiv_closure.get("closed", False))
        if was_cancelled:
            job.status = "cancelled"
        else:
            # Scan execution and source-metadata completion are separate
            # lifecycles. The API derives structured metadata status from the
            # linked imported media rows.
            job.status = "completed"
        if source_metadata_blocked:
            job.error_message = (
                "Scan completed; Pixiv source metadata acquisition remains pending: "
                f"{pixiv_closure.get('open_candidate_count', 0)} open candidate state(s)"
            )

        imported_media_ids = result.get("imported_media_ids", [])
        for mid in imported_media_ids:
            db.add(ScanJobMedia(scan_job_id=job_id, media_id=mid))

        db.commit()

        # Source-metadata closure has its own durable lifecycle.  Do not strand
        # otherwise enabled after-scan automation when that lifecycle remains
        # pending; each downstream service keeps its own enablement/safety gate.
        if job.status == "completed" and imported_media_ids and not job.dry_run:
            try:
                from ..services.ai_tagging_job_service import create_auto_tag_job_after_scan
                create_auto_tag_job_after_scan(job_id, imported_media_ids)
            except Exception as auto_exc:
                logger.error(
                    f"Scan job {job_id}: auto-tag trigger failed (scan still completed): {auto_exc}",
                    exc_info=True,
                )

            try:
                from ..services.classification_job_service import create_auto_classification_job_after_scan
                create_auto_classification_job_after_scan(job_id, imported_media_ids)
            except Exception as cls_exc:
                logger.error(
                    f"Scan job {job_id}: auto-classify trigger failed (scan still completed): {cls_exc}",
                    exc_info=True,
                )

    except Exception as exc:
        logger.error(f"Scan job {job_id} failed: {exc}", exc_info=True)
        try:
            db.rollback()  # Fix D: clear broken transaction state first
            job = db.query(ScanJob).get(job_id)
            if job:
                job.status = "failed"
                job.error_message = str(exc)[:2000]
                job.finished_at = datetime.now(timezone.utc)
                db.commit()
        except Exception as inner_exc:
            logger.error(
                f"Scan job {job_id}: failed to finalize job status: {inner_exc}",
                exc_info=True,
            )
    finally:
        with _active_job_lock:
            _active_job_cancel.pop(job_id, None)
        db.close()


def mark_stale_jobs(db: Session) -> int:
    """Mark any leftover pending/running/cancelling jobs as interrupted.

    Called at application startup to recover from unclean shutdowns.
    Returns the number of jobs marked.
    """
    stale = (
        db.query(ScanJob)
        .filter(ScanJob.status.in_(["pending", "running", "cancelling"]))
        .all()
    )
    count = 0
    for job in stale:
        job.status = "interrupted"
        job.error_message = "Application stopped while this job was running"
        job.finished_at = datetime.now(timezone.utc)
        count += 1
    if count:
        db.commit()
        logger.info(f"Marked {count} stale scan job(s) as interrupted")
    return count
