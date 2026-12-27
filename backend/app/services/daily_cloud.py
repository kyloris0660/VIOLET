"""Opt-in V27.4 hydration lane. Only the managed writer can consume a staged result."""
from __future__ import annotations

from datetime import timedelta
import hashlib
import os
from pathlib import Path
import re
import shutil
import threading
import time
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import settings
from ..models import DynamicSourceItem
from ..utils.bounded_source_io import SourceIOWorker, source_io, SourceMetadataError
from ..utils.daily_io import check_path, local_digest, plain, root_identity
from ..utils.daily_handles import _part, timestamp_stage
from . import daily_inventory as inv
from .daily import app_origin, current, digest, now, pack, prior_for_version, row, sql
from .manual_sync_recovery import disposition

AUTH = "e21eeeaeba103bc18db8f4857de2d8d43d001cd37b9b1c03c643d2bba3d2bb8c"
BYTES, ITEMS, FLOOR = 32_000_000_000, 7000, 50_000_000_000
MUTEX = 27442604


def identity(scope, key, m):
    return digest([scope,key,m["fid"],m["size"],m["ns"]])


def proposal(b, key, member, cut, kind, old):
    attempts, blocked = inv.previous(old, member)
    if attempts >= 3 or blocked or member["kind"] != "cloud":
        raise ValueError("inadmissible")
    source, work, page, _ = prior_for_version(member["rel"])
    spec = dict(member, source=source, page=page, known=bool(work and work in b.get("history",{})),
                previous_media=old["media_id"] if old else None, source_item=old["id"] if old else None)
    return dict(v=identity(b["scope"],key,member), scope=b["scope"], root=b["root_id"], key=key,
                fid=member["fid"], size=member["size"], ns=member["ns"], data=pack(spec),
                reason=kind, prior=attempts, cut=cut)


def remember(db, proposals):
    if proposals:
        db.execute(text("""INSERT INTO violet_daily_gap AS g
            (version,scope,root_id,path_hash,fid,size_bytes,mtime_ns,spec,reason,prior,state,seen)
            VALUES(:v,:scope,:root,:key,:fid,:size,:ns,CAST(:data AS jsonb),:reason,:prior,'queued',:cut)
            ON CONFLICT(version) DO UPDATE SET seen=excluded.seen,prior=greatest(g.prior,excluded.prior)
            WHERE g.seen<excluded.seen AND g.state IN ('queued','waiting')"""), proposals)


def authority(b):
    gate = b.get("hydration") or {}
    return (os.name == "nt" and app_origin() and settings.IS_PRODUCTION_ENV and not b["isolated"]
            and gate.get("authority") == AUTH and gate.get("release") == b["release"]
            and gate.get("scope") == b["scope"] and gate.get("root") == b["root"]
            and gate.get("root_id") == b["root_id"] and gate.get("storage") == b["storage_id"]
            and re.fullmatch("[a-f0-9]{64}",gate.get("provider","")) is not None
            and gate.get("bound") == inv.MAX_FILE and gate.get("volumes")
            and os.environ.get("VIOLET_DAILY_RELEASE") == b["release"])


def capacity(b, size):
    gate = b["hydration"]
    volumes = set(gate["volumes"])
    if not {Path(b["directory"]).anchor, Path(b["storage"]).anchor}.issubset(volumes):
        raise RuntimeError("volume_unbound")
    reserve = max(FLOOR, int(b["recovery_bytes"])) + 4*size + 2_000_000_000
    for vol in volumes:
        if not re.fullmatch(r"[A-Za-z]:\\",vol) or shutil.disk_usage(vol).free < reserve:
            raise RuntimeError("space_reserve")


def enabled(c):
    opts = c["options"]
    return (c["enabled"] and not c["paused"] and opts.get("hydration") is True
            and opts.get("import") is True and not opts.get("scan_only") and opts.get("released") is True
            and opts.get("cloud_step") in ("one","ten","running"))


def usage(db):
    result = row(db,"""SELECT count(*) total, coalesce(sum(bytes),0)::bigint bytes,
             min(started)+interval '24 hours' next_at, max(started)>clock_timestamp() future
             FROM violet_daily_attempt WHERE started>=clock_timestamp()-interval '24 hours'""")
    return dict(result)


def allowance(used, size, prior, taken):
    if type(size) is not int or not 0 < size <= inv.MAX_FILE or prior < 0 or taken < 0:
        return "invalid_length"
    if prior+taken >= 3:
        return "attempts_exhausted"
    if used["future"] or used["bytes"] < 0 or used["total"] < 0:
        return "clock_or_accounting"
    if used["bytes"] + size > BYTES or used["total"] + 1 > ITEMS:
        return "rolling_limit"
    return None


def trial_allowed(step, names, release, verified, attempts):
    """One live canary, then at most ten dispatches including proven missing records.

    A file the provider explicitly cannot locate is not a successful canary.
    Preserve its debit across releases. Only a new, individually named file may
    replace it before the first success. No automatic retries during a trial.
    """
    if step not in ("one", "ten") or not isinstance(names, list):
        return False
    if not 1 <= len(names) <= (1 if step == "one" else 10) or len(attempts) >= 10:
        return False
    if not all(isinstance(k, str) and re.fullmatch("[a-f0-9]{64}", k) for k in names):
        return False
    if len(set(names)) != len(names):
        return False
    previous = set()
    passed = False
    for a in attempts:
        previous.add(a["version"])
        if a["status"] == "published" and a["release"] == release:
            passed = True
        elif not (a["status"] == "failed" and a["missing"] is True):
            return False
    if step == "one":
        return not passed and names[0] not in previous
    return passed and verified == release and previous.issubset(names)


def eligible(db, b, c):
    g = c["options"]
    step = g["cloud_step"]
    limit = {"one":1,"ten":10,"running":None}[step]
    if not limit and g.get("validated_release") != b["release"]:
        return None
    if limit:
        attempted = sql(db, """SELECT a.version,a.release,a.status,
             (g.state='blocked' AND g.status='record_unavailable'
              AND a.receipt->>'provider_result'='record_not_found'
              AND a.receipt->>'cleaned'='true') missing
             FROM violet_daily_attempt a LEFT JOIN violet_daily_gap g ON g.version=a.version
             WHERE a.scope=:s LIMIT 10""", s=b["scope"]).mappings().all()
        if not trial_allowed(step,g.get("cloud_trial"),b["release"],g.get("one_verified"),attempted):
            return None
    order = "available,first_seen,version" if g.get("cloud_turn",0)%4==3 else (
        "mtime_ns DESC,first_seen" if g.get("cloud_turn",0)%4==2 else
        "(reason='historical_gap') DESC,(spec->>'source'='pending') DESC,"
        "(spec->>'known'='true') DESC,prior,size_bytes,version")
    # The trial can name a precise set but cannot expand authority.
    named = (g.get("cloud_trial") or []) if limit else []
    return row(db,f"""SELECT * FROM violet_daily_gap WHERE scope=:s AND state IN ('queued','waiting')
             AND seen=:cut AND available<=clock_timestamp() AND prior<3
             AND (:any OR version=ANY(:ids)) ORDER BY {order} LIMIT 1""",
             s=b["scope"],cut=c["progress"].get("scan_ns",0),any=not named,ids=named)


def source_spec(b, gap, revision=None):
    m = gap["spec"]
    if (gap["scope"] != b["scope"] or gap["root_id"] != b["root_id"]
            or identity(b["scope"],gap["path_hash"],m) != gap["version"]
            or (gap["fid"],gap["size_bytes"],gap["mtime_ns"]) != (m["fid"],m["size"],m["ns"])
            or hashlib.sha256(m["rel"].encode()).hexdigest() != gap["path_hash"]
            or len(Path(m["rel"]).parts) != len(m["lineage"])+1
            or inv.classify(Path(m["rel"]).name,0o100000,m["attrs"],m["size"],m["ns"],m["fid"],
                            m["tag"],time.time_ns()-60_000_000_000) != "cloud"):
        raise ValueError("version_unbound")
    return dict(m,root=b["directory"],fingerprint=b["root"],provider=b["hydration"]["provider"],revision=revision)


def still_needed(db, gap, b):
    m = gap["spec"]
    existing = row(db,"""SELECT d.id,d.file_size,d.mtime_ns,d.media_id,d.import_status,
           d.metadata_json->>'current_source_version_pending' pending,d.content_hash,
           d.metadata_json->'manual_sync_recovery' recovery,m.path,m.thumbnail_path,m.hash,m.file_size app_size
           FROM blombooru_dynamic_source_items d LEFT JOIN blombooru_media m ON d.media_id=m.id
           WHERE d.source_root_id=:rid AND d.relative_path_hash=:h""",rid=b["root_id"],h=gap["path_hash"])
    if existing:
        prev = db.get(DynamicSourceItem, existing["id"])
        if disposition(prev,dict(file_size=m["size"],mtime_ns=m["ns"])) in (
                "terminal","ignored","deferred_diagnosis","waiting_retry"):
            return "manual_hold"
    state = inv.verified_copy(existing,b["storage"],hashes={})
    if existing and not existing["media_id"]:
        # A successful alias rebound or a manual attempt since the cut
        # cannot grant this version a fresh allowance.
        rec = existing["recovery"] or {}
        if (rec.get("file_version")=={"file_size":m["size"],"mtime_ns":m["ns"]}
                and len(set(rec.get("version_failure_run_ids",[])))>gap["prior"]):
            return "binding_changed"
    live = row(db,"SELECT * FROM violet_daily_item WHERE root_id=:rid AND path_hash=:h AND live",
               rid=b["root_id"],h=gap["path_hash"])
    if existing and (existing["id"] != m.get("source_item") or existing["media_id"] != m.get("previous_media")):
        return "binding_changed"
    return inv.verdict(m,existing,state,live)


def reserve(db, b, c, gap, meta):
    if not authority(b) or not enabled(c):
        raise PermissionError("no_hydration_authority")
    if not meta.get("synced") or not meta.get("revision") or not 0<meta.get("status",0)<64:
        raise ValueError("provider_unverified")
    if not sql(db,"SELECT pg_try_advisory_xact_lock(:k)",k=MUTEX).scalar_one():
        raise RuntimeError("cloud_busy")
    live = row(db,"SELECT * FROM violet_daily_control WHERE id=1 AND generation=:g AND scope=:s AND release=:r FOR UPDATE",
               g=c["generation"],s=b["scope"],r=b["release"])
    if not live or not enabled(live):
        raise RuntimeError("paused")
    latest = eligible(db,b,live)
    if not latest or latest["version"] != gap["version"]:
        raise RuntimeError("selection_changed")
    n = sql(db,"SELECT count(*) FROM violet_daily_attempt WHERE version=:v",v=gap["version"]).scalar()
    reason = allowance(usage(db),gap["size_bytes"],gap["prior"],n)
    if reason:
        if reason=="attempts_exhausted":
            reject(db,gap,None,reason,permanent=True)
        raise RuntimeError(reason)
    lease = uuid.uuid4().hex
    sql(db,"""INSERT INTO violet_daily_attempt(lease,version,scope,release,generation,ordinal,bytes,status,receipt)
             VALUES(:key,:v,:s,:r,:g,:n,:size,'reserved',CAST(:data AS jsonb))""",
        key=lease,v=gap["version"],s=b["scope"],r=b["release"],g=c["generation"],n=n+gap["prior"]+1,
        size=gap["size_bytes"],data=pack({"metadata":meta}))
    sql(db,"UPDATE violet_daily_gap SET state='reserved', status=NULL WHERE version=:v",v=gap["version"])
    sql(db,"""UPDATE violet_daily_control SET options=options||CAST(:data AS jsonb),
        progress=progress||CAST(:progress AS jsonb) WHERE id=1""",
        data=pack(dict(cloud_turn=live["options"].get("cloud_turn",0)+1)),
        progress=pack(dict(cloud_last=now(),cloud_status="downloading")))
    db.commit()
    return lease


def folder_for(b, lease, create=False):
    if not re.fullmatch("[0-9a-f]{32}",lease) or root_identity(b["storage"]) != b["storage_id"]:
        raise ValueError("private_stage_changed")
    data = Path(b["storage"])/"data"
    plain(data,True)
    parent = data/"daily-stage-v274"
    if create:
        parent.mkdir(mode=0o700,exist_ok=True)
    plain(parent,True)
    folder = parent / lease
    if create:
        folder.mkdir(mode=0o700)
    return folder


def cleanup(b, lease, name, fingerprint):
    # Only the single file created under this attempt's random private folder.
    folder = folder_for(b,lease)
    if root_identity(folder) != fingerprint:
        raise ValueError("private_stage_changed")
    target = folder / _part(name)
    try:
        plain(target)
        target.unlink()
    except FileNotFoundError:
        pass
    folder.rmdir()


def ensure_copy(media, source, proof, expected):
    """Repair an absent managed original exclusively, never replace a file."""
    from ..utils.bounded_source_copy import copy_source
    target = inv.asset(settings.STORAGE_ROOT,media.path,"original")
    thumb = inv.asset(settings.STORAGE_ROOT,media.thumbnail_path,"thumbnails")
    if not proof or media.hash != expected or media.file_size != proof["size"] or not plain(thumb).st_size:
        raise RuntimeError("asset_mismatch")
    try:
        st = plain(target)
    except FileNotFoundError:
        copy_source(source,target,timeout_seconds=settings.SCAN_FILE_OPEN_TIMEOUT_SECONDS,
                    expected_hash=expected,proof=proof)
        st = plain(target)
    if st.st_size != media.file_size:
        raise RuntimeError("asset_mismatch")
    with inv.local_handle(target,st) as stream:
        if hashlib.file_digest(stream,"md5").hexdigest() != expected:
            raise RuntimeError("asset_mismatch")


def note(db, state, **details):
    sql(db, "UPDATE violet_daily_control SET progress=progress||CAST(:data AS jsonb) WHERE id=1",
        data=pack(dict(cloud_status=state,cloud_at=now(),**details)))
    db.commit()


def recover(db,b):
    # Called once under WRITER before accepting new work. Unknown stays charged.
    for v in sql(db,"""UPDATE violet_daily_attempt SET status='unknown',finished=clock_timestamp()
            WHERE scope=:s AND status='reserved' RETURNING version,ordinal""",s=b["scope"]).all():
        # Keep an interrupted read in both the version count and the rolling account.
        sql(db,"""UPDATE violet_daily_gap SET state=:state,status='interrupted',available=now()+interval '10 minutes'
              WHERE version=:v""",v=v.version,state="blocked" if v.ordinal>=3 else "waiting")
    db.commit()
    # After a process exit, clean only a receipt-bound private object. A
    # completed stage remains usable and must never be discarded on restart.
    if b.get("hydration") and authority(b):
        for item in sql(db,"""SELECT a.lease,a.receipt,g.spec FROM violet_daily_attempt a
              JOIN violet_daily_gap g ON a.version=g.version WHERE a.scope=:s
              AND a.status IN ('unknown','published','failed','cancelled') AND a.receipt ? 'folder'
              AND NOT a.receipt ? 'cleaned' LIMIT 256""",s=b["scope"]).mappings().all():
            try:
                discard(db,b,item["lease"],Path(item["spec"]["rel"]).name,item["receipt"]["folder"])
            except (OSError,ValueError):
                note(db,"stage_review")


def discard(db,b,lease,name,folder_id):
    try:
        cleanup(b,lease,name,folder_id)
    except FileNotFoundError:
        if folder_for(b,lease).exists():
            raise
    sql(db,"""UPDATE violet_daily_attempt SET receipt=receipt||jsonb_build_object('cleaned',true)
           WHERE lease=:l AND scope=:s AND receipt->>'folder'=:f AND status<>'staged'""",
           l=lease,s=b["scope"],f=folder_id)
    db.commit()


def reject(db, gap, lease, why, *, permanent=False, delay=300, diagnostic=None):
    db.rollback()
    if lease:
        code = (diagnostic or {}).get("winerror")
        detail = {"winerror":code} if type(code) is int and 0 < code < 65536 else {}
        updated = sql(db,"""UPDATE violet_daily_attempt SET status=:status,reason=:why,finished=clock_timestamp(),
             receipt=receipt||CAST(:detail AS jsonb)
             WHERE lease=:l AND status='reserved' RETURNING ordinal""",l=lease,why=why,detail=pack(detail),
             status="cancelled" if why=="cancelled" else "failed").scalar()
        if updated is None:
            return
        permanent |= updated >= 3
    sql(db,"""UPDATE violet_daily_gap SET state=:state,status=:why,
           available=now()+:seconds * interval '1 second' WHERE version=:v AND state IN ('queued','waiting','reserved')""",
           v=gap["version"],state="blocked" if permanent else "waiting",why=why,seconds=delay)
    note(db, why,cloud_retry_seconds=delay if not permanent else None)


def confirm_current(db, b, v):
    if v["facts"].get("hydration"):
        if not authority(b):
            raise PermissionError("cloud_disabled")
        gap = row(db,"SELECT * FROM violet_daily_gap WHERE version=:v AND state='staged'",v=v["version"])
        if not gap:
            raise ValueError("stage_missing")
        source_io("daily_placeholder",source_spec(b,gap,v["facts"]["source_revision"]))
    else:
        source_io("daily_check",dict(root=b["directory"],relative=v["relative_path"],fingerprint=b["root"],
                  size=v["size_bytes"],mtime_ns=v["mtime_ns"],fid=v["facts"]["fid"]))


def publish(db,b,c,stop,active):
    from . import daily_sync as sync
    if not enabled(c) or not authority(b):
        return False
    if c["options"].get("cloud_step")=="running" and c["options"].get("validated_release")!=b["release"]:
        return False
    g = row(db,"""SELECT g.*,a.receipt,a.lease,a.release FROM violet_daily_gap g JOIN violet_daily_attempt a
        ON a.version=g.version AND a.status='staged' WHERE g.scope=:s AND g.state='staged'
        AND g.available<=clock_timestamp() ORDER BY g.first_seen LIMIT 1""",s=b["scope"])
    if not g or g["release"]!=b["release"]:
        return False
    if c["options"]["cloud_step"]!="running" and g["version"] not in c["options"].get("cloud_trial",[]):
        return False
    receipt, lease, m = g["receipt"], g["lease"], g["spec"]
    name = Path(m["rel"]).name
    try:
        folder = folder_for(b,lease)
        spec = source_spec(b,g,receipt["after"]["revision"])
        proof = dict(root=str(folder),fingerprint=receipt["folder"],relative=name,size=m["size"],mtime_ns=m["ns"])
        def unchanged():
            if not active():
                return False
            got = source_io("daily_placeholder",spec)
            return got["revision"] == spec["revision"] and got["synced"]
        if not active():
            return False
        capacity(b,m["size"])
        if not unchanged():
            if not active():
                return False
            raise ValueError("stage_changed")
        if local_digest(proof) != receipt["md5"]:
            raise ValueError("stage_changed")
        if current(db,g["version"]) is None:
            predecessor = row(db,"SELECT * FROM violet_daily_item WHERE root_id=:rid AND path_hash=:h AND live",
                              rid=b["root_id"],h=g["path_hash"])
            prev = dict(id=m["source_item"],media_id=m["previous_media"]) if m["source_item"] else None
            candidate = sync.candidate(b,g["path_hash"],m,g["seen"],g["reason"],prev,predecessor,
                                       cloud=dict(version=g["version"],lease=lease,revision=spec["revision"]))
            sync.stage_candidates(db,[candidate])
            db.commit()
        v = current(db,g["version"])
        if v["state"] in ("queued","retry") and v["available"] <= now():
            from .daily_load import importing
            importing()
            sync.dispatch(db,b,c,[v],stop,stage=dict(proof=proof,version=g["version"],check=unchanged,hash=receipt["md5"]))
        v = current(db,g["version"])
        if v and v["live"]:
            note(db,"published",cloud_published=now())
            discard(db,b,lease,name,receipt["folder"])
            return True
        if v and v["state"] == "deferred":
            sql(db,"UPDATE violet_daily_gap SET state='blocked',status='import_review' WHERE version=:v",v=g["version"])
            sql(db,"UPDATE violet_daily_attempt SET status='failed',reason='import_review' WHERE lease=:l AND status='staged'",l=lease)
            db.commit()
            discard(db,b,lease,name,receipt["folder"])
        elif v:
            sql(db,"UPDATE violet_daily_gap SET available=greatest(:due,now()+interval '5 seconds') WHERE version=:v",
                due=v["available"],v=g["version"])
        db.commit()
        return False
    except Exception as exc:
        db.rollback()
        reason=failure_code(exc)
        if reason in ("file_changed","cloud_revision_changed","provider_mismatch","unsafe_ancestor",
                      "untrusted_tag","stage_changed","private_stage_changed","access_denied"):
            sql(db,"""UPDATE violet_daily_gap SET state='blocked',status=:why
                   WHERE version=:v AND state='staged'""",v=g["version"],why=reason)
            sql(db,"""UPDATE violet_daily_attempt SET status='failed',reason=:why
                   WHERE lease=:l AND status='staged'""",l=lease,why=reason)
            db.commit()
        else:
            sql(db,"""UPDATE violet_daily_gap SET available=now()+interval '5 minutes',status='stage_review'
                   WHERE version=:v AND state='staged'""",v=g["version"])
            db.commit()
        raise


def allowed(db,b,generation):
    c = row(db,"""SELECT a.* FROM violet_daily_control a JOIN blombooru_dynamic_source_roots r ON a.root_id=r.id
        WHERE a.id=1 AND a.scope=:s AND a.release=:sha AND a.generation=:gen AND r.id=:rid AND r.is_active
        AND r.root_path_hash=:rh AND r.root_path=:p""",s=b["scope"],sha=b["release"],gen=generation,
        rid=b["root_id"],rh=b["root_hash"],p=b["directory"])
    db.commit()
    return bool(c and enabled(c))


def failure_code(exc):
    d = getattr(exc,"diagnostic",{})
    code = d.get("winerror") or getattr(exc,"winerror",None)
    if code in (5,395,0x80070005):
        return "access_denied"
    if code in (362,388,404,121,1231,1232,12007,12029):
        return "provider_offline"
    if code in (366,389,426,398):
        return {366:"cloud_properties",389:"cloud_request_failed",426:"read_timeout",398:"cancelled"}[code]
    if d.get("reason") in ("cancelled","read_timeout"):
        return d["reason"]
    reason = d.get("message") or str(exc)
    if re.fullmatch("[a-z_]{1,54}",reason):
        return reason
    if type(code) is int and 0 < code <= 65535:
        return "windows_error_"+str(code)
    return "provider_or_read"


class Lane:
    """One bounded read alongside the existing single import/metadata writer.

    Only this thread waits for the Cloud Files driver. The parent retains
    WRITER, writes actual Media, and joins this thread before releasing it.
    """
    def __init__(self,b,stop):
        self.b, self.stop = b,stop
        self.cancel = threading.Event()
        self.thread = None
        self.next_at = 0
        self.failures = 0

    def tick(self,c):
        if self.thread and self.thread.is_alive():
            return
        if (time.monotonic() < self.next_at or not enabled(c) or not authority(self.b) or self.stop.is_set()
                or self.cancel.is_set() or c["progress"].get("scan_ns") is None):
            return
        self.thread = threading.Thread(target=self.run,args=(c["generation"],),name="violet-hydration",daemon=True)
        self.thread.start()

    def close(self):
        self.cancel.set()
        if self.thread:
            self.thread.join(16)
            if self.thread.is_alive():
                raise RuntimeError("cloud_shutdown")

    def run(self,generation):
        from .. import database
        from .daily_worker import control, warning, WAKE
        delay = 3
        try:
            with database.engine.connect() as conn, Session(bind=conn,autoflush=False) as db:
                try:
                    c = control(db)
                    if c["generation"] != generation or not enabled(c):
                        return
                    staged=row(db,"""SELECT count(*) n,bool_or(available<=now()) ready FROM violet_daily_gap
                        WHERE scope=:s AND state='staged'""",s=self.b["scope"])
                    if staged["ready"] or staged["n"]>=2:
                        delay = 1
                        return
                    db.commit()
                    gap = eligible(db,self.b,c)
                    db.commit()
                    if not gap:
                        delay = 10
                        return
                    result = self.one(db,c,gap)
                    if result == "staged":
                        self.failures = 0
                        delay = .5
                        WAKE.set()
                    elif result not in ("already_local","reuse","binding_changed","manual_hold","cancelled"):
                        self.failures += 1
                        delay = 15 if self.failures < 3 else min(1800,60*2**min(5,self.failures-3))
                except Exception as exc:
                    db.rollback()
                    reason = warning(exc)
                    note(db,reason)
                    delay = 60
        finally:
            self.next_at = time.monotonic()+delay

    def one(self,db,c,gap):
        from .daily_worker import check_release
        b = self.b
        worker = SourceIOWorker()
        spec = source_spec(b,gap)
        lease = folder_id = None

        def cancelled():
            path = b["_file"]
            return (self.stop.is_set() or self.cancel.is_set() or not authority(b)
                    or not allowed(db,b,c["generation"]) or plain(path).st_size > 10_000_000
                    or hashlib.sha256(path.read_bytes()).digest() != b["_digest"])

        try:
            check_release(b)
            if cancelled():
                return "cancelled"
            capacity(b,spec["size"])
            state = still_needed(db,gap,b)
            # A changed cut cannot be used to resume another file.
            db.commit()
            if state != gap["reason"]:
                reject(db,gap,None,state,permanent=state!="manual_hold")
                return state
            meta = worker.call("daily_placeholder",spec,cancelled=cancelled)
            if not 0 < meta["status"] < 64:
                raise OSError("provider_offline")
            if not meta["attrs"] & (inv.RECALL | inv.REPARSE):
                reject(db,gap,None,"already_local",delay=180)
                return "already_local"
            if cancelled():
                return "cancelled"
            spec["revision"] = meta["revision"]
            lease = reserve(db,b,c,gap,meta)
            folder = folder_for(b,lease,create=True)
            folder_id = root_identity(folder)
            sql(db,"""UPDATE violet_daily_attempt SET receipt=receipt||CAST(:f AS jsonb)
                WHERE lease=:l AND status='reserved'""",l=lease,f=pack(dict(folder=folder_id)))
            db.commit()
            if cancelled():
                raise OSError("cancelled")
            t = time.monotonic()
            got = worker.call("daily_pull",spec,str(folder),folder_id,inv.MAX_FILE,timeout=90,cancelled=cancelled)
            name = _part(Path(spec["rel"]).name)
            target = folder/name
            if (root_identity(folder) != folder_id or plain(target).st_size != spec["size"]
                    or got["length"] != spec["size"] or not got["eof"] or not got["decoded"]
                    or got["after"]["revision"] != spec["revision"]):
                raise OSError("incomplete")
            # Only our private copy takes the original timestamp for the existing import core.
            timestamp_stage(folder,folder_id,name,spec["ns"])
            got.update(folder=folder_id,read_ms=round(1000*(time.monotonic()-t)))
            sql(db,"""UPDATE violet_daily_attempt SET status='staged',finished=clock_timestamp(),
                    receipt=CAST(:data AS jsonb) WHERE lease=:l AND status='reserved'""",data=pack(got),l=lease)
            sql(db,"""UPDATE violet_daily_gap SET state='staged',status='verified',available=now()
                    WHERE version=:v AND state='reserved'""",v=gap["version"])
            # Publication separately revalidates generation, source, stage and current activation.
            note(db,"staged",cloud_read_ms=got["read_ms"])
            return "staged"
        except (OSError,SourceMetadataError) as exc:
            why = failure_code(exc)
            worker.close()
            reject(db,gap,lease,why,diagnostic=getattr(exc,"diagnostic",None),
                   permanent=why in ("access_denied","cloud_properties","cloud_revision_changed","file_changed",
                    "provider_mismatch","untrusted_tag","unsafe_ancestor","not_image","pixel_limit"))
            if folder_id:
                discard(db,b,lease,Path(spec["rel"]).name,folder_id)
            return why
        except Exception as exc:
            if lease:
                worker.close()
                reject(db,gap,lease,failure_code(exc))
                if folder_id:
                    discard(db,b,lease,Path(spec["rel"]).name,folder_id)
            raise
        finally:
            worker.close()
