"""Authenticated, path-free views of the current daily scope only."""
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from ..auth import get_current_admin_user, require_admin_mode
from ..database import get_db
from ..services import daily_worker as worker
from ..services.daily import current, installed, now, pack, row, sql
from ..services.daily_projection import details, visible_sql
from ..services.daily_budget import LIMIT, statement, BillingBlocked

router = APIRouter(prefix="/api/daily", tags=["daily"], dependencies=[Depends(get_current_admin_user)])
ATTENTION = ("retry","blocked","transport","rate_limited","authentication","awaiting_provider","provider_response")
PREDICATES = {
    "all":"true", "new":"i.stages->>'import'='new'", "duplicate":"i.stages->>'import'='duplicate'",
    "source":"i.stages->>'source'='ready'", "ready":"i.state='complete'",
    "searchable":"""i.media_id IS NOT NULL AND (i.stages->>'source'='ready' OR
        (coalesce((i.facts->>'tags')::int,0)>0 AND i.stages->>'local'='ready'))""",
    "pending":"i.state IN ('queued','importing','downstream','retry')",
    "translation":"i.state='awaiting_terms'",
    "attention":"""(i.state IN ('attention','deferred','retry') OR i.stages->>'local'=ANY(:bad)
            OR i.stages->>'source'=ANY(:bad))""",
}


def activation(db, lock=False):
    if not installed(db) or not (worker.app_origin() or worker.testing()):
        return None
    c = row(db,"SELECT * FROM violet_daily_control WHERE id=1"+(" FOR UPDATE" if lock else ""))
    if not c:
        return None
    return c


def view(db,c):
    totals = row(db,"""SELECT count(*) total, count(*) FILTER(WHERE i.stages->>'import'='new') added,
        count(*) FILTER(WHERE i.stages->>'import'='duplicate') duplicates,
        count(*) FILTER(WHERE i.stages->>'source'='ready') sources,
        count(*) FILTER(WHERE """+PREDICATES["searchable"]+""") searchable,
        count(*) FILTER(WHERE i.state='complete') complete,
        count(*) FILTER(WHERE i.state='awaiting_terms') translating,
        count(*) FILTER(WHERE i.state IN ('queued','importing','retry')) queued,
        count(*) FILTER(WHERE """+PREDICATES["attention"]+""") attention,
        count(*) FILTER(WHERE i.state='downstream') processing,
        count(*) FILTER(WHERE i.stages->>'local'='non_target') skipped,
        min(i.first_seen) FILTER(WHERE i.state<>'complete') oldest,
        count(*) FILTER(WHERE i.first_seen>now()-interval '24 hours') today_seen,
        count(*) FILTER(WHERE (i.facts->>'visible_at')::timestamptz>now()-interval '24 hours') today_imported,
        count(*) FILTER(WHERE (i.facts->>'complete_at')::timestamptz>now()-interval '5 minutes'
            AND state='complete') recent_done,
        min((i.facts->>'complete_at')::timestamptz) FILTER(WHERE
            (i.facts->>'complete_at')::timestamptz>now()-interval '5 minutes' AND state='complete') done_since,
        max(i.media_id) FILTER(WHERE i.stages->>'import'='new') newest,
        count(*) FILTER(WHERE (i.facts->>'visible_at')::timestamptz>now()-interval '5 minutes') last_five,
        min((i.facts->>'visible_at')::timestamptz) FILTER(WHERE
            (i.facts->>'visible_at')::timestamptz>now()-interval '5 minutes') since
        FROM violet_daily_item i WHERE i.live AND i.scope=:s""",s=c["scope"],bad=list(ATTENTION))
    root=row(db,"SELECT id,is_active FROM blombooru_dynamic_source_roots WHERE id=:i",i=c["root_id"])
    count=totals["last_five"]
    eta=None
    if count>=10 and totals["since"] and not c["paused"] and c["enabled"] and c["options"].get("released"):
        elapsed=(now()-totals["since"]).total_seconds()
        if elapsed>15:
            eta=round(totals["queued"]*elapsed/count)
    finish=None
    if (not totals["attention"] and not totals["translating"] and totals["recent_done"]>=10
            and not c["paused"] and c["enabled"] and c["options"].get("released")):
        elapsed=(now()-totals["done_since"]).total_seconds()
        if elapsed>15:
            finish=max(eta or 0,round((totals["total"]-totals["complete"])*elapsed/totals["recent_done"]))
    return {"installed":True,"finish":finish,"totals":dict(totals),"enabled":c["enabled"],"paused":c["paused"],
        "generation":c["generation"],"root":root.id if root else None,"active":root and root.is_active,
        "release":c["release"][:12],"provider_stop":c["options"].get("provider_stop"),"progress":c["progress"],"runtime":worker.BOOT["consumer"],
        "eta":eta,"lanes":{k:bool(c["options"].get(k)) for k in
          ("released","import","local","online","source","paid","scan_only")}}


@router.get("/status")
def status(response: Response, db: Session=Depends(get_db), more: bool=False):
    response.headers["Cache-Control"]="private, no-store"
    c=activation(db)
    if c is None:
        return {"installed":False}
    result=view(db,c)
    if more:
        amount=row(db,"""SELECT count(*) requests, coalesce(sum(charged),0) settled,
            coalesce(sum(ceiling) FILTER(WHERE charged IS NULL),0) pending
            FROM violet_daily_expense WHERE settled IS NULL OR
            settled>=date_trunc('month',now() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai'""")
        result["budget"]={"local":dict(amount),"limit":LIMIT,"remaining":None,"verified":False}
        if c["options"].get("paid"):
            try:
                binding=worker.read_binding(db)
                balance=statement(db,binding.get("book"),now())
                result["budget"].update(**balance,verified=True)
            except (BillingBlocked,ValueError,OSError):
                pass
        result["terms"]=sql(db,"""SELECT count(DISTINCT k) FROM violet_daily_item i
            CROSS JOIN LATERAL jsonb_array_elements_text(
              coalesce(i.facts->'local_terms_pending','[]'::jsonb)||coalesce(i.facts->'source_terms_pending','[]'::jsonb)) k
            JOIN violet_daily_term t ON t.cache_key=k.value AND t.status<>'ready'
            WHERE i.scope=:s AND i.live""",s=c["scope"]).scalar()
    return result


@router.get("/items")
def items(response: Response, kind: str="all", start: int=0, db: Session=Depends(get_db)):
    response.headers["Cache-Control"]="private, no-store"
    c=activation(db)
    if not c or kind not in PREDICATES or not 0<=start<=1_000_000:
        raise HTTPException(400,"invalid_filter")
    data=sql(db,"""SELECT i.media_id,i.state,i.reason,i.stages,i.first_seen,i.updated,
        i.facts->>'class' AS class_name,i.facts->>'local_error' AS local_error,
        i.facts->>'source_error' AS source_error,i.facts->>'visible_at' AS visible,
        i.facts->>'source_at' AS source_at,i.facts->>'local_at' AS local_at,
        i.facts->>'complete_at' AS complete_at,i.work,i.page,i.attempts,
        left(i.version,8) AS label FROM violet_daily_item i WHERE i.live AND i.scope=:s AND """
        +PREDICATES[kind]+" ORDER BY i.updated DESC,i.version LIMIT 25 OFFSET :offset",
        s=c["scope"],bad=list(ATTENTION),offset=start).mappings().all()
    return {"items":[dict(x) for x in data[:24]],"more":len(data)>24}


@router.get("/media/{media_id}")
def provenance(media_id:int,response:Response,db: Session=Depends(get_db)):
    response.headers["Cache-Control"]="private, no-store"
    c=activation(db)
    if not c:
        return {"sources":[],"items":[]}
    rows=sql(db,"""SELECT stages, facts->>'class' AS class_name,facts->>'tags' AS tags,
        facts->>'translated' AS translated,facts->>'suggestions' AS suggestions,
        facts->>'wd_reuse' AS reused, facts->>'class_source' AS class_source,
        facts->'graph' AS graph,state,reason FROM violet_daily_item
        WHERE scope=:s AND media_id=:m AND live ORDER BY first_seen""",s=c["scope"],m=media_id).mappings().all()
    return {"items":[dict(x) for x in rows],"sources":details(db,media_id) if rows else []}


@router.post("/{action}",dependencies=[Depends(require_admin_mode)])
def update(action:str, request:Request, generation:int, db: Session=Depends(get_db)):
    origin=urlsplit(request.headers.get("origin",""))
    if (request.headers.get("x-violet-intent")!="daily" or origin.netloc!=request.url.netloc
            or origin.scheme!=request.url.scheme or origin.hostname not in ("127.0.0.1","localhost","::1")
            or action not in ("pause","resume","disable","enable","retry","check")):
        raise HTTPException(403,"same_origin_required")
    c=activation(db,lock=True)
    if not c or c["generation"]!=generation:
        raise HTTPException(409,"refresh_state")
    if action not in ("disable","enable") and not c["enabled"]:
        raise HTTPException(409,"disabled")
    if action in ("retry","check") and c["paused"]:
        raise HTTPException(409,"paused")
    if action in ("enable","resume","check","retry"):
        try:
            b=worker.read_binding(db)
            if (b["release"],b["root_id"],b["scope"])!=(c["release"],c["root_id"],c["scope"]):
                raise ValueError("scope_changed")
        except (ValueError,OSError):
            raise HTTPException(409,"scope_changed") from None
    if action=="retry":
        # Reset only eligibility dates, never budgets, provider counters, manual decisions or terminal states.
        sql(db,"""UPDATE violet_daily_item SET available=now(),facts=facts-'local_next'-'source_next',
            updated=clock_timestamp() WHERE live AND scope=:s AND (state='retry' OR
            (state='downstream' AND (stages->>'local'='retry' OR stages->>'source' IN ('retry','transport','provider_response'))))""",
            s=c["scope"])
    sql(db,"""UPDATE violet_daily_control SET enabled=:on, paused=:pause, generation=generation+1,
        options=options||CAST(:opts AS jsonb),updated=clock_timestamp() WHERE id=1""",
        on=action!="disable",pause=action in ("pause","disable"),
        opts=pack({"check":True} if action in ("check","retry") else {}))
    db.commit()
    worker.WAKE.set()
    return {"ok":True,"generation":generation+1}
