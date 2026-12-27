"""Revision-scoped additions to the library. No import, file mutation or legacy projection writes."""
from collections import defaultdict
from pathlib import Path
import re

from sqlalchemy import text

from . import daily_cloud, daily_local, daily_pixiv
from .daily import advance, digest, now, pack, row, sql, supplement_installed
from .daily_evidence import URL, creator_page, filename
from .daily_projection import EXTRA, projection

IMAGES = """m.file_type::text IN ('image','gif') AND coalesce(lower(m.mime_type),'')<>'image/heic'
    AND coalesce(lower(m.filename),'') NOT LIKE '%.heic' AND coalesce(lower(m.path),'') NOT LIKE '%.heic'"""
DUE = ("local","rebuild","terms_retry","pending","retry","awaiting_provider","cooldown","transport",
       "provider_response","rate_limited","paused","recover")
VISIBLE = ("ready","terms_retry","rebuild")
VETO = ("denied","rejected","withdrawn","revoked","manual_negative","blocked")
UNAVAILABLE = ("terminal_remote_unavailable","deferred_nonblocking_source_page_mismatch")
GRANT = ("actor","scope","release","root","root_id","generation","authority","site_version","storage")


def authorized(b):
    g = b.get("library",{})
    # Isolated replay has neither a cloud grant nor an external channel.
    h = g if b.get("isolated") and not b.get("hydration") else b.get("hydration",{})
    return (g.get("mode") == "incremental_pixiv" and g.get("site_version")==17
            and all(g.get(k)==h.get(k) for k in GRANT)
            and (not b["isolated"] or h is not g or not (b.get("provider") or b.get("billing_source")))
            and g.get("authority")==daily_cloud.AUTH and g.get("input")==digest(b.get("archive",{}))
            and g.get("attempts")==digest(b.get("history",{}))
            and g.get("storage")==b["storage_id"] and g.get("release")==b["release"]
            and g.get("scope")==b["scope"] and g.get("root")==b["root"] and g.get("root_id")==b["root_id"]
            and g.get("actor")==b["actor"] and type(g.get("generation")) is int and g["generation"]>0
            and (b["isolated"] or daily_cloud.authority(b)))


def admitted(b,c):
    o=c["options"]
    return (bool(b.get("library")) and c["enabled"] and not c["paused"] and o.get("source")
            and not o.get("scan_only") and c["scope"]==b["scope"] and c["release"]==b["release"]
            and o.get("library_mode") in ("pilot","running")
            and o.get("library_grant")==digest(b["library"]) and c["generation"]>=b["library"]["generation"])


def inputs(db,b,ids,*,lock=False):
    # One-to-many inputs are grouped separately. A missing path or daily row
    # can never remove a media row. No file or network access here.
    params=dict(ids=list(ids),root=b["root_id"],scope=b["scope"])
    result={}
    for m in sql(db,"""SELECT m.id,m.hash,m.file_size,m.width,m.height,m.filename,m.path,m.source,
            md5(jsonb_build_array(m.hash,m.filename,m.path,m.source,m.width,m.height,m.file_size)::text) stamp
            FROM blombooru_media m WHERE """ + IMAGES + """ AND m.id=ANY(:ids) ORDER BY m.id"""
            + (" FOR SHARE" if lock else ""),**params).mappings():
        result[m["id"]]=dict(m,dynamic=[],daily=[],records=[])
    if not result:
        return result
    params["ids"]=list(result)
    for kind,query in (
        ("dynamic","""SELECT media_id,id,relative_path,content_hash,file_size,mtime_ns
             FROM blombooru_dynamic_source_items WHERE source_root_id=:root AND media_id=ANY(:ids) ORDER BY id"""),
        ("daily","""SELECT media_id,version,relative_path,content_hash,size_bytes,work,page,live,
                    stages->>'source' AS status,record_id
             FROM violet_daily_item WHERE scope=:scope AND media_id=ANY(:ids) ORDER BY version"""),
        ("records","""SELECT media_id,id,source_work_id AS work,source_page_index AS page,status,
                 binding_revision,source_url,EXISTS(SELECT 1 FROM blombooru_source_concept_product_media_bindings b
                   JOIN blombooru_source_concept_product_runs a ON a.id=b.product_run_id AND a.status='active'
                   WHERE b.source_metadata_record_id=blombooru_source_metadata_records.id
                   AND b.source_revision=blombooru_source_metadata_records.binding_revision
                   AND b.media_id=blombooru_source_metadata_records.media_id) AS bound,
                 provider_record_key LIKE 'daily:%' AS daily
             FROM blombooru_source_metadata_records WHERE provider='pixiv' AND media_id=ANY(:ids) ORDER BY id""")):
        for rec in sql(db,query+(" FOR SHARE" if lock else ""),**params).mappings():
            result[rec["media_id"]][kind].append(dict(rec))
    return result


def claims(m,archive):
    """Name evidence is per edition. An independent alias can add a second page.
    Never infer a new page from an inherited queue row or from equality of content.
    """
    linked=set(); blocked=set(); veto=set(); owned=set(); proposals=defaultdict(set)
    mid=str(m["id"])
    for r in m["records"]:
        pair=(r["work"],r["page"])
        if r["status"] in VETO:
            veto.add(pair)
        if r["status"] in UNAVAILABLE:
            blocked.add(pair)
        if r.get("bound") or r["status"] in ("accepted","active"):
            linked.add(pair)
    signals=set()
    creators=defaultdict(set)
    def offer(name,kind,identity):
        if not name or str(name).lower().endswith(".heic"):
            return
        rule,w,p,_=filename(name)
        if not w:
            signals.add(rule)
            pair=creator_page(name,archive)
            if not pair:
                return
            uid,w,p=pair
            creators[w,p].add(uid)
            rule="creator_and_page"
        proposals[w,p].add((kind,digest(identity),rule))

    offer(m["filename"],"media",m["filename"])
    offer(Path(m["path"]).name if m["path"] else None,"stored",m["path"])
    link=URL.fullmatch((m["source"] or "").strip())
    if link:
        proposals[link[1],-1].add(("link",digest(m["source"]),"artwork_url"))
    for r in m["records"]:
        marker=URL.fullmatch((r.get("source_url") or "").strip())
        if (marker and r["status"]=="observed" and marker[1]==r["work"]
                and not r.get("bound") and not r.get("daily")):
            proposals[marker[1],-1].add(("observation",digest(r),"artwork_url"))
    external=archive.get("embedded",{}).get(mid)
    if external and external["hash"]==m["hash"] and external["evidence"]=="xp_comment_url":
        proposals[external["work"],-1].add(("embedded",digest(external),"xp_comment_url"))
    for d in m["dynamic"]:
        if d["content_hash"]==m["hash"] and d["file_size"]==m["file_size"]:
            offer(d["relative_path"],"alias",d)
    for i in m["daily"]:
        if i["content_hash"]!=m["hash"] or i["size_bytes"]!=m["file_size"]:
            continue
        if i["live"] and i["work"] and i["status"] not in ("weak","conflict","not_applicable"):
            owned.add((i["work"],i["page"]))
        offer(i["relative_path"],"version",i)
    for source in archive.get("bridge",{}).get(mid,[]):
        if source["hash"]==m["hash"] and source["size"]==m["file_size"] and source["receipt"]:
            offer(source["name"],"bridge",source)
    # A work URL and the filename on the same copy must agree. Independent
    # imported aliases with their own exact version proofs are separate claims.
    primary={w for (w,_),items in proposals.items()
             if any(k in ("media","stored","link","embedded","observation") for k,_,_ in items)}
    selected={}
    for (w,p),proofs in sorted(proposals.items()):
        if (w,p) in linked|owned:
            continue
        if p==-1 and any(j==w and q is not None and q>=0 for j,q in linked|owned|set(proposals)):
            continue
        state="local" if w in archive.get("cache",{}) else "pending"
        if any((v is None or v==w) and (q is None or q==p or p==-1) for v,q in veto):
            state="denied"
        elif (w,p) in blocked or (p==-1 and any(v==w for v,_ in blocked)):
            state="old_unavailable"
        elif w in archive.get("holds",{}):
            state=archive["holds"][w]
        elif len(creators[w,p])>1 or (len(primary)>1 and w in primary):
            state="conflict"
        elif linked:
            # A contradictory filename on the same edition is not a new alias.
            separate=any(k in ("alias","version","bridge") for k,_,_ in proofs)
            also_primary=any(k in ("media","stored") for k,_,_ in proofs)
            if also_primary or not separate:
                state="conflict"
        selected[w,p]={"state":state,"origins":[list(v) for v in sorted(proofs)]}
        if len(creators[w,p])==1:
            selected[w,p]["creator"]=next(iter(creators[w,p]))
    if selected:
        kind="candidate"
    elif linked or owned:
        kind="existing"
    elif "conflict" in signals:
        kind="conflict"
    elif "weak" in signals or mid in archive.get("unverified",[]):
        kind="weak"
    elif archive.get("missing",{}).get(mid)==m["hash"]:
        kind="missing"
    elif blocked:
        kind="old_unavailable"
    else:
        kind="no_hint"
    return kind,selected


def event(previous,reason):
    return pack([dict(at=now(),reason=reason,revision=previous["revision"],basis=previous["basis"],
                      page=previous["page"],state=previous["state"],proof=previous["proof"])])


def retire(db, edge, reason):
    # Keep the last evidence and decisions for diagnosis. Revoke only the
    # supports belonging to this edge's checked revision.
    if edge["revision"]:
        sql(db,"DELETE FROM violet_source_support WHERE version=:v AND revision=:r",
            v=edge["version"],r=edge["revision"])
        advance(db)
    sql(db,"""UPDATE violet_source_edge SET state=:state,revision=NULL,trail=trail||CAST(:d AS jsonb),
        denied=denied OR :denied,updated=clock_timestamp() WHERE version=:v AND basis=:basis""",
        state=reason,denied=reason=="denied",v=edge["version"],basis=edge["basis"],d=event(edge,reason))


def register(db,b,ids):
    data=inputs(db,b,ids,lock=True)
    prev=defaultdict(dict)
    for edge in sql(db,"""SELECT * FROM violet_source_edge WHERE scope=:s AND media_id=ANY(:ids)
                       ORDER BY version FOR UPDATE""",s=b["scope"],ids=list(ids)).mappings():
        prev[edge["media_id"]][edge["version"]]=edge
    changes=[];checks=[]
    for mid in ids:
        m=data.get(mid)
        if m:
            basis=digest(m)
            kind,offers=claims(m,b.get("archive",{}))
            stamps=[m["stamp"],*(str(len(m[k])) for k in ("dynamic","daily","records"))]
            checks.append(dict(m=mid,s=b["scope"],x=basis,state=kind,stamp=":".join(stamps)))
            veto=[v for v in prev[mid].values() if v["denied"] and v["content_hash"]==m["hash"]]
            for (work,claim),proof in offers.items():
                version="library:"+digest([b["scope"],"pixiv",mid,m["hash"],work,claim])
                prior=prev[mid].pop(version,None)
                state=proof["state"]
                if any(v["work"]==work and (v["claim"]==claim or v["page"]==claim
                       or claim==-1 and v["page"]==0) for v in veto):
                    if prior and not prior["denied"] and prior["revision"]:
                        retire(db,prior,"withdrawn")
                    continue
                if prior and prior["basis"]==basis and prior["proof"]==proof and prior["state"]!="withdrawn":
                    continue
                if prior and prior["revision"]:
                    if state not in ("pending","local"):
                        retire(db,prior,state)
                        continue
                    state="rebuild"
                changes.append(dict(v=version,s=b["scope"],mid=mid,h=m["hash"],w=work,p=claim,
                    basis=basis,proof=pack(proof),state=state,history=event(prior,"recheck") if prior else "[]"))
        for edge in prev[mid].values():
            if edge["state"]!="withdrawn" and not edge["denied"]:
                retire(db,edge,"withdrawn")
    if changes:
        db.execute(text("""INSERT INTO violet_source_edge(version,scope,provider,media_id,content_hash,work,
              claim,basis,proof,state,trail) VALUES(:v,:s,'pixiv',:mid,:h,:w,:p,:basis,CAST(:proof AS jsonb),
              :state,CAST(:history AS jsonb)) ON CONFLICT(version) DO UPDATE SET basis=excluded.basis,
              proof=excluded.proof,trail=violet_source_edge.trail||excluded.trail,state=excluded.state,
              available=now(),updated=clock_timestamp() WHERE NOT violet_source_edge.denied"""),changes)
    if checks:
        db.execute(text("""INSERT INTO violet_source_survey(media_id,scope,basis,state,stamp) VALUES(:m,:s,:x,:state,:stamp)
            ON CONFLICT(media_id) DO UPDATE SET basis=excluded.basis,stamp=excluded.stamp,state=excluded.state,
            checked=clock_timestamp() WHERE violet_source_survey.scope=excluded.scope"""),checks)
    if set(ids)-set(data):
        sql(db,"DELETE FROM violet_source_survey WHERE scope=:s AND media_id=ANY(:ids)",s=b["scope"],
            ids=list(set(ids)-set(data)))
    return len(changes)


def watch(db,b):
    """Cheap version comparison at normal scan cadence. Only changed IDs get parsed."""
    q="""SELECT s.media_id FROM violet_source_survey s LEFT JOIN blombooru_media m ON m.id=s.media_id
       WHERE s.scope=:s AND (m.id IS NULL OR NOT ("""+IMAGES+"""))
       UNION SELECT m.id FROM blombooru_media m LEFT JOIN violet_source_survey s ON s.media_id=m.id
       WHERE """+IMAGES+""" AND (s.media_id IS NULL OR s.basis='')
       UNION SELECT i.media_id FROM violet_daily_item i JOIN violet_source_survey s ON i.media_id=s.media_id
       WHERE i.scope=:s AND i.updated>s.checked
       UNION SELECT r.media_id FROM blombooru_source_metadata_records r JOIN violet_source_survey s
       ON s.media_id=r.media_id WHERE r.provider='pixiv' AND r.updated_at>s.checked
       UNION SELECT d.media_id FROM blombooru_dynamic_source_items d JOIN violet_source_survey s
       ON s.media_id=d.media_id WHERE d.source_root_id=:r AND d.updated_at>s.checked"""
    ids=set(sql(db,q,s=b["scope"],r=b["root_id"]).scalars())
    # The media table has no updated_at. Compare a compact name/content stamp;
    # no reading of image bytes, no per-file re-registration at boot.
    ids.update(sql(db,"""SELECT m.id FROM blombooru_media m JOIN violet_source_survey s ON s.media_id=m.id
        LEFT JOIN (SELECT media_id,count(*) n FROM blombooru_dynamic_source_items
                   WHERE source_root_id=:root GROUP BY media_id) d ON d.media_id=m.id
        LEFT JOIN (SELECT media_id,count(*) n FROM violet_daily_item
                   WHERE scope=:s GROUP BY media_id) i ON i.media_id=m.id
        LEFT JOIN (SELECT media_id,count(*) n FROM blombooru_source_metadata_records
                   WHERE provider='pixiv' GROUP BY media_id) r ON r.media_id=m.id
        WHERE s.scope=:s AND s.stamp IS DISTINCT FROM concat_ws(':',
          md5(jsonb_build_array(m.hash,m.filename,m.path,m.source,m.width,m.height,m.file_size)::text),
          coalesce(d.n,0),coalesce(i.n,0),coalesce(r.n,0))""",s=b["scope"],root=b["root_id"]).scalars())
    return sorted(ids,reverse=True)


def check(db,b,edge,*,online=False):
    c=row(db,"SELECT * FROM violet_daily_control WHERE id=1 FOR SHARE")
    if not c or not admitted(b,c) or (online and not c["options"].get("online")):
        return None
    if c["options"]["library_mode"]=="pilot" and edge["version"] not in c["options"].get("library_probes",[]):
        return None
    current=row(db,"""SELECT * FROM violet_source_edge WHERE version=:v AND scope=:s AND NOT denied
          AND basis=:x AND updated=:u AND state=ANY(:due) FOR UPDATE""",v=edge["version"],s=b["scope"],
          x=edge["basis"],u=edge["updated"],due=list(DUE))
    if not current:
        return None
    media=inputs(db,b,[edge["media_id"]],lock=True).get(edge["media_id"])
    if not media or digest(media)!=current["basis"] or current["content_hash"]!=media["hash"]:
        return None
    _,offers=claims(media,b.get("archive",{}))
    if offers.get((edge["work"],edge["claim"]))!=edge["proof"]:
        return None
    return media


def publish(db,b,edge,active):
    media=check(db,b,edge)
    if not media or not active():
        db.rollback()
        return "paused"
    work=row(db,"""SELECT * FROM violet_daily_work WHERE provider='pixiv' AND work=:w
           AND state='ready' FOR UPDATE""",w=edge["work"])
    if not work:
        return "retry"
    pg=max(0,edge["claim"])
    page=work["metadata"].get(str(pg))
    if not page or page["work_id"]!=edge["work"] or page["page_index"]!=pg:
        return "page_mismatch"
    if edge["proof"].get("creator") and edge["proof"]["creator"]!=page.get("creator_id"):
        return "identity_mismatch"
    if edge["claim"]==-1 and page.get("page_count")!=1:
        return "page_unknown"
    dims=page.get("dimensions")
    if pg==0 and dims and all(dims):
        w,h=dims
        # Pixiv's width and height refer to the cover only. A rescale is
        # plausible, an incompatible aspect ratio is independent contrary evidence.
        if abs(w*media["height"]-h*media["width"]) > .006*h*media["width"]:
            return "dimensions_conflict"
    item=dict(edge,page=pg)
    (labels,decisions,missing),readings=daily_local.interpret(db,item,work,page)
    revision=digest([edge["version"],edge["basis"],work["revision"],labels,decisions,
                     edge["facts"].get("corrections",{})])
    terms,graph=projection(db,page,revision,labels,decisions)
    if not terms or not any(k=="page" for n,k,t in terms) or not any(k=="artist" for n,k,t in terms):
        raise ValueError("incomplete_projection")
    previous={(n,k,t):(label,ev)for n,k,t,label,ev in sql(db,"""SELECT node,kind,term,label,evidence
        FROM violet_source_support WHERE version=:v AND revision=:r""",v=edge["version"],r=edge["revision"])}
    if not active():
        db.rollback()
        return "paused"
    if edge["revision"]!=revision or previous!=terms:
        sql(db,"DELETE FROM violet_source_support WHERE version=:v AND revision=:r",
            v=edge["version"],r=edge["revision"])
        db.execute(text("""INSERT INTO violet_source_support(version,revision,media_id,node,kind,term,label,evidence)
          VALUES(:v,:r,:m,:node,:kind,:term,:label,CAST(:ev AS jsonb))"""),[
            dict(v=edge["version"],r=revision,m=edge["media_id"],node=n,kind=k,term=t,label=label,ev=pack(ev))
            for (n,k,t),(label,ev)in terms.items()])
        advance(db)
    facts=dict(readings,work_revision=work["revision"],graph=graph,source_terms_pending=missing,failures=0)
    trail=event(edge,"publish") if edge["revision"]!=revision else "[]"
    sql(db,"""UPDATE violet_source_edge SET page=:p,revision=:r,state='ready',facts=facts||CAST(:data AS jsonb),
        updated=clock_timestamp(),trail=trail||CAST(:trail AS jsonb) WHERE version=:v""",
        p=pg,r=revision,data=pack(facts),trail=trail,v=edge["version"])
    db.commit()
    return "ready"


def summary(db,c):
    if not supplement_installed(db):
        return None
    scope=c["scope"]
    result=dict(row(db,"""SELECT count(*) total,count(*) FILTER(WHERE s.media_id IS NOT NULL) checked,
          count(*) FILTER(WHERE s.state='weak') weak,
          count(*) FILTER(WHERE s.state IN ('conflict','missing')) review,
          count(*) FILTER(WHERE s.state='no_hint') no_hint
          FROM blombooru_media m LEFT JOIN violet_source_survey s ON s.media_id=m.id AND s.scope=:s
          WHERE """+IMAGES,s=scope))
    result.update(dict(row(db,"""SELECT count(DISTINCT s.media_id) searchable,
             count(DISTINCT s.media_id) FILTER(WHERE s.kind='translation') translated,
             count(DISTINCT s.media_id) FILTER(WHERE i.facts->>'source_complete'='true') full,
             count(DISTINCT s.media_id) FILTER(WHERE i.facts->>'relation_gaps'='0') relations,
             count(DISTINCT s.media_id) FILTER(WHERE (i.facts->>'label_gaps')::int>0) labels
             """+EXTRA+" WHERE i.scope=:s",s=scope)))
    result.update(dict(row(db,"""SELECT count(DISTINCT e.media_id) FILTER(WHERE e.state=ANY(:due)) queued,
            count(DISTINCT e.media_id) FILTER(WHERE w.audit->>'last_request'='inflight' AND w.next_try>now()) inflight,
            count(DISTINCT e.media_id) FILTER(WHERE e.state NOT IN ('ready','withdrawn') AND NOT e.state=ANY(:due)) held
            FROM violet_source_edge e LEFT JOIN violet_daily_work w ON w.provider=e.provider AND w.work=e.work
            WHERE e.scope=:s""",s=scope,due=list(DUE))))
    result["unchecked"]=result["total"]-result["checked"]
    result["mode"]=c["options"].get("library_mode")
    return result


def pick(db,b,c,remote=True):
    pilot=c["options"]["library_mode"]=="pilot"
    return row(db,"""SELECT e.* FROM violet_source_edge e LEFT JOIN violet_daily_work w
       ON w.provider='pixiv' AND w.work=e.work
       WHERE e.scope=:s AND NOT e.denied AND e.state=ANY(:due) AND e.available<=clock_timestamp()
         AND (NOT :trial OR e.version=ANY(:probes))
         AND (:remote OR e.state IN ('local','rebuild','terms_retry')
                OR (w.state='ready' AND jsonb_exists(w.metadata,greatest(0,e.claim)::text)))
       ORDER BY CASE WHEN e.state='local' THEN 0
                     WHEN e.state IN ('rebuild','terms_retry') THEN 3
                     WHEN w.state='ready' AND jsonb_exists(w.metadata,greatest(0,e.claim)::text) THEN 1
                     ELSE 2 END,e.available,e.media_id DESC LIMIT 1""",
        s=b["scope"],trial=pilot,probes=c["options"].get("library_probes",[]),due=list(DUE),remote=remote)


def process(db,b,edge,channel,active):
    args=dict(edge,page=edge["claim"])
    sql(db,"SET LOCAL lock_timeout='1200ms'")
    sql(db,"SET LOCAL statement_timeout='5s'")
    try:
        if not active():
            db.rollback()
            return "paused"
        if not check(db,b,edge):
            db.rollback()
            if active():
                register(db,b,[edge["media_id"]])
                db.commit()
            return "changed"
        db.commit()
        outcome=daily_pixiv.fetch_work(db,args,channel,active,b.get("history",{}),archive=b.get("archive"),
            authorize=lambda:active() and check(db,b,edge,online=channel is not None))
        if outcome=="ready":
            outcome=publish(db,b,edge,active)
            if outcome=="ready":
                return outcome
    except daily_pixiv.ChannelError as exc:
        outcome=exc.reason
    except Exception:
        db.rollback()
        failures=edge["facts"].get("failures",0)+1
        status="terms_retry" if edge["revision"] else "recover" if failures<3 else "failed"
        sql(db,"""UPDATE violet_source_edge SET available=now()+interval '5 minutes',state=:state,
            facts=facts||CAST(:data AS jsonb),updated=clock_timestamp() WHERE version=:v AND updated=:u""",
            state=status,data=pack({"failures":failures}),v=edge["version"],u=edge["updated"])
        db.commit()
        raise
    db.rollback()
    delay={"cooldown":2.1,"retry":90,"awaiting_provider":90,"transport":180,
           "rate_limited":300,"provider_response":300,"paused":10}.get(outcome,60)
    if edge["revision"] and outcome not in ("page_mismatch","dimensions_conflict","page_unknown"):
        outcome="terms_retry"
    sql(db,"""UPDATE violet_source_edge SET state=:state,updated=clock_timestamp(),
          available=now()+make_interval(secs=>:secs) WHERE version=:v AND updated=:u AND NOT denied""",
        state=outcome,secs=delay,v=edge["version"],u=edge["updated"])
    db.commit()
    return outcome
