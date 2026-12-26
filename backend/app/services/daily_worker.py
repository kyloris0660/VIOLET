"""Single in-app consumer. No installer, external scheduler, autostart or automatic DDL."""
from __future__ import annotations

import contextlib
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import traceback

from sqlalchemy.orm import Session

from .. import database
from ..config import settings
from ..utils.daily_io import plain, root_identity
from ..utils.logger import logger
from . import daily_local as local
from . import daily_pixiv as pixiv
from . import daily_sync as sync
from .daily import ADMISSION, POLICY, WRITER, app_origin, change, current, digest, installed, now, pack, row, sql
from .daily_gallery import ChannelError, Gallery

ROOT = Path(__file__).resolve().parents[3]
RUNTIME = ROOT / ".local_manifests/production_launcher/daily-runtime.json"
SOURCE_PENDING = ("pending", "cooldown", "retry", "paused", "transport", "rate_limited",
                  "provider_response", "awaiting_provider", "failed")
TERMINAL = ("conflict", "exhausted", "private", "remote_unavailable", "identity_mismatch", "page_mismatch")
BAD = ("authentication", "provider_identity", "provider_version", "provider_import", "unexpected_route",
       "unexpected_auth_operation", "work_not_authorized", "no_token")
MUTEX_ERRORS = {"sync_busy","manual_sync_execute_already_active"}
BOOT = {"consumer": "not_configured"}
WAKE = threading.Event()


def testing():
    return (settings.IS_TEST_ENV and os.getenv("VIOLET_DAILY_RUNTIME") == "isolated-v272"
            and os.getenv("VIOLET_SKIP_DOTENV") == "1" and os.getenv("HF_HUB_OFFLINE") == "1"
            and settings.DB_NAME.startswith("blombooru_test"))


def identity(db):
    return dict(row(db, """SELECT current_database() AS db, current_user AS actor,
        host(inet_server_addr()) AS host, inet_server_port() AS port,
        (SELECT oid FROM pg_database WHERE datname=current_database()) AS oid,
        (SELECT system_identifier::text FROM pg_control_system()) AS cluster,
        current_schema() AS schema, pg_is_in_recovery() AS standby"""))


def scope(info):
    return digest([POLICY, info["database"], info["root_id"], info["root_hash"],
                   info["root"], info["storage_id"], info["actor"]])


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", "-C", str(ROOT), *args],
        stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)).decode().strip()


def check_release(info):
    if git("rev-parse", "HEAD") != info["release"]:
        # Only the repository's tested, docs-only carry-forward scope is valid.
        from scripts.trusted_git import candidate_behavior_carry_forward
        if testing() or not candidate_behavior_carry_forward(ROOT,info["release"]):
            raise ValueError("release_changed")
    paths = ("backend", "frontend", "scripts", "launcher", "run.py", "main.py")
    if (not testing() and git("status","--porcelain","-uall","--", *paths)):
        raise ValueError("runtime_drift")
    if not testing() and os.getenv("VIOLET_DAILY_RELEASE") != info["release"]:
        raise ValueError("release_changed")


def read_binding(db):
    isolated = testing()
    if isolated:
        path = settings.STORAGE_ROOT / "data/daily-runtime.json"
    elif (app_origin() and settings.IS_PRODUCTION_ENV and os.getenv("VIOLET_PRODUCTION_PROFILE_ACTIVE") == "true"
          and os.getenv("VIOLET_PRODUCTION_LAUNCHER_SAFE_STARTUP") == "true" and sys.flags.no_user_site
          and os.getenv("VIOLET_SKIP_DOTENV") == "1" and os.getenv("HF_HUB_OFFLINE") == "1"):
        path = RUNTIME
    else:
        raise ValueError("unauthorized_runtime")
    plain(path)
    raw = path.read_bytes()
    info = json.loads(raw)
    storage = settings.STORAGE_ROOT
    if (not settings.REQUIRE_AUTH or not settings.SCV2_PX3_PRODUCT_INTEGRATION_ENABLED
            or settings.SCV2_PX3_PRODUCT_APPLY_ENABLED or info["policy"] != POLICY
            or info.get("isolated") is not isolated or info["database"] != identity(db)
            or info["database"]["host"] != "127.0.0.1" or info["database"]["standby"]
            or info["database"]["schema"] != "public" or not installed(db)
            or info["port"] != int(os.environ["APP_PORT"]) or info["code"] != str(ROOT)
            or Path(info["python"]) != Path(sys.executable)
            or info["actor"] != "violet-daily" or info["scope"] != scope(info)
            or info["storage_id"] != root_identity(storage) or info["storage"] != str(storage)
            or Path(info["directory"]).is_relative_to(storage) or storage.is_relative_to(info["directory"])
            or settings.TAG_TRANSLATION_LLM_ENABLED or settings.TAG_TRANSLATION_BG_ENABLED
            or settings.TAG_TRANSLATION_AUTO_ENABLED or not re.fullmatch("[a-f0-9]{40}",info["release"])):
        raise ValueError("binding_mismatch")
    if isolated and (info.get("provider") or info.get("book")):
        raise ValueError("network_in_test")
    if not isolated and (info.get("fixtures") or info.get("fixture_fails")):
        raise ValueError("fixtures_in_production")
    check_release(info)
    info["_file"] = path
    info["_digest"] = hashlib.sha256(raw).digest()
    return info


def verify_model_cache(info):
    base = Path(os.environ.get("HF_HOME", Path.home()/".cache"/"huggingface")) / "hub"
    checked = set()
    for spec in info["models"]:
        path = base / spec["repo"] / spec["name"]
        if not path.resolve().is_relative_to(base.resolve()) or plain(path).st_size != spec["bytes"]:
            raise ValueError("model_changed")
        with path.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest().lower() != spec["sha256"].lower():
                raise ValueError("model_changed")
        checked.add(spec["revision"])
    if checked != {local.CLIP, local.WD} or len(info["models"]) != 5:
        raise ValueError("model_missing")


def control(db):
    return row(db, "SELECT * FROM violet_daily_control WHERE id=1")


def progress(db, **values):
    sql(db, """UPDATE violet_daily_control SET progress=progress||CAST(:data AS jsonb),
        updated=clock_timestamp() WHERE id=1""", data=pack({**values, "heartbeat":now().isoformat()}))
    db.commit()


def lease_for(b, c, stop):
    return sync.Lease(b, c["generation"], "", time.monotonic()+600, stop, 0)


def lane_active(db, b, c, stop):
    if not lease_for(b,c,stop).active(db):
        return False
    path = b["_file"]
    return (plain(path).st_size < 10_000_000 and hashlib.sha256(path.read_bytes()).digest() == b["_digest"]
            and root_identity(b["directory"]) == b["root"] and root_identity(b["storage"]) == b["storage_id"])


class Replay:
    origin = "isolated_replay"
    calls = []

    def __init__(self, items):
        if not testing():
            raise ValueError("test_only")
        self.items = items

    def fetch(self, work):
        if not testing() or work not in self.items:
            raise ChannelError("remote_unavailable")
        return self.items[work]

    def close(self):
        pass


def hold(db, key):
    ok = bool(sql(db, "SELECT pg_try_advisory_lock(:key)", key=key).scalar())
    db.commit()
    return ok


def release(db, key):
    db.rollback()
    sql(db, "SELECT pg_advisory_unlock(:key)", key=key)
    db.commit()


def trial_count(db, b):
    return int(sql(db, """SELECT count(*) FROM violet_daily_item
               WHERE scope=:s AND run_id IS NOT NULL""",s=b["scope"]).scalar())


def next_import(db, b, c, turn):
    opts = c["options"]
    size = min(max(int(opts.get("chunk",4)),1),20,sync.core.manual_sync_execute_max_files_cap())
    trial = opts.get("trial", {})
    ids = list(trial)
    if trial and (not isinstance(trial, dict) or opts.get("released") or any(
            not re.fullmatch("[0-9a-f]{64}", k) or len(v)!=2 or not all(type(n)==int and n>0 for n in v)
            for k, v in trial.items())):
        raise ValueError("bad_trial")
    if ids and (len(ids)>10 or len(set(ids))!=len(ids)):
        raise ValueError("bad_trial")
    if not opts.get("released"):
        left = int(opts.get("limit",0)) - trial_count(db,b)
        if not ids and left<=0:
            return []
        size = min(size,len(ids) if ids else left)
    if not ids and opts.get("limit",0) <= 10 and not opts.get("released"):
        return []
    # Give aged retries and the oldest files reserved turns.
    order = ("available,first_seen,mtime_ns" if turn%4==3 else
             "(work IS NULL),mtime_ns DESC" if turn%3==0 else "mtime_ns DESC")
    parts = ("AND path_hash=ANY(:ids)" if ids else "")
    if ids:
        order = "array_position(CAST(:ids AS text[]),path_hash)"
    selected = sql(db, f"""SELECT * FROM violet_daily_item WHERE live AND scope=:s
               AND state IN ('queued','retry') AND available<=now() {parts}
               ORDER BY {order},version LIMIT :n""",s=b["scope"],ids=ids,n=size).mappings().all()
    return [v for v in selected if not ids or trial.get(v["path_hash"]) == [v["size_bytes"],v["mtime_ns"]]]


def rollup(db, v):
    x = current(db,v)
    if not x:
        db.rollback()
        return
    a, f = x["stages"], x["facts"]
    local_ready = a["local"] in ("ready","non_target")
    source_ready = a["source"] in ("ready","not_applicable")
    missing = a.get("source_translation")=="retry" or any(f.get(k) for k in ("source_terms_pending","local_terms_pending"))
    if a["source"] in SOURCE_PENDING or a["local"] in ("pending","retry") or (
            a["translation"]=="pending" and local_ready):
        state = "downstream"
    elif not local_ready or not source_ready:
        state = "attention"
    elif missing:
        state = "awaiting_terms"
    else:
        state = "complete"
    change(db,v,state=state,reason=None if state=="complete" else (
        a["local"] if not local_ready else a["source"] if not source_ready else "localization" if missing else None),
        facts={"complete_at":now().isoformat()} if state=="complete" else None)
    db.commit()


def reconcile_dependencies(db,b):
    # The library's own editor may have reclassified a media item since the last scan.
    sql(db, """UPDATE violet_daily_item i SET state='downstream',available=now(),
        stages=i.stages||'{"local":"pending","translation":"pending"}'::jsonb,updated=clock_timestamp()
        FROM blombooru_media m WHERE i.live AND i.scope=:s AND m.id=i.media_id
        AND i.facts ? 'class' AND i.facts->>'class' IS DISTINCT FROM coalesce(m.content_class::text,'unclassified')
        AND i.stages->>'local' IN ('ready','non_target')""",s=b["scope"])
    sql(db, """UPDATE violet_daily_item SET state='attention',available=now(),updated=clock_timestamp(),
        reason='conflict', stages=stages||'{"source":"conflict"}'::jsonb WHERE live AND scope=:s AND stages->>'source'='ready'
        AND NOT EXISTS(SELECT 1 FROM blombooru_source_metadata_records r WHERE r.id=record_id
            AND r.media_id=violet_daily_item.media_id AND r.binding_revision=(facts->>'record_revision')::int
            AND r.status='metadata_complete')""",s=b["scope"])
    sql(db,"""UPDATE violet_daily_item SET state='downstream',available=now(),updated=clock_timestamp(),
               stages=stages||'{"source":"pending"}'::jsonb WHERE live AND scope=:s
               AND stages->>'source'='ready' AND stages->>'source_translation'='retry'
               AND updated<now()-interval '5 minutes'""", s=b["scope"])
    db.commit()
    local.recheck_terms(db,b["scope"])
    # A process can stop between the durable lane receipt and the roll-up.
    stranded = sql(db,"""SELECT version FROM violet_daily_item WHERE live AND scope=:s
        AND state='downstream' AND media_id IS NOT NULL AND stages->>'source'<>ALL(:pending)
        AND stages->>'local' NOT IN ('pending','retry')
        AND NOT (stages->>'local'='ready' AND stages->>'translation'='pending') LIMIT 200""",
        s=b["scope"],pending=list(SOURCE_PENDING)).scalars().all()
    for v in stranded:
        rollup(db,v)


def pick(db,b,lane):
    stage = {"local": """(stages->>'local' IN ('pending','retry') OR
             (stages->>'local'='ready' AND stages->>'translation'='pending'))""",
             "source":"stages->>'source'=ANY(:wanted)"}[lane]
    return row(db,f"""SELECT * FROM violet_daily_item WHERE live AND scope=:s AND media_id IS NOT NULL
            AND state='downstream' AND {stage} AND
            coalesce((facts->>:next)::timestamptz,available)<=now()
            ORDER BY coalesce((facts->>:next)::timestamptz,available),first_seen,version LIMIT 1""",
            s=b["scope"],wanted=list(SOURCE_PENDING),next=lane+"_next")


def warning(exc):
    frame = traceback.extract_tb(exc.__traceback__)[-1]
    safe = getattr(exc, "reason", None) or getattr(exc, "code", None) or str(exc)
    code = safe if isinstance(safe,str) and re.fullmatch("[a-z_]{1,62}", safe) else type(exc).__name__
    logger.warning("Daily path paused at %s:%d (%s)",Path(frame.filename).name,frame.lineno,code)
    return code


def pause_provider(db, reason):
    sql(db,"""UPDATE violet_daily_control SET options=options||CAST(:options AS jsonb),
        generation=generation+1 WHERE id=1 AND options->>'online'='true'""",
        options=pack({"online":False,"provider_stop":reason}))
    progress(db,error=reason,error_lane="source")


class Consumer:
    def __init__(self):
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run,name="violet-daily",daemon=True)
        self.channel = None
        self.models = False
        self.due = 0
        self.turn = 0
        self.paused_until = {}
        self.first = True
        self.last_generation = None
        self.transient = 0
        self.paid_due = 0

    def run(self):
        while not self.stop.is_set():
            try:
                with database.engine.connect() as conn, Session(bind=conn,autoflush=False) as db:
                    b = read_binding(db)
                    if not hold(db,WRITER):
                        BOOT.update(consumer="writer_busy")
                    else:
                        try:
                            self.loop(db,b)
                        finally:
                            try:
                                release(db,WRITER)
                            except Exception:
                                conn.invalidate()
                                raise
            except Exception as exc:
                BOOT.update(consumer=warning(exc))
            finally:
                if self.channel:
                    self.channel.close()
                    self.channel = None
            self.wait(30)

    def wait(self, delay):
        if not self.stop.is_set():
            WAKE.wait(delay)
            WAKE.clear()

    def loop(self,db,b):
        self.first = True
        self.due = 0
        while not self.stop.is_set():
            c=control(db)
            if not c or (c["release"],c["scope"],c["root_id"]) != (b["release"],b["scope"],b["root_id"]):
                raise ValueError("activation_mismatch")
            if not c["enabled"] or c["paused"]:
                db.rollback()
                BOOT.update(consumer="paused" if c["enabled"] else "disabled")
                self.wait(4)
                continue
            if c["generation"] != self.last_generation:
                self.paused_until.clear()
                self.last_generation = c["generation"]
                self.due = 0
            active = lambda: lane_active(db,b,c,self.stop)
            if not active():
                raise ValueError("scope_changed")
            if self.first:
                check_release(b)
                sync.reconcile(db,b)
                # Unknown inflights stay charged until there is a provider receipt.
                sql(db,"UPDATE violet_daily_expense SET state='unknown' WHERE state='reserved'")
                progress(db,boot=now().isoformat(),error=None,paid="reconciliation_required")
                self.first=False
            BOOT.update(consumer="running")
            if time.monotonic()>=self.due or c["options"].get("check"):
                check_release(b)
                sql(db,"UPDATE violet_daily_control SET options=options-'check' WHERE id=1 AND generation=:g",
                    g=c["generation"])
                progress(db,action="scan")
                cancelled=lambda:self.stop.is_set() or not lease_for(b,c,self.stop).active(db)
                try:
                    scan=sync.record_scan(db,b,cancelled,trial=c["options"].get("trial") or None)
                except RuntimeError as exc:
                    db.rollback()
                    if str(exc)=="scan_interrupted" and cancelled():
                        continue
                    raise
                if cancelled():
                    continue
                reconcile_dependencies(db,b)
                progress(db,**scan,action="waiting",error=None)
                self.due=time.monotonic()+(15 if testing() else 180)
            work=False
            opts=c["options"]
            if not opts.get("scan_only"):
                for lane in ("local","import","source","paid"):
                    if self.stop.is_set() or self.paused_until.get(lane,0)>time.monotonic():
                        continue
                    if not active():
                        break
                    try:
                        if lane=="import":
                            pending = sql(db,"""SELECT count(*) FROM violet_daily_item WHERE live AND scope=:s
                                AND state='downstream' AND stages->>'local'='pending'""",s=b["scope"]).scalar()
                            throttle = opts.get("local") and self.paused_until.get("local",0)<=time.monotonic()
                            if (throttle and pending>=int(opts.get("chunk",4))) or not opts.get("import",False):
                                continue
                            selected = next_import(db,b,c,self.turn)
                            if selected:
                                progress(db,action="import",chunk=len(selected))
                                sync.dispatch(db,b,c,selected,self.stop)
                                self.turn+=1
                                work=True
                        elif lane=="paid":
                            if opts.get("paid") and b.get("book") and not testing() and time.monotonic()>=self.paid_due:
                                self.paid_due=time.monotonic()+10
                                work |= local.consume_missing(db,{**b,"generation":c["generation"]},active)
                        elif opts.get(lane,False):
                            v=pick(db,b,lane)
                            if v:
                                work |= self.consume(db,b,c,lane,v,active)
                        db.commit()
                    except Exception as exc:
                        db.rollback()
                        code=warning(exc)
                        if lane=="import":
                            sync.reconcile(db,b)
                        progress(db,error=code,action="waiting",error_lane=lane)
                        self.paused_until[lane]=time.monotonic()+(5 if code in MUTEX_ERRORS else 60)
            db.rollback()
            if not work:
                if c["progress"].get("action") not in ("waiting",None):
                    progress(db,action="waiting")
                self.wait(2.2 if testing() or c["progress"].get("action")!="waiting" else 8)
            else:
                self.wait(max(.05,min(3,float(opts.get("delay",.14)))))

    def consume(self,db,b,c,lane,v,active):
        if not hold(db,ADMISSION):
            return False
        try:
            try:
                if not active():
                    return False
                sync.ready_to_write(db,b)
                db.commit()
                if not ready_for_lane(db,v,lane):
                    return False
                return self.execute_lane(db,b,c,lane,v,active)
            except Exception as exc:
                db.rollback()
                code=warning(exc)
                if code in MUTEX_ERRORS or code.startswith("active_") or code=="space_reserve":
                    raise
                attempts=int(v["facts"].get(lane+"_failures",0))+1
                state="retry" if attempts<3 else "blocked"
                change(db,v["version"],stages={lane:state},facts={lane+"_error":code,
                    lane+"_failures":attempts,lane+"_next":(now()+timedelta(seconds=90*attempts)).isoformat()})
                rollup(db,v["version"])
                progress(db,error=code,error_lane=lane,action="waiting")
                if lane=="local" and not self.models or code in BAD:
                    self.paused_until[lane] = time.monotonic()+300
                return True
        finally:
            release(db,ADMISSION)

    def execute_lane(self,db,b,c,lane,v,active):
        version=v["version"]
        progress(db,action=lane)
        if lane=="local":
            if not self.models:
                verify_model_cache(b)
                self.models=True
            if v["stages"]["local"]=="ready":
                local.localize(db,v)
                db.commit()
            else:
                local.process(db,version,active)
        else:
            permit = c["options"].get("online") and b.get("provider") and not testing()
            if self.channel is None and permit:
                try:
                    self.channel=Gallery(b["provider"])
                except (ChannelError,RuntimeError,OSError,ImportError) as exc:
                    # This only disables external requests, not cache hits or local work.
                    pause_provider(db,warning(exc))
                    return False
            if self.channel is None and testing() and b.get("fixtures"):
                self.channel=Replay(b["fixtures"])
            channel = self.channel if (permit or testing()) else None
            state=pixiv.process(db,version,channel,active,b.get("history",{}))
            if state in ("transport","provider_response"):
                self.transient+=1
            elif state=="ready":
                self.transient=0
            if state in BAD or self.transient>=3:
                pause_provider(db,state)
                if self.channel:
                    self.channel.close()
                    self.channel = None
                self.transient=0
            if state in SOURCE_PENDING:
                wait=2.1 if state=="cooldown" else 60 if state=="retry" else 300
                if state=="awaiting_provider":
                    wait=1800
                change(db,version,facts={"source_next":(now()+timedelta(seconds=wait)).isoformat()})
                if state in ("cooldown","rate_limited"):
                    self.paused_until[lane]=time.monotonic()+(2.1 if state=="cooldown" else 300)
        rollup(db,version)
        progress(db,success=now().isoformat())
        return True


def ready_for_lane(db,v,lane):
    latest=current(db,v["version"])
    return latest is not None and latest["updated"]==v["updated"]


def start():
    if not app_origin() and not testing():
        return None
    worker=Consumer()
    worker.thread.start()
    return worker


def shutdown(worker):
    if worker:
        worker.stop.set()
        WAKE.set()
        worker.thread.join(45)
