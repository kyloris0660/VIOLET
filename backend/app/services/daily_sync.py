"""Daily admission into the existing bounded manual sync execution core."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
import hashlib
import os
from pathlib import Path
import shutil
import stat
import time
import uuid

from sqlalchemy import text

from ..config import settings
from ..models import DynamicSourceItem, DynamicSourceRoot, DynamicSyncRun, DynamicSyncRunItem, Media
from ..utils.bounded_source_io import SourceIOWorker, source_io, source_io_scope
from ..utils.daily_io import HIDDEN, RECALL, REPARSE
from . import manual_sync_execute_service as core
from .daily import POLICY, admission, change, current, digest, now, pack, prior_for_version, row, sql
from .daily_projection import register_source, withdraw
from .dynamic_library_sync_service import (
    _hash_text, _manual_plan_is_extension_candidate, _normalized_path_identity, validate_source_root_path,
)
from .manual_sync_recovery import disposition

STABLE_SECONDS = 60
MAX_MEMBERS = 300_000


def root_proof(db, root_id):
    root = db.query(DynamicSourceRoot).filter_by(id=root_id, is_active=True).one()
    p = Path(root.root_path)
    fingerprint = source_io("daily_root", str(p))
    if validate_source_root_path(p) != p or root.root_path_hash != _hash_text(_normalized_path_identity(p)):
        raise ValueError("root_identity_mismatch")
    return root, fingerprint


def snapshot(directory, fingerprint, cancelled, *, seconds=STABLE_SECONDS):
    """Fixed cut, no source payload reads, bounded enumeration even on a stalled directory."""
    cut = time.time_ns()
    counts = Counter()
    files = {}
    todo = [Path(directory)]
    start = time.monotonic()
    worker = SourceIOWorker()
    try:
        while todo:
            path = todo.pop()
            if len(path.relative_to(directory).parts) > 32:
                counts["depth"] += 1
                continue
            if path != directory:
                source_io("daily_root", str(path))
            worker.call("scan_open", str(path))
            while True:
                if cancelled() or time.monotonic() - start > 180:
                    raise RuntimeError("scan_interrupted")
                rows = worker.call("scan_page")
                for name, mode, attrs, size, ns in rows:
                    counts["listed"] += 1
                    if counts["listed"] > MAX_MEMBERS:
                        raise RuntimeError("scan_capacity")
                    f = path / name
                    if not mode:
                        counts["stat_error"] += 1
                    elif attrs & REPARSE or stat.S_ISLNK(mode):
                        counts["reparse"] += 1
                    elif attrs & RECALL:
                        counts["cloud"] += 1
                    elif name.startswith(".") or attrs & HIDDEN:
                        counts["hidden"] += 1
                    elif stat.S_ISDIR(mode):
                        counts["directory"] += 1
                        todo.append(f)
                    elif not stat.S_ISREG(mode) or _manual_plan_is_extension_candidate(f):
                        counts["unsupported"] += 1
                    elif not 0 < size <= settings.SCAN_MAX_FILE_SIZE_MB * 1024 * 1024:
                        counts["size"] += 1
                    elif ns > cut - seconds * 1_000_000_000:
                        counts["unstable"] += 1
                    else:
                        rel = f.relative_to(directory).as_posix()
                        key = _hash_text(rel)
                        if key in files:
                            raise ValueError("relative_path_collision")
                        files[key] = (rel, size, ns)
                        counts["local"] += 1
                if len(rows) < 512:
                    break
    finally:
        worker.close()
    if source_io("daily_root", str(directory)) != fingerprint:
        raise ValueError("root_changed")
    return cut, counts, files


def record_scan(db, binding, cancelled, *, seconds=STABLE_SECONDS, trial=None):
    if trial is not None and (not isinstance(trial, dict) or not 1<=len(trial)<=10):
        raise RuntimeError("bad_trial")
    with source_io_scope():
        root, check = root_proof(db, binding["root_id"])
        if check != binding["root"]:
            raise RuntimeError("root_changed")
        directory = Path(root.root_path)
        db.commit()
        cut, counts, files = snapshot(directory, check, cancelled, seconds=seconds)
    rid = binding["root_id"]
    ledger = {i.relative_path_hash: i for i in sql(db, """
        SELECT id,relative_path_hash,file_size,mtime_ns,media_id,import_status,
          metadata_json->>'current_source_version_pending' pending
        FROM blombooru_dynamic_source_items WHERE source_root_id=:rid""", rid=rid)}
    active = {i.path_hash: i for i in sql(db, """
        SELECT version,path_hash,size_bytes,mtime_ns FROM violet_daily_item WHERE root_id=:rid AND live""", rid=rid)}
    changes = []
    for path_hash, (rel, size, ns) in files.items():
        if trial is not None and trial.get(path_hash) != [size, ns]:
            counts["outside_trial"] += 1
            continue
        live = active.get(path_hash)
        if live and (live.size_bytes, live.mtime_ns) == (size, ns):
            counts["tracked"] += 1
            continue
        old = ledger.get(path_hash)
        if (not live and old and old.media_id and (old.file_size, old.mtime_ns) == (size, ns)
                and old.import_status in ("imported", "skipped") and old.pending != "true"):
            counts["unchanged"] += 1
            continue
        kind = "new" if not old else ("changed" if (old.file_size, old.mtime_ns) != (size, ns) else "repair")
        source, work, page, _ = prior_for_version(rel)
        counts[kind] += 1
        counts[source] += 1
        changes.append(dict(scope=binding["scope"], rid=rid, h=path_hash, rel=rel, size=size, ns=ns,
            batch=str(cut), v=digest([binding["scope"], path_hash, size, ns, cut]),
            source_item=old.id if old else None, work=work, page=page, prior=live.version if live else None,
            stages=pack({"source": source, "import": "pending", "local": "pending", "translation": "pending"}),
            facts=pack({"discovery": kind, "previous_media": old.media_id if old else None})))
    db.commit()
    for start in range(0, len(changes), 200):
        if cancelled():
            raise RuntimeError("scan_interrupted")
        group = changes[start:start+200]
        for entry in group:
            if entry["prior"]:
                withdraw(db, entry["prior"])
        db.execute(text("""INSERT INTO violet_daily_item
            (version,scope,root_id,path_hash,relative_path,size_bytes,mtime_ns,batch,source_item_id,
             work,page,stages,facts)
            VALUES(:v,:scope,:rid,:h,:rel,:size,:ns,:batch,:source_item,:work,:page,
                    CAST(:stages AS jsonb),CAST(:facts AS jsonb))"""), group)
        db.commit()
    return {"scan_ns": cut, "scan_at": now().isoformat(), "scan": dict(counts), "discovered": len(changes)}


@dataclass(frozen=True)
class Lease:
    binding: dict
    generation: int
    plan_hash: str
    expires: float
    stop: object
    run_id: int

    def active(self, db):
        if self.stop.is_set() or time.monotonic() >= self.expires:
            return False
        return bool(sql(db, """SELECT 1 FROM violet_daily_control a JOIN blombooru_dynamic_source_roots r
            ON r.id=a.root_id WHERE a.id=1 AND a.enabled AND NOT a.paused AND r.is_active
            AND a.generation=:g AND a.scope=:s AND a.release=:sha AND a.root_id=:rid
            AND r.root_path_hash=:rh AND r.root_path=:p""", g=self.generation, s=self.binding["scope"],
            sha=self.binding["release"], rid=self.binding["root_id"], rh=self.binding["root_hash"],
            p=self.binding["directory"]).scalar())

    def proof(self, plan_item):
        return dict(root=self.binding["directory"], relative=plan_item["relative_path"],
                    fingerprint=self.binding["root"], size=plan_item["file_size"], mtime_ns=plan_item["mtime_ns"])


def verify_lease(db, lease, run, root, payload):
    req = payload.get("request") or {}
    items = payload.get("private_plan_items") or []
    if (not isinstance(lease, Lease) or not lease.active(db) or run.mode != "daily_managed"
            or run.status != "pending" or run.id != lease.run_id or not items
            or digest([req, items]) != lease.plan_hash or root.id != lease.binding["root_id"]
            or req["generation"] != lease.generation or not req["hydrated_only"]
            or len(items) > core.manual_sync_execute_max_files_cap()
            or not settings.DYNAMIC_LIBRARY_MANUAL_SYNC_ENABLED
            or not settings.DYNAMIC_LIBRARY_MANUAL_SYNC_EXECUTE_ENABLED
            or settings.DYNAMIC_LIBRARY_AUTO_SYNC_ENABLED or settings.S3B_UNATTENDED_SYNC_ENABLED):
        raise core.ManualSyncExecuteError("daily_lease_invalid", "日常计划已失效。", status_code=409)
    core._assert_translation_side_effects_disabled()
    core._assert_no_active_ai_or_classification_jobs(db)
    for item in items:
        v = current(db, item["version"])
        if not v or (v["scope"], v["run_id"], v["relative_path"], v["size_bytes"], v["mtime_ns"]) != (
                lease.binding["scope"], run.id, item["relative_path"], item["file_size"], item["mtime_ns"]):
            raise core.ManualSyncExecuteError("daily_plan_changed", "来源版本已变化。", status_code=409)


def ready_to_write(db, binding):
    min_bytes = max(5_000_000_000, binding.get("recovery_bytes", 0))
    if shutil.disk_usage(settings.STORAGE_ROOT).free < min_bytes + 512_000_000:
        raise RuntimeError("space_reserve")
    admission(db)
    if (core.is_manual_sync_execute_active() or core._find_active_manual_sync_execute_run(db)
            or sql(db, """SELECT 1 FROM blombooru_scan_jobs WHERE status IN
                      ('pending','running','cancelling') LIMIT 1""").scalar()):
        raise RuntimeError("sync_busy")
    core._assert_no_active_ai_or_classification_jobs(db)
    core._assert_translation_side_effects_disabled()


def dispatch(db, binding, control, candidates, stop):
    """Issue a fresh internal plan; manual confirmation fields are never supplied."""
    ready_to_write(db, binding)
    items = []
    for v in candidates:
        prev = db.get(DynamicSourceItem, v["source_item_id"]) if v["source_item_id"] else None
        meta = dict(file_size=v["size_bytes"], mtime_ns=v["mtime_ns"])
        if prev:
            code = disposition(prev, meta)
            if code in ("terminal", "ignored", "deferred_diagnosis", "waiting_retry"):
                retry = code == "waiting_retry"
                change(db, v["version"], state="retry" if retry else "deferred", reason=code,
                       available=now()+timedelta(minutes=5))
                continue
        items.append(dict(version=v["version"], relative_path=v["relative_path"], **meta,
                          work_item_kind="IMPORT", can_execute=True, is_actionable=True,
                          state="import_planned", safe_label="file-"+v["path_hash"][:16]))
    if not items:
        db.commit()
        return {}
    batch = uuid.uuid4().hex
    req = dict(root_id=binding["root_id"], hydrated_only=True, issued=now().isoformat(),
               generation=control["generation"], scope=binding["scope"], release=binding["release"],
               runtime=binding["actor"], request_source="daily_managed", effective_max_files=len(items),
               policy=POLICY, batch=batch)
    plan_hash = digest([req, items])
    run = DynamicSyncRun(run_type="manual_sync_execute", mode="daily_managed", dry_run=False,
        roots_checked=1, status="pending", total_seen=len(items), pending_import_items=len(items),
        started_at=now(), summary_json={"phase": "A3", "manual_sync_execute": {
            "request": req, "private_plan_items": items, "plan": {"integrity": {"plan_hash": plan_hash},
            "counts": {"total_seen": len(items), "estimated_import_count": len(items)}},
            "budgets": core._budget_policy_payload(), "safety": {"manual_trigger_only": False,
            "automatic_sync_enabled": True, "source_mutation_performed": False}}})
    db.add(run)
    db.flush()
    rid = run.id
    lease = Lease(binding, control["generation"], plan_hash, time.monotonic()+min(
        core.manual_sync_execute_max_duration_seconds(), 600), stop, rid)
    for i in items:
        change(db, i["version"], state="importing", run_id=rid, batch=batch, reason=None)
    db.commit()
    result = core.execute_manual_sync_run(db, run_id=rid, daily_lease=lease)
    reconcile(db, binding)
    return result


def reconcile(db, binding):
    """Recover the commit boundary before admitting a new plan, also after a restart."""
    active = sql(db, """SELECT version FROM violet_daily_item WHERE scope=:s AND live
                 AND state='importing' ORDER BY first_seen""", s=binding["scope"]).scalars().all()
    for version in active:
        v = current(db, version)
        item = db.query(DynamicSourceItem).filter_by(source_root_id=v["root_id"],
                                                     relative_path_hash=v["path_hash"]).one_or_none()
        run = db.get(DynamicSyncRun, v["run_id"])
        if not run or run.mode != "daily_managed":
            raise RuntimeError("unowned_run")
        event = db.query(DynamicSyncRunItem).filter_by(sync_run_id=run.id,
            source_item_id=item.id).one_or_none() if item else None
        stored = db.get(Media, v["media_id"]) if v["media_id"] else None
        if stored and (not item or stored.hash != v["content_hash"] or
                (item.file_size, item.mtime_ns) != (v["size_bytes"], v["mtime_ns"]) or
                item.media_id not in (None, stored.id, v["facts"].get("previous_media"))):
            change(db, version, state="deferred", reason="binding_changed")
            if run.status in ("running","pending","cancelling"):
                run.status = "cancelled"
                run.finished_at = now()
                core._update_execute_summary(run, status="cancelled", recovered_stale_run=True)
            db.commit()
            continue
        if stored is not None and item and stored.hash == v["content_hash"] and (
                item.media_id != stored.id or item.import_status != "imported"):
            if not core.lifecycle_app_media_exists(stored, storage_root=settings.STORAGE_ROOT):
                raise RuntimeError("committed_copy_missing")
            core._bind_existing_media(db, run=run, item=item, media=stored,
                                     metadata={"recovered_commit": True})
            db.flush()
        ok = (item and item.media_id and item.import_status == "imported"
              and (item.file_size, item.mtime_ns) == (v["size_bytes"], v["mtime_ns"])
              and (stored or (event and event.media_id == item.media_id)))
        if ok:
            media = db.get(Media, item.media_id)
            if not media or item.content_hash != media.hash:
                raise ValueError("wrong_media_binding")
            if not v["record_id"]:
                register_source(db, v, media.id)
            change(db, version, state="downstream", media_id=media.id, content_hash=media.hash,
                   source_item_id=item.id, reason=None, available=now(),
                   stages={"import": "new" if v["facts"].get("created_media") else "duplicate"},
                   facts={"visible_at": now().isoformat(), "run_id": run.id})
        else:
            # A failed run or an interrupted per-file admission must not cause
            # an unbounded immediate redispatch of exactly the same failure.
            failure = bool((event and (event.item_state == "failed" or event.item_state.startswith("skipped_")))
                           or run.status == "failed" or (event and event.item_state=="attempt_in_progress"
                                                        and run.status not in ("running","pending","cancelled")))
            attempts = v["attempts"] + int(failure)
            change(db, version, state=("retry" if attempts < 3 else "deferred") if failure else "queued",
                   source_item_id=item.id if item else None, attempts=attempts,
                   reason=((item.failure_reason if item else None) or (event.reason if event else None) or "read_error") if failure else None,
                   stages={"import": "failed" if failure else "pending"},
                   available=now()+timedelta(seconds=300 * attempts if failure else 0))
        if run.status in ("running", "pending", "cancelling"):
            run.status = "cancelled"
            run.finished_at = now()
            core._update_execute_summary(run, status="cancelled", recovered_stale_run=True)
        db.commit()
