"""Work-scoped metadata. Only a version-owned record can initiate a lookup."""
from datetime import timedelta

from ..models import SourceMetadataRecord
from .daily import advance, change, current, digest, now, prior_for_version, row, sql, pack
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
    if len({p.get("creator_id") for p in pages.values()}) != 1:
        raise ChannelError("identity_mismatch")
    before = row(db, """SELECT * FROM violet_daily_work WHERE provider='pixiv' AND work=:w
                        FOR UPDATE""", w=work)
    if expected != (before and before["revision"]):
        raise ValueError("stale_provider_plan")
    if before and before["state"] == "ready" and before["metadata"] == pages:
        return before["revision"]
    if before and before["revision"]:
        prior = before["metadata"]
        if prior and {p["creator_id"] for p in prior.values()} != {p["creator_id"] for p in pages.values()}:
            raise ChannelError("identity_mismatch")
        audit = {**audit, "previous": {"revision": before["revision"], "origin": before["audit"].get("origin"),
                                     "metadata": prior}}
    revision = digest([origin, expected, pages, now()])
    sql(db, """INSERT INTO violet_daily_work(provider,work,state,revision,metadata,audit)
           VALUES('pixiv',:w,'ready',:rev,CAST(:d AS jsonb),CAST(:a AS jsonb))
           ON CONFLICT(provider,work) DO UPDATE SET state='ready', revision=excluded.revision,
           metadata=excluded.metadata, audit=excluded.audit, updated=now(),next_try=NULL""",
        w=work, rev=revision, d=pack(pages), a=pack({**audit, "origin": origin}))
    if before and before["revision"]:
        # All previous incidences become invisible via the revision join even
        # before the corresponding re-publication tasks have been consumed.
        sql(db, """UPDATE violet_daily_item SET state='downstream', available=now(),
                 stages=stages||'{"source":"pending"}'::jsonb, facts=facts-'source_next', updated=clock_timestamp()
                 WHERE live AND work=:w AND revision IS NOT NULL""", w=work)
    advance(db)
    db.commit()
    return revision


def fetch_for_item(db, v, channel, is_active, history, *, refresh=False):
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
    info = row(db, "SELECT * FROM violet_daily_work WHERE provider='pixiv' AND work=:w", w=work)
    page = str(v["page"])
    if info and info["state"] == "ready" and not refresh:
        if page in info["metadata"]:
            return "ready"
        if info["audit"].get("origin") != "local":
            return "page_mismatch"
    if not info and not refresh:
        cached = compatible_pages(db, work)
        if page in cached:
            evidence(db, work, cached, origin="local", audit={"cache_hit": True})
            return "ready"
    if info and info["state"] in ("private", "remote_unavailable", "identity_mismatch", "conflict",
                                  "authentication", "exhausted", "page_mismatch"):
        return info["state"]
    if info and info["next_try"] and info["next_try"] > now():
        return "retry"
    if channel is None:
        return "awaiting_provider"
    if not is_active():
        return "paused"
    sql(db, "SELECT pg_advisory_xact_lock(27242604)")
    allowed = row(db, """SELECT i.record_id FROM violet_daily_item i JOIN violet_daily_control c
        ON c.id=1 AND c.scope=i.scope AND c.enabled AND NOT c.paused
        JOIN blombooru_source_metadata_records r ON r.id=i.record_id AND r.media_id=i.media_id
        AND r.binding_revision=(i.facts->>'record_revision')::int
        WHERE i.live AND i.version=:v AND i.work=:w AND i.record_id=:rid FOR UPDATE OF i""",
        v=v["version"], w=work, rid=v["record_id"])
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
                  CASE WHEN state='rate_limited' THEN next_try ELSE NULL END))-clock_timestamp())
                  FROM violet_daily_work WHERE provider='pixiv' AND attempts>0""").scalar()
    if wait is not None and wait > 0:
        db.rollback()
        return "cooldown"
    audit = dict(old["audit"]) if old else {}
    if old and old["state"] == "inflight" and old["next_try"] > now():
        db.rollback()
        return "retry"
    event = {"at":now().isoformat(), "number":count+1, "version":v["version"], "record":v["record_id"]}
    audit.setdefault("attempts", []).append(event)
    sql(db, """INSERT INTO violet_daily_work(provider,work,state,attempts,next_try,audit)
        VALUES('pixiv',:w,'inflight',:n,now()+interval '15 minutes',CAST(:a AS jsonb))
        ON CONFLICT(provider,work) DO UPDATE SET state='inflight',attempts=excluded.attempts,
        next_try=excluded.next_try,audit=excluded.audit,updated=clock_timestamp()""",
        w=work, n=count+1, a=pack(audit))
    db.commit()
    state, delay, pages = "transport", 180, None
    def allowed_now():
        try:
            return is_active()
        finally:
            # No database transaction spans an HTTP request or the rate wait.
            db.rollback()

    try:
        output = (channel.fetch(work, allowed=allowed_now) if isinstance(channel, Gallery)
                  else channel.fetch(work))
        normalized = px.normalize_gallery_dl_records(output, work)
        pages = {str(p["page_index"]): clean_page(p) for p in normalized}
        state = "ready" if pages else "provider_response"
        if len({x["creator_id"] for x in pages.values()}) > 1:
            state = "identity_mismatch"
    except ChannelError as exc:
        state, delay = exc.reason, exc.delay
    except px.PixivMetadataGateError:
        state = "identity_mismatch"
    except Exception:
        state = "transport"
    event.update(http=channel.calls, outcome=state, finished=now().isoformat())
    if state == "ready" and old and old["metadata"] and (
            {p["creator_id"] for p in pages.values()} != {p["creator_id"] for p in old["metadata"].values()}):
        state = "identity_mismatch"
        event["outcome"] = state
    if state == "ready":
        evidence(db, work, pages, origin=channel.origin, audit=audit,
                 expected=old["revision"] if old else None)
        return "ready" if page in pages else "page_mismatch"
    sql(db, """UPDATE violet_daily_work SET audit=CAST(:a AS jsonb), state=:s,updated=clock_timestamp(),
               next_try=:due WHERE provider='pixiv' AND work=:w""", a=pack(audit), s=state,
        w=work, due=now()+timedelta(seconds=max(60, delay)))
    advance(db)
    db.commit()
    return state


def process(db, version, channel, is_active, history):
    item = current(db, version)
    try:
        state = fetch_for_item(db, item, channel, is_active, history)
    except ChannelError as exc:
        state = exc.reason
    if state == "ready":
        from .daily_local import source_terms
        try:
            translations, decisions, missing = source_terms(db, item)
            terms = "awaiting_budget" if missing else "ready"
        except Exception:
            # Do not lose authenticated direct retrieval on a dictionary error.
            db.rollback()
            translations, decisions, missing, terms = {}, {}, [], "retry"
        change(db, version, stages={"source_translation":terms}, facts={"source_terms_pending": missing})
        db.commit()
        publish(db, version, translations=translations, decisions=decisions)
    else:
        change(db, version, stages={"source": state})
        db.commit()
    return state
