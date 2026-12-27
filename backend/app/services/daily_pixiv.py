"""Work-scoped metadata. Only a version-owned record can initiate a lookup."""
from datetime import timedelta

from ..models import SourceMetadataRecord
from .daily import advance, change, current, digest, now, prior_for_version, row, sql, pack, supplement_installed
from .daily_gallery import ChannelError, Gallery
from .daily_projection import clean_page, conflicts, publish
from . import pixiv_metadata_ingestion_service as px
from .pixiv_product_media_binding import verified_local_binding_provenance


def compatible_pages(db, work):
    records = db.query(SourceMetadataRecord).filter_by(
        provider="pixiv", source_work_id=work).filter(
        SourceMetadataRecord.status.in_(px.CANONICAL_COMPLETE_STATUSES)).all()
    pages = {}
    for rec in records:
        if (rec.provider_record_key or "").startswith("daily:") or not verified_local_binding_provenance(rec):
            continue
        try:
            raw, = px.normalize_gallery_dl_records([rec.raw_metadata_json], work)
        except (ValueError, TypeError, px.PixivMetadataGateError):
            continue
        if raw["page_index"] != rec.source_page_index or raw["creator_id"] != rec.artist_id:
            continue
        page = clean_page(raw)
        k = str(rec.source_page_index)
        if k in pages and pages[k] != page:
            raise ChannelError("conflict")
        pages[k] = page
    return pages


def evidence(db, work, pages, *, origin, audit, expected=None):
    """Transactional cache correction. No propagation to unselected record ids."""
    if not pages or any(p["work_id"] != work or str(p["page_index"]) != k for k, p in pages.items()):
        raise ValueError("wrong_page")
    authors = {p.get("creator_id") for p in pages.values()}
    if len(authors) != 1 or not all(authors):
        raise ChannelError("identity_mismatch")
    before = row(db, """SELECT * FROM violet_daily_work WHERE provider='pixiv' AND work=:w
                        FOR UPDATE""", w=work)
    if expected != (before and before["revision"]):
        raise ValueError("stale_provider_plan")
    audit = {**(before["audit"] if before else {}), **audit, "last_request":"ready",
             "observed_at":now().isoformat(),"origin":origin}
    if before and before["state"] == "ready" and before["metadata"] == pages:
        sql(db,"""UPDATE violet_daily_work SET audit=CAST(:a AS jsonb),updated=clock_timestamp(),
                next_try=NULL WHERE work=:w AND provider='pixiv'""",w=work,a=pack(audit))
        db.commit()
        return before["revision"]
    if before and before["revision"]:
        prior = before["metadata"]
        if prior and {p["creator_id"] for p in prior.values()} != {p["creator_id"] for p in pages.values()}:
            raise ChannelError("identity_mismatch")
        audit = {**audit, "previous": {"revision": before["revision"], "origin": before["audit"].get("origin"),
                                     "metadata": prior}}
    # Keep only the actual published revisions, per page. A partial response
    # cannot erase another verified page. A smaller *proved* page count can.
    revoked = []
    if before and before["state"] == "ready":
        counts = {p.get("page_count") for p in pages.values()}
        if len(counts) != 1:
            raise ChannelError("page_mismatch")
        total = next(iter(counts))
        missing = {k:p for k,p in before["metadata"].items() if k not in pages}
        revoked = [int(k) for k in missing if total and int(k)>=total]
        pages = {**{k:p for k,p in missing.items() if int(k) not in revoked}, **pages}
        audit["serving"] = {str(k):list(revs) for k,revs in sql(db,"""SELECT page,
            array_agg(DISTINCT facts->>'work_revision') FROM violet_daily_item
            WHERE live AND work=:w AND revision IS NOT NULL GROUP BY page""",w=work)
            if str(k) in pages}
        if supplement_installed(db):
            for k, rev in sql(db, """SELECT DISTINCT page,facts->>'work_revision' FROM violet_source_edge
                    WHERE work=:w AND revision IS NOT NULL AND NOT denied""",w=work):
                if str(k) in pages and rev and rev not in audit["serving"].setdefault(str(k),[]):
                    audit["serving"][str(k)].append(rev)
    revision = digest([origin, expected, pages, now()])
    sql(db, """INSERT INTO violet_daily_work(provider,work,state,revision,metadata,audit)
           VALUES('pixiv',:w,'ready',:rev,CAST(:d AS jsonb),CAST(:a AS jsonb))
           ON CONFLICT(provider,work) DO UPDATE SET state='ready', revision=excluded.revision,
           metadata=excluded.metadata, audit=excluded.audit, updated=now(),next_try=NULL""",
        w=work, rev=revision, d=pack(pages), a=pack({**audit, "origin": origin}))
    if supplement_installed(db):
        sql(db,"""UPDATE violet_source_edge SET state=CASE WHEN page=ANY(:gone) THEN 'page_mismatch'
              ELSE 'rebuild' END,available=now(), updated=clock_timestamp()
              WHERE work=:w AND NOT denied AND state IN ('ready','terms_retry','page_mismatch','awaiting_provider')
              AND (revision IS NOT NULL OR jsonb_exists(CAST(:pages AS jsonb),greatest(0,claim)::text))""",
            gone=revoked,w=work,pages=pack(pages))
    if before and before["revision"]:
        sql(db,"""UPDATE violet_daily_item SET state='downstream', available=now(),
            facts=(facts-'source_next')||jsonb_build_object('republish',true), updated=clock_timestamp()
            WHERE live AND work=:w AND revision IS NOT NULL AND NOT page=ANY(:gone)""",w=work,gone=revoked)
        if revoked:
            sql(db,"""UPDATE violet_daily_item SET state='attention',reason='page_mismatch',
               facts=facts-'republish',stages=stages||'{"source":"page_mismatch"}'::jsonb,updated=clock_timestamp()
               WHERE live AND work=:w AND page=ANY(:gone)""",w=work,gone=revoked)
    advance(db)
    db.commit()
    return revision


def fetch_for_item(db, v, channel, is_active, history, *, refresh=False, archive=None):
    work = v["work"]
    if not work:
        return v["stages"]["source"]
    source = db.get(SourceMetadataRecord, v["record_id"])
    if (not v["live"] or not source or source.provider_record_key != "daily:" + v["version"]
            or source.provider != "pixiv" or source.media_id != v["media_id"]
            or (source.source_work_id, source.source_page_index) != (work, v["page"])
            or source.binding_revision != v["facts"]["record_revision"]
            or source.status not in px.OPEN_ACQUISITION_STATES | {px.PixivMetadataState.COMPLETE.value}
            or conflicts(db, v["media_id"], work, v["page"])
            or prior_for_version(v["relative_path"])[:3] != ("pending", work, v["page"])):
        return "conflict"
    return fetch_work(db,v,channel,is_active,history,refresh=refresh,archive=archive)


def fetch_work(db, v, channel, is_active, history, *, refresh=False, archive=None, authorize=None):
    """One work ledger, cooldown and single in-flight claim for both owners."""
    work = v["work"]
    info = row(db, "SELECT * FROM violet_daily_work WHERE provider='pixiv' AND work=:w", w=work)
    page = str(max(0,v["page"]))
    if info and info["state"] == "ready" and not refresh:
        if page in info["metadata"]:
            return "ready"
        if any(p.get("page_count") and int(page)>=p["page_count"] for p in info["metadata"].values()):
            return "page_mismatch"
    if not refresh and (not info or info["state"]=="ready"):
        prior = (info or {}).get("metadata",{})
        archived = (archive or {}).get("cache",{}).get(work,{})
        local = compatible_pages(db, work)
        if len({p["creator_id"] for group in (prior,local,archived) for p in group.values()})>1:
            return "conflict"
        cached = {**archived, **local, **prior}
        if page in cached:
            if not is_active() or (authorize is not None and not authorize()):
                db.rollback()
                return "paused"
            evidence(db, work, cached, origin="local", audit={"cache_hit": True, "archive":page in archived},
                     expected=(info or {}).get("revision"))
            return "ready"
        if any(p.get("page_count") and int(page)>=p["page_count"] for p in cached.values()):
            return "page_mismatch"
        if work in (archive or {}).get("holds",{}):
            return "remote_unavailable"
        if info and info["audit"].get("last_request") in ("private","remote_unavailable","identity_mismatch"):
            return info["audit"]["last_request"]
    if info and info["state"] in ("private", "remote_unavailable", "identity_mismatch", "conflict",
                                  "exhausted", "page_mismatch"):
        return info["state"]
    if info and info["next_try"] and info["next_try"] > now():
        return "retry"
    if channel is None:
        return "awaiting_provider"
    if not is_active():
        return "paused"
    sql(db, "SELECT pg_advisory_xact_lock(27242604)")
    allowed = authorize() if authorize is not None else row(db, """SELECT i.record_id FROM violet_daily_item i JOIN violet_daily_control c
        ON c.id=1 AND c.scope=i.scope AND c.enabled AND NOT c.paused
        JOIN blombooru_source_metadata_records r ON r.id=i.record_id AND r.media_id=i.media_id
        AND r.binding_revision=(i.facts->>'record_revision')::int
        WHERE i.live AND i.version=:v AND i.work=:w AND i.record_id=:rid FOR UPDATE OF i""",
        v=v["version"], w=work, rid=v.get("record_id"))
    if not allowed:
        db.rollback()
        return "paused"
    old = row(db, "SELECT * FROM violet_daily_work WHERE provider='pixiv' AND work=:w FOR UPDATE", w=work)
    if (old and old["updated"]) != (info and info["updated"]):
        db.rollback()
        return "retry"
    count = max(history.get(work, 0), old["attempts"] if old else 0)
    if count >= 3:
        db.rollback()
        return "exhausted"
    wait = sql(db, """SELECT EXTRACT(EPOCH FROM max(GREATEST(updated+interval '2050 milliseconds',
                  CASE WHEN state='rate_limited' OR audit->>'last_request'='rate_limited' THEN next_try ELSE NULL END))-clock_timestamp())
                  FROM violet_daily_work WHERE provider='pixiv' AND attempts>0""").scalar()
    if wait is not None and wait > 0:
        db.rollback()
        return "cooldown"
    audit = dict(old["audit"]) if old else {}
    if old and old["state"] == "inflight" and old["next_try"] > now():
        db.rollback()
        return "retry"
    audit["last_request"] = "inflight"
    if refresh:
        audit["refresh_at"] = now().isoformat()
    event = {"refresh":refresh, "at":now().isoformat(), "number":count+1, "version":v["version"], "record":v.get("record_id"),"owner":"library" if authorize else "daily"}
    audit.setdefault("attempts", []).append(event)
    sql(db, """INSERT INTO violet_daily_work(provider,work,state,attempts,next_try,audit)
        VALUES('pixiv',:w,'inflight',:n,now()+interval '15 minutes',CAST(:a AS jsonb))
        ON CONFLICT(provider,work) DO UPDATE SET state=CASE WHEN violet_daily_work.state='ready'
        THEN 'ready' ELSE 'inflight' END,attempts=excluded.attempts,
        next_try=excluded.next_try,audit=excluded.audit,updated=clock_timestamp()""",
        w=work, n=count+1, a=pack(audit))
    db.commit()
    state, delay, pages = "transport", 180, None
    def allowed_now():
        try:
            return is_active() and (authorize is None or authorize())
        finally:
            # No database transaction spans an HTTP request or the rate wait.
            db.rollback()

    try:
        output = (channel.fetch(work, allowed=allowed_now) if isinstance(channel, Gallery)
                  else channel.fetch(work))
        normalized = px.normalize_gallery_dl_records(output, work)
        pages = {str(p["page_index"]): clean_page(p) for p in normalized}
        state = "ready" if pages else "provider_response"
        if pages and (len({x["creator_id"] for x in pages.values()}) != 1
                      or not all(x["creator_id"] for x in pages.values())):
            state = "identity_mismatch"
    except ChannelError as exc:
        state, delay = exc.reason, exc.delay
    except px.PixivMetadataGateError:
        state = "identity_mismatch"
    except Exception:
        state = "transport"
    if not is_active() and state=="ready":
        state = "paused"
    event.update(http=list(channel.calls), outcome=state, finished=now().isoformat())
    if state == "ready" and old and old["metadata"] and (
            {p["creator_id"] for p in pages.values()} != {p["creator_id"] for p in old["metadata"].values()}):
        state = "identity_mismatch"
        event["outcome"] = state
    audit["last_request"] = state
    if state == "ready":
        event["names"] = sum(p["translation_fields"]["names"] for p in pages.values())
        event["translated"] = sum(len(p["translated"]) for p in pages.values())
        if refresh:
            prior = (old or {}).get("metadata",{})
            event["gained"] = sum(len(set(p["translated"].items()) -
                set(prior.get(k,{}).get("translated",{}).items())) for k,p in pages.items())
        evidence(db, work, pages, origin=channel.origin, audit=audit,
                 expected=old["revision"] if old else None)
        return "ready" if page in pages else "page_mismatch"
    invalid = state in ("identity_mismatch","private","remote_unavailable","conflict") and not (
        old and old["state"]=="ready" and old["revision"])
    if invalid and old and old["revision"]:
        sql(db,"""UPDATE violet_daily_item SET state='attention',reason=:s,updated=clock_timestamp(),
            stages=stages||CAST(:data AS jsonb),facts=facts-'republish'
            WHERE live AND work=:w AND revision IS NOT NULL""",s=state,w=work,data=pack({"source":state}))
    serving = old and old["state"]=="ready" and old["revision"] and not invalid
    sql(db, """UPDATE violet_daily_work SET audit=CAST(:a AS jsonb), state=:s,updated=clock_timestamp(),
               next_try=:due WHERE provider='pixiv' AND work=:w""", a=pack(audit), s="ready" if serving else state,
        w=work, due=now()+timedelta(seconds=max(60, delay)))
    advance(db)
    db.commit()
    return state


def process(db, version, channel, is_active, history, *, refresh=False, archive=None):
    item = current(db, version)
    try:
        state = fetch_for_item(db, item, channel, is_active, history, refresh=refresh, archive=archive)
    except ChannelError as exc:
        state = exc.reason
    if state == "ready":
        from .daily_local import source_terms
        # A correction, the page revision, its readings and its support must agree.
        # Fetch has finished. Hold only these two rows over local work, never HTTP.
        sql(db, "SET LOCAL lock_timeout='1200ms'")
        sql(db, "SET LOCAL statement_timeout='5s'")
        item = row(db, """SELECT i.* FROM violet_daily_item i JOIN violet_daily_work w
            ON w.provider='pixiv' AND w.work=i.work AND w.state='ready'
            WHERE i.live AND i.version=:v FOR UPDATE OF i,w""", v=version)
        if not item:
            db.rollback()
            return "retry"
        try:
            translations, decisions, missing = source_terms(db, item)
        except Exception:
            # No destructive fallback to an empty translation/decision set. Keep
            # the old page serving until an independent read of the new one succeeds.
            db.rollback()
            change(db, version, stages={"source_translation":"retry"},
                   facts={"republish":True, "source_next":(now()+timedelta(minutes=5)).isoformat()})
            db.commit()
            return "terms_retry"
        change(db, version, stages={"source_translation":"awaiting_budget" if missing else "ready"},
               facts={"source_terms_pending":missing, "source_next":None})
        publish(db, version, translations=translations, decisions=decisions)
    elif refresh and item["revision"]:
        change(db, version, facts={"refresh":state})
        db.commit()
    else:
        change(db, version, stages={"source": state},facts={"republish":False})
        db.commit()
    return state
