"""Daily admission into the existing bounded manual sync execution core."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
import shutil
import time
import uuid

from sqlalchemy import text

from ..config import settings
from ..models import DynamicSourceItem, DynamicSourceRoot, DynamicSyncRun, DynamicSyncRunItem, Media
from ..utils.bounded_source_io import source_io, source_io_scope
from . import daily_inventory as inv
from . import manual_sync_execute_service as core
from .daily import POLICY, admission, change, current, digest, now, pack, prior_for_version, row, sql
from .daily_projection import register_source, withdraw
from .dynamic_library_sync_service import (
    _hash_text, _normalized_path_identity, validate_source_root_path,
)
from .manual_sync_recovery import disposition

STABLE_SECONDS = 60


def root_proof(db, root_id):
    root = db.query(DynamicSourceRoot).filter_by(id=root_id, is_active=True).one()
    p = Path(root.root_path)
    fingerprint = source_io("daily_root", str(p))
    if validate_source_root_path(p) != p or root.root_path_hash != _hash_text(_normalized_path_identity(p)):
        raise ValueError("root_identity_mismatch")
    return root, fingerprint


def snapshot(directory, fingerprint, cancelled, *, seconds=STABLE_SECONDS):
    cut, counts, members, _ = inv.inventory(directory, fingerprint, cancelled, seconds=seconds)
    return cut, counts, {key: (m["rel"], m["size"], m["ns"]) for key, m in members.items()
                         if m["kind"] == "local"}


def candidate(b, path_hash, m, cut, kind, old, live, *, cloud=None):
    source, work, page, _ = prior_for_version(m["rel"])
    version = digest([b["scope"],path_hash,m["fid"],m["size"],m["ns"],cut])
    facts = dict(discovery=kind, previous_media=old["media_id"] if old else None,
                 fid=m["fid"], origin="v276", publication="pending",
                 predecessor=live["version"] if live else None)
    if cloud:
        version = cloud["version"]
        facts.update(hydration=cloud["lease"], source_revision=cloud["revision"])
    return dict(scope=b["scope"], rid=b["root_id"], h=path_hash, rel=m["rel"], size=m["size"],
                ns=m["ns"], batch=str(cut), v=version, source_item=old["id"] if old else None,
                work=work, page=page,
                stages=pack({"source":source,"import":"pending","local":"pending","translation":"pending"}),
                facts=pack(facts))


def stage_candidates(db, entries):
    if not entries:
        return
    db.execute(text("""INSERT INTO violet_daily_item
        (version,scope,root_id,path_hash,relative_path,size_bytes,mtime_ns,batch,source_item_id,
         work,page,stages,facts,live)
        VALUES(:v,:scope,:rid,:h,:rel,:size,:ns,:batch,:source_item,:work,:page,
                CAST(:stages AS jsonb),CAST(:facts AS jsonb),false) ON CONFLICT(version) DO NOTHING"""), entries)


def record_scan(db, binding, cancelled, *, seconds=STABLE_SECONDS, trial=None):
    from . import daily_cloud as cloud
    if trial is not None and (not isinstance(trial, dict) or not 1 <= len(trial) <= 10):
        raise RuntimeError("bad_trial")
    rid, scope = binding["root_id"], binding["scope"]
    with source_io_scope():
        root, check = root_proof(db, rid)
        if check != binding["root"]:
            raise RuntimeError("root_changed")
        directory = Path(root.root_path)
        cursor = sql(db, "SELECT progress->'scan_debt' FROM violet_daily_control WHERE scope=:s",s=scope).scalar()
        db.commit()
        cut, counts, members, debts = inv.inventory(directory, check, cancelled, seconds=seconds, cursor=cursor)
    ledger = inv.ledger(db, rid)
    current_rows = sql(db, """SELECT version,path_hash,size_bytes,mtime_ns,live,facts,state,media_id
       FROM violet_daily_item WHERE scope=:s AND (live OR facts->>'publication'='pending')""",
       s=scope).mappings().all()
    active = {i["path_hash"]: i for i in current_rows if i["live"]}
    pending = {i["path_hash"]: i for i in current_rows if not i["live"]}
    gaps = {i["path_hash"]: i for i in sql(db, """SELECT * FROM violet_daily_gap WHERE scope=:s
             AND state NOT IN ('published','stale') ORDER BY first_seen""",s=scope).mappings()}
    db.commit()
    index = inv.asset_metadata(binding["storage"], cancelled)
    counts["ledger"] = len(ledger)
    counts["unseen"] = len(ledger.keys()-members.keys())
    changes, proposals, obsolete, retired = [], [], [], []
    hashes = binding.setdefault("_copies", {})
    for j, (key, m) in enumerate(members.items()):
        if j % 2048 == 0 and cancelled():
            raise RuntimeError("scan_interrupted")
        if m["kind"] not in ("local","cloud"):
            continue
        live, old, waiting, gap = active.get(key), ledger.get(key), pending.get(key), gaps.get(key)
        state = inv.verified_copy(old, binding["storage"], index=index,
                                 hashes=hashes if m["kind"]=="cloud" and old and old["media_id"] else None)
        kind = inv.verdict(m,old,state,live)
        counts[m["kind"]+"_"+kind] += 1
        if (trial is not None and trial.get(key) != [m["size"], m["ns"]]):
            counts["outside_trial"] += 1
            continue
        if gap and gap["state"] not in ("reserved","staged") and (
                kind=="reuse" or m["kind"]=="local" or cloud.identity(scope,key,m)!=gap["version"]):
            retired.append(gap["version"])
        if waiting:
            if (waiting["facts"]["fid"],waiting["size_bytes"],waiting["mtime_ns"]) == (m["fid"],m["size"],m["ns"]):
                counts["pending"] += 1
                continue
            obsolete.append(waiting["version"])
        if kind == "reuse":
            counts["tracked" if live else "unchanged"] += 1
            continue
        if kind in ("exhausted","manual_hold","identity_review","binding_review"):
            counts["needs_review"] += 1
            continue
        if gap and gap["state"] in ("reserved","staged") and cloud.identity(scope,key,m) == gap["version"]:
            continue
        if m["kind"] == "cloud":
            if binding.get("hydration"):
                proposals.append(cloud.proposal(binding,key,m,cut,kind,old))
            continue
        if live and not live["media_id"] and live["state"] in ("queued","retry","importing","blocked"):
            continue
        candidate_row = candidate(binding,key,m,cut,kind,old,live)
        changes.append(candidate_row)
        counts[kind] += 1
    db.commit()
    if retired:
        sql(db,"""UPDATE violet_daily_gap SET state='stale',status='changed_or_reused'
            WHERE scope=:s AND version=ANY(:keys) AND state IN ('queued','waiting','blocked')""",
            s=scope,keys=retired)
    for v in obsolete:
        change(db, v, state="superseded", facts={"publication":"superseded"})
    db.commit()
    for start in range(0, max(len(changes),len(proposals)), 200):
        if cancelled():
            raise RuntimeError("scan_interrupted")
        stage_candidates(db, changes[start:start+200])
        cloud.remember(db, proposals[start:start+200])
        db.commit()
    db.commit()
    return {"scan_ns":cut,"scan_at":now().isoformat(),"scan":dict(counts),"discovered":len(changes),
            "cloud_candidates":len(proposals),"scan_debt":debts[:2048]}


@dataclass(frozen=True)
class Lease:
    binding: dict
    generation: int
    plan_hash: str
    expires: float
    stop: object
    run_id: int
    stage: dict | None = None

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
        if self.stage:
            if (self.stage["version"] != plan_item["version"] or self.stage["hash"] != plan_item["content_hash"]
                    or not self.stage["check"]()):
                raise RuntimeError("stage_or_source_changed")
            return self.stage["proof"]
        return dict(fid=plan_item.get("fid"), root=self.binding["directory"], relative=plan_item["relative_path"],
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
        if not v or Path(item["relative_path"]).suffix.lower() not in inv.DAILY_EXTENSIONS or (v["scope"], v["run_id"], v["relative_path"], v["size_bytes"], v["mtime_ns"]) != (
                lease.binding["scope"], run.id, item["relative_path"], item["file_size"], item["mtime_ns"]):
            raise core.ManualSyncExecuteError("daily_plan_changed", "来源版本已变化。", status_code=409)


def ready_to_write(db, binding):
    min_bytes = max(50_000_000_000, binding.get("recovery_bytes", 0))
    if shutil.disk_usage(settings.STORAGE_ROOT).free < min_bytes + 512_000_000:
        raise RuntimeError("space_reserve")
    admission(db)
    if (core.is_manual_sync_execute_active() or core._find_active_manual_sync_execute_run(db)
            or sql(db, """SELECT 1 FROM blombooru_scan_jobs WHERE status IN
                      ('pending','running','cancelling') LIMIT 1""").scalar()):
        raise RuntimeError("sync_busy")
    core._assert_no_active_ai_or_classification_jobs(db)
    core._assert_translation_side_effects_disabled()


def dispatch(db, binding, control, candidates, stop, *, stage=None):
    """Issue a fresh internal plan; manual confirmation fields are never supplied."""
    ready_to_write(db, binding)
    items = []
    for v in candidates:
        prev = db.get(DynamicSourceItem, v["source_item_id"]) if v["source_item_id"] else None
        meta = dict(file_size=v["size_bytes"], mtime_ns=v["mtime_ns"])
        if prev:
            code = disposition(prev, meta)
            if (code == "deferred_diagnosis" and not stage and v["facts"].get("discovery")=="ready_again"
                    and prev.failure_reason in ("read_timeout","read_error")):
                code = "local_recheck"
            if code in ("terminal", "ignored", "deferred_diagnosis", "waiting_retry"):
                retry = code == "waiting_retry"
                change(db, v["version"], state="retry" if retry else "deferred", reason=code,
                       available=now()+timedelta(minutes=5))
                continue
        if v["facts"].get("hydration") and (not stage or stage["version"] != v["version"]):
            raise ValueError("need_verified_stage")
        items.append(dict(version=v["version"], relative_path=v["relative_path"], **meta,
                          fid=v["facts"].get("fid"), content_hash=stage["hash"] if stage else None,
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
        core.manual_sync_execute_max_duration_seconds(), 600), stop, rid, stage)
    for i in items:
        change(db, i["version"], state="importing", run_id=rid, batch=batch, reason=None)
    db.commit()
    result = core.execute_manual_sync_run(db, run_id=rid, daily_lease=lease)
    reconcile(db, binding, lease=lease)
    return result


def reconcile(db, binding, *, lease=None):
    """Recover the commit boundary before admitting a new plan, also after a restart."""
    active = sql(db, """SELECT version FROM violet_daily_item WHERE scope=:s AND (live OR facts->>'publication'='pending')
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
            valid = inv.verified_copy(dict(media_id=media.id,path=media.path,thumbnail_path=media.thumbnail_path,
                content_hash=media.hash,hash=media.hash,app_size=media.file_size,import_status="imported",pending=None),
                binding["storage"], hashes={})
            if valid != "valid":
                raise RuntimeError("invalid_published_asset")
            if not v["live"]:
                if lease is not None and not lease.active(db):
                    db.rollback()
                    continue
                try:
                    if not lease or lease.run_id != v["run_id"]:
                        from .daily_cloud import confirm_current
                        confirm_current(db, binding, v)
                    elif lease.stage:
                        if not lease.stage["check"]():
                            raise OSError("source_changed")
                    else:
                        source_io("daily_check",dict(root=binding["directory"],relative=v["relative_path"],
                            fingerprint=binding["root"],size=v["size_bytes"],mtime_ns=v["mtime_ns"],fid=v["facts"]["fid"]))
                except (OSError,ValueError):
                    # A changed or inaccessible source must not orphan the
                    # predecessor or prevent unrelated work after a restart.
                    change(db,version,state="deferred",reason="source_changed")
                    if v["facts"].get("hydration"):
                        sql(db,"""UPDATE violet_daily_gap SET state='blocked',status='source_changed'
                             WHERE version=:v AND state='staged'""",v=version)
                        sql(db,"""UPDATE violet_daily_attempt SET status='failed',reason='source_changed'
                             WHERE lease=:l AND status='staged'""",l=v["facts"]["hydration"])
                    if run.status in ("running","pending","cancelling"):
                        run.status="cancelled"
                        run.finished_at=now()
                        core._update_execute_summary(run,status="cancelled",recovered_stale_run=True)
                    db.commit()
                    continue
                old = sql(db, """SELECT version FROM violet_daily_item WHERE root_id=:rid
                    AND path_hash=:h AND live FOR UPDATE""",rid=v["root_id"],h=v["path_hash"]).scalar()
                if old != v["facts"]["predecessor"]:
                    raise RuntimeError("predecessor_changed")
                if old:
                    withdraw(db,old)
                change(db,version,live=True,facts={"publication":"live"})
                if v["facts"].get("hydration"):
                    sql(db,"UPDATE violet_daily_gap SET state='published',status='verified' WHERE version=:v",v=version)
                    sql(db,"""UPDATE violet_daily_attempt SET status='published' WHERE version=:v
                        AND lease=:lease AND status='staged'""",v=version,lease=v["facts"]["hydration"])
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
            invalid = bool(event and event.reason == "image_verify_failed")
            change(db, version, state=("retry" if attempts < 3 and not invalid else "deferred") if failure else "queued",
                   source_item_id=item.id if item else None, attempts=attempts,
                   reason=((item.failure_reason if item else None) or (event.reason if event else None) or "read_error") if failure else None,
                   stages={"import": "failed" if failure else "pending"},
                   available=now()+timedelta(seconds=300 * attempts if failure else 0))
        if run.status in ("running", "pending", "cancelling"):
            run.status = "cancelled"
            run.finished_at = now()
            core._update_execute_summary(run, status="cancelled", recovered_stale_run=True)
        db.commit()
