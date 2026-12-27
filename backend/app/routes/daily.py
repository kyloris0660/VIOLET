"""Authenticated, path-free views of the current daily scope only."""
from urllib.parse import urlsplit
import re

from pydantic import BaseModel, Field

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from ..auth import get_current_admin_user, require_admin_mode
from ..database import get_db
from ..services import daily_worker as worker, daily_library as library
from ..services.daily import change, current, installed, now, pack, row, sql, digest
from ..services import daily_cloud as cloud, daily_budget as billing
from ..services.daily_projection import details, incidence
from ..services.daily_budget import LIMIT, statement, BillingBlocked

router = APIRouter(prefix="/api/daily", tags=["daily"], dependencies=[Depends(get_current_admin_user)])
ATTENTION = ("retry","blocked","transport","rate_limited","authentication","awaiting_provider","provider_response")
PREDICATES = {
    "all":"true", "new":"i.stages->>'import'='new'", "duplicate":"i.stages->>'import'='duplicate'",
    "source":"i.stages->>'source'='ready'", "ready":"i.state='complete'",
    "searchable":"""i.media_id IS NOT NULL AND (i.stages->>'source'='ready' OR
        (coalesce((i.facts->>'tags')::int,0)>0 AND i.stages->>'local'='ready'))""",
    "pending":"i.state IN ('queued','importing','downstream','retry')",
    "round":"i.facts->>'origin'='v276' AND i.stages->>'import'='new'",
    "translation":"i.state IN ('awaiting_terms','needs_evidence')",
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
        count(*) FILTER(WHERE i.state IN ('awaiting_terms','needs_evidence')) translating,
        count(DISTINCT i.media_id) FILTER(WHERE i.facts->>'origin'='v276' AND i.stages->>'import'='new') added_round,
        count(DISTINCT i.media_id) pictures,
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
        FROM violet_daily_item i WHERE (i.live OR i.facts->>'publication'='pending') AND i.scope=:s""",s=c["scope"],bad=list(ATTENTION))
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
        "release":c["release"][:12],"provider_stop":c["options"].get("provider_stop"),"progress":{k:v for k,v in c["progress"].items() if k!="scan_debt"},"runtime":worker.BOOT["consumer"],
        "eta":eta,"lanes":{k:bool(c["options"].get(k)) for k in
          ("released","import","local","online","source","paid","scan_only","hydration")}}


@router.get("/status")
def status(response: Response, db: Session=Depends(get_db), more: bool=False):
    response.headers["Cache-Control"]="private, no-store"
    c=activation(db)
    if c is None:
        return {"installed":False}
    result=view(db,c)
    if more:
        result["library"]=library.summary(db,c)
        source_rows=incidence(db,"""SELECT s.media_id,s.kind,i.facts->>'source_complete' ready """,
                                " WHERE i.scope=:s")
        result["coverage"]=dict(row(db,"""WITH support AS (
           SELECT media_id,bool_or(kind='translation') translated,bool_and(coalesce(ready='true',false)) all_names
           FROM ("""+source_rows+""") x GROUP BY media_id), per_image AS (
           SELECT i.media_id, bool_or(i.facts->>'origin'='v276' AND i.stages->>'import'='new') fresh,
             bool_or(s.media_id IS NOT NULL) src, bool_or(coalesce(s.translated,false)) named,
             bool_or(coalesce(s.translated,false) OR
                (i.stages->>'local'='ready' AND coalesce((i.facts->>'translated')::int,0)>0)) zh,
             bool_and(s.all_names) full_names,
             bool_and(i.state='complete') done
           FROM violet_daily_item i LEFT JOIN support s ON s.media_id=i.media_id
           WHERE i.scope=:s AND i.live AND i.media_id IS NOT NULL GROUP BY i.media_id)
           SELECT count(*) FILTER(WHERE fresh) added, count(*) FILTER(WHERE fresh AND src) sources,
             count(*) FILTER(WHERE fresh AND zh) chinese,count(*) FILTER(WHERE fresh AND src AND zh) both,
             count(*) FILTER(WHERE fresh AND named) translated,count(*) FILTER(WHERE fresh AND full_names) full_names,
             count(*) FILTER(WHERE fresh AND done) complete FROM per_image""",s=c["scope"]))
        result["cloud"]=dict(row(db,"""SELECT count(*) attempts,
             count(*) FILTER(WHERE status='published') success,
             count(*) FILTER(WHERE status IN ('failed','cancelled','unknown')) failed,
             count(*) FILTER(WHERE status='reserved') running,max(started) last_run,
             count(*) FILTER(WHERE status='staged') staged
             FROM violet_daily_attempt WHERE scope=:s""",s=c["scope"]))
        result["cloud"].update(cloud.usage(db),authorized=bool(c["options"].get("cloud_step")),
             supported=True,mode=c["options"].get("cloud_step"),can_enable=c["options"].get("validated_release")==c["release"],
             reasons=dict(sql(db,"""SELECT coalesce(status,reason),count(*) FROM violet_daily_gap
               WHERE scope=:s AND state NOT IN ('published','stale') GROUP BY 1""",s=c["scope"]).all()))
        result["issues"]=dict(sql(db,"""SELECT coalesce(reason,state),count(*) FROM violet_daily_item
            WHERE scope=:s AND (live OR facts->>'publication'='pending')
            AND state IN ('attention','deferred','retry','needs_evidence','awaiting_terms') GROUP BY 1""",
            s=c["scope"]).all())
        amount=row(db,"""SELECT count(*) requests, coalesce(sum(charged),0) settled,
            coalesce(sum(ceiling) FILTER(WHERE charged IS NULL),0) pending
            FROM violet_daily_expense WHERE settled IS NULL OR
            settled>=date_trunc('month',now() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai'""")
        result["budget"]={"local":dict(amount),"limit":LIMIT,"remaining":None,"verified":False,"candidates":list(billing.RATES),
             "reason":c["progress"].get("paid","off"),"can_enable":False}
        try:
            binding=worker.read_binding(db)
            book=billing.reload_book(binding,now())
            balance=statement(db,book,now())
            routes=billing.routes(binding,c)
            result["budget"].update(**balance,verified=True,routes=routes,
                can_enable=bool(routes and not c["options"].get("paid_probe")))
        except (BillingBlocked,ValueError,OSError,KeyError):
            pass
        result["budget"]["states"]=dict(sql(db,"""SELECT state,count(*) FROM violet_daily_response GROUP BY 1""").all())
        additional=""" UNION SELECT jsonb_array_elements_text(facts->'source_terms_pending') k
            FROM violet_source_edge WHERE scope=:s AND state='ready' AND NOT denied
        """ if result["library"] else ""
        result["terms_by_reason"]=dict(sql(db,"""WITH needed AS (SELECT DISTINCT jsonb_array_elements_text(
            coalesce(facts->'local_terms_pending','[]'::jsonb)||coalesce(facts->'source_terms_pending','[]'::jsonb)) k
            FROM violet_daily_item WHERE scope=:s AND live """+additional+""")
            SELECT CASE WHEN status='awaiting_budget' AND available>now() THEN 'deferred'
                        WHEN status='awaiting_budget' AND kind='relation' AND NOT (provenance->'context' ? 'other')
                        THEN 'needs_context' ELSE status END,count(*)
            FROM violet_daily_term t JOIN needed ON k=t.cache_key GROUP BY 1""",s=c["scope"]).all())
        result["terms"]=sum(n for k,n in result["terms_by_reason"].items() if k!="ready")
    return result


def _progress_item(record, states):
    item = dict(record)
    stages = item["stages"] = dict(item["stages"])
    for stage, field in (("translation", "local_pending"), ("source_translation", "source_pending")):
        keys = item.pop(field, None) or []
        if stages.get(stage) == "awaiting_budget" and keys:
            remaining = {states.get(k) for k in keys}
            if remaining <= {"needs_review", "needs_context"}:
                stages[stage] = "needs_review" if "needs_review" in remaining else "needs_context"
    return item


def _progress_items(db, rows):
    keys = {k for item in rows for field in ("local_pending", "source_pending") for k in item[field] or []}
    states = dict(sql(db, "SELECT cache_key,status FROM violet_daily_term WHERE cache_key=ANY(:keys)",
                      keys=list(keys)).all()) if keys else {}
    return [_progress_item(item, states) for item in rows]


@router.get("/items")
def items(response: Response, kind: str="all", start: int=0, db: Session=Depends(get_db)):
    response.headers["Cache-Control"]="private, no-store"
    c=activation(db)
    if not c or kind not in PREDICATES or not 0<=start<=1_000_000:
        raise HTTPException(400,"invalid_filter")
    data=sql(db,"""SELECT i.media_id,i.state,i.reason,i.stages,i.first_seen,i.updated,
        i.facts->'local_terms_pending' AS local_pending,i.facts->'source_terms_pending' AS source_pending,
        i.facts->>'class' AS class_name,i.facts->>'local_error' AS local_error,
        i.facts->>'source_error' AS source_error,i.facts->>'visible_at' AS visible,
        i.facts->>'source_at' AS source_at,i.facts->>'local_at' AS local_at,
        i.facts->>'complete_at' AS complete_at,i.work,i.page,i.attempts,
        left(i.version,8) AS label FROM violet_daily_item i WHERE
        (i.live OR (i.facts->>'publication'='pending' AND i.media_id IS NULL)) AND i.scope=:s AND """
        +PREDICATES[kind]+" ORDER BY i.first_seen DESC,i.version LIMIT 25 OFFSET :offset",
        s=c["scope"],bad=list(ATTENTION),offset=start).mappings().all()
    return {"items":_progress_items(db, data[:24]),"more":len(data)>24}


@router.get("/media/{media_id}")
def provenance(media_id:int,response:Response,db: Session=Depends(get_db)):
    response.headers["Cache-Control"]="private, no-store"
    c=activation(db)
    if not c:
        return {"sources":[],"items":[]}
    rows=sql(db,"""SELECT stages, facts->>'class' AS class_name,facts->>'tags' AS tags,
        facts->'local_terms_pending' AS local_pending,facts->'source_terms_pending' AS source_pending,
        facts->>'translated' AS translated,facts->>'suggestions' AS suggestions,
        facts->>'wd_reuse' AS reused, facts->>'class_source' AS class_source,
        facts->'graph' AS graph,state,reason FROM violet_daily_item
        WHERE scope=:s AND media_id=:m AND live ORDER BY first_seen""",s=c["scope"],m=media_id).mappings().all()
    rejected=[]
    if library.supplement_installed(db):
        rejected=[dict(work=i["work"],page=i["page"] if i["page"] is not None else i["claim"],edit=digest([i["version"],i["revision"],i["updated"]]))
            for i in sql(db,"""SELECT version,revision,updated,work,claim,page FROM violet_source_edge
                WHERE scope=:s AND media_id=:m AND denied""",s=c["scope"],m=media_id).mappings()]
    return {"items":_progress_items(db, rows),"sources":details(db,media_id),"denied":rejected}


class Correction(BaseModel):
    edit: str = Field(min_length=64,max_length=64)
    original: str = Field(min_length=1,max_length=256)
    action: str
    display: str = Field(default="", max_length=80)


def same_origin(request):
    origin=urlsplit(request.headers.get("origin",""))
    return (request.headers.get("x-violet-intent")=="daily" and origin.netloc==request.url.netloc
            and origin.scheme==request.url.scheme and origin.hostname in ("127.0.0.1","localhost","::1"))


@router.post("/media/{media_id}/correction",dependencies=[Depends(require_admin_mode)])
def correct(media_id:int, data:Correction, request:Request, db: Session=Depends(get_db)):
    from ..services.daily_projection import _unsafe_text_reason
    from ..services.tag_localization_policy import is_display_alias_manually_revoked
    if not same_origin(request):
        raise HTTPException(403,"same_origin_required")
    if data.action not in ("label","withdraw","restore","deny_source","restore_source") or (data.action=="label" and (
            not re.search("[一-龥]",data.display) or re.search("[ぁ-ヿ]",data.display) or _unsafe_text_reason(data.display)
            or is_display_alias_manually_revoked(data.display))):
        raise HTTPException(422,"invalid_label")
    c=activation(db,lock=True)
    if not c or not c["enabled"] or c["paused"]:
        raise HTTPException(409,"paused")
    b=worker.read_binding(db)
    if (c["scope"],c["release"])!=(b["scope"],b["release"]):
        raise HTTPException(409,"changed")
    if library.supplement_installed(db) and library.admitted(b,c):
        for edge in sql(db,"""SELECT * FROM violet_source_edge WHERE scope=:s AND media_id=:m
                   AND (denied OR revision IS NOT NULL) FOR UPDATE""",s=c["scope"],m=media_id).mappings():
            if digest([edge["version"],edge["revision"],edge["updated"]])!=data.edit:
                continue
            if data.action=="deny_source" and not edge["denied"]:
                library.retire(db,edge,"denied")
            elif data.action=="restore_source" and edge["denied"]:
                sql(db,"""UPDATE violet_source_edge SET denied=false,state='withdrawn',updated=clock_timestamp(),
                    trail=trail||CAST(:trail AS jsonb) WHERE version=:v""",v=edge["version"],
                    trail=library.event(edge,"manual_restore"))
                library.register(db,b,[media_id])
            else:
                if (edge["denied"] or data.action not in ("label","withdraw","restore")
                        or data.original not in edge["facts"].get("readings",{})):
                    raise HTTPException(409,"changed")
                edits=dict(edge["facts"].get("corrections",{}))
                if data.action=="restore":
                    edits.pop(data.original,None)
                else:
                    edits[data.original]=dict(action=data.action,display=data.display.strip() if data.action=="label"
                        else "",at=now().isoformat())
                sql(db,"""UPDATE violet_source_edge SET facts=facts||CAST(:edits AS jsonb),state='rebuild',
                    available=now(),updated=clock_timestamp() WHERE version=:v""",
                    edits=pack({"corrections":edits}),v=edge["version"])
            db.commit()
            worker.WAKE.set()
            return {"queued":True}
    if data.action in ("deny_source","restore_source"):
        raise HTTPException(409,"changed")
    for i in sql(db,"""SELECT * FROM violet_daily_item WHERE live AND scope=:s AND media_id=:m
               AND stages->>'source'='ready' FOR UPDATE""",s=c["scope"],m=media_id).mappings():
        if digest([i["version"],i["revision"],i["updated"]]) != data.edit:
            continue
        if data.original not in i["facts"].get("readings",{}):
            raise HTTPException(409,"changed")
        edits=dict(i["facts"].get("corrections",{}))
        if data.action=="restore":
            edits.pop(data.original,None)
        else:
            edits[data.original]=dict(action=data.action,display=data.display.strip() if data.action=="label" else "",
                at=now().isoformat())
        change(db,i["version"],facts={"corrections":edits,"republish":True,"source_next":now().isoformat()},
               state="downstream", available=now())
        db.commit()
        worker.WAKE.set()
        return {"queued":True}
    raise HTTPException(409,"changed")


@router.post("/{action}",dependencies=[Depends(require_admin_mode)])
def update(action:str, request:Request, generation:int, db: Session=Depends(get_db)):
    toggles={"cloud-off":{"hydration":False,"cloud_stop":"manual"},"cloud-on":{"hydration":True,"cloud_stop":None},"paid-off":{"paid":False,"paid_stop":"manual"},"paid-on":{"paid":True,"paid_stop":None},
             "source-off":{"online":False,"provider_stop":"manual"},"source-on":{"online":True,"provider_stop":None}}
    if not same_origin(request) or action not in ("pause","resume","disable","enable","retry","check",*toggles):
        raise HTTPException(403,"same_origin_required")
    c=activation(db,lock=True)
    if not c or c["generation"]!=generation:
        raise HTTPException(409,"refresh_state")
    if action not in ("disable","enable") and not c["enabled"]:
        raise HTTPException(409,"disabled")
    if action in ("retry","check") and c["paused"]:
        raise HTTPException(409,"paused")
    if action in ("enable","resume","check","retry","cloud-on","paid-on","source-on"):
        try:
            b=worker.read_binding(db)
            if (b["release"],b["root_id"],b["scope"])!=(c["release"],c["root_id"],c["scope"]):
                raise ValueError("scope_changed")
        except (ValueError,OSError):
            raise HTTPException(409,"scope_changed") from None
    if action=="cloud-on" and (not cloud.authority(b) or c["options"].get("validated_release")!=b["release"]):
        raise HTTPException(409,"cloud_not_admitted")
    if action=="paid-on":
        try:
            billing.reload_book(b,now())
            if not billing.routes(b,c) or c["options"].get("paid_probe"):
                raise BillingBlocked("unverified")
        except (KeyError,BillingBlocked):
            raise HTTPException(409,"paid_not_admitted") from None
    if action=="source-on" and (not b.get("provider") or b.get("isolated")):
        raise HTTPException(409,"source_not_admitted")
    if action=="source-on":
        if library.supplement_installed(db):
            sql(db,"""UPDATE violet_source_edge SET available=now() WHERE scope=:s AND state='awaiting_provider'
                       AND NOT denied""",s=c["scope"])
        sql(db,"""UPDATE violet_daily_item SET available=now(),facts=facts-'source_next',
            updated=clock_timestamp() WHERE live AND scope=:s AND state='downstream'
            AND stages->>'source'='awaiting_provider'""",s=c["scope"])
    if action=="retry":
        # Reset only eligibility dates, never budgets, provider counters, manual decisions or terminal states.
        sql(db,"""UPDATE violet_daily_item SET available=now(),facts=facts-'local_next'-'source_next',
            updated=clock_timestamp() WHERE live AND scope=:s AND (state='retry' OR
            (state='downstream' AND (stages->>'local'='retry' OR stages->>'source' IN ('retry','transport','provider_response'))))""",
            s=c["scope"])
    sql(db,"""UPDATE violet_daily_control SET enabled=:on, paused=:pause, generation=generation+1,
        options=options||CAST(:opts AS jsonb),updated=clock_timestamp() WHERE id=1""",
        on=action!="disable",pause=c["paused"] if action in toggles else action in ("pause","disable"),
        opts=pack({"check":True} if action in ("check","retry") else toggles.get(action,{})))
    db.commit()
    worker.WAKE.set()
    return {"ok":True,"generation":generation+1}
