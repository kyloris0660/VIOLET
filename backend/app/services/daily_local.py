"""Local content inference and per-term localization. No network on this path."""
import re
from types import SimpleNamespace

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from ..config import settings
from ..models import DynamicSourceItem, Media, TagTranslation
from ..utils.search_parser import _translation_alias_trusted_for_search, invalidate_translation_cache
from . import manual_sync_execute_service as core
from .daily import POLICY, advance, change, current, digest, now, pack, row, sql
from .daily_projection import existing_neighbours, key, parse_parenthetical, _unsafe_text_reason
from .tag_localization_policy import is_translation_effectively_accepted, is_display_alias_manually_revoked
from .tag_localization_service import _load_static_dict

CLIP = "d15189d7028b43f1d3e65039190477f6af591c2a"
WD = "627aef95638667ddcaa3ac8ae625e88ea5b02f51"
EN = re.compile(r"^[A-Za-z0-9_ ()+'-]{1,100}$")
ZH = re.compile(r"[\u3400-\u9fff]")
KANA = re.compile(r"[\u3040-\u30ff]")


def canonical(word):
    return re.sub(r"\s+", "_", word.strip().casefold()) if EN.fullmatch(word) else word.strip()


def dictionary(db, words):
    names = {canonical(w) for w in words}
    static = _load_static_dict().get("tags", {})
    found = {name: (static[name], "static") for name in names if name in static}
    blocked = {name for name in names if not is_translation_effectively_accepted(name)}
    if names:
        for item in db.query(TagTranslation).filter(
                TagTranslation.language == "zh-CN", TagTranslation.canonical_name.in_(names)):
            if item.status == "rejected":
                blocked.add(item.canonical_name)
            elif not _translation_alias_trusted_for_search(item):
                # A pending alias must not revoke the original concept or a trusted dictionary.
                continue
            elif item.display_name and not is_display_alias_manually_revoked(item.display_name):
                found[item.canonical_name] = (item.display_name, item.source)
    return {k: v for k, v in found.items() if k not in blocked}, blocked


def queue_terms(db, entries):
    """Deduplicate common words across lanes. Context-dependent judgements are revision scoped."""
    requests = {}
    for kind, original, context in entries:
        name = canonical(original) if kind == "word" else original
        ck = digest([POLICY, "zh-CN", kind, name, context])
        lang = "ja" if KANA.search(name) else "en" if EN.fullmatch(name) else "und"
        requests[ck] = dict(k=ck, kind=kind, name=name, ctx=digest(context),
            proof=pack({"policy": POLICY, "language": lang, "context": context, "target": "zh-CN"}))
    if not requests:
        return {}
    db.execute(text("""INSERT INTO violet_daily_term(cache_key,kind,original,context_key,status,provenance)
        VALUES(:k,:kind,:name,:ctx,'awaiting_budget',CAST(:proof AS jsonb))
        ON CONFLICT(cache_key) DO NOTHING"""), list(requests.values()))
    return {x.cache_key: x for x in sql(db, """SELECT cache_key,kind,original,status,result FROM violet_daily_term
        WHERE cache_key=ANY(:keys)""", keys=list(requests))}


def lookup(db, words, *, work=None, revision=None, neighbours=None):
    words = sorted(set(x.strip() for x in words if x and x.strip() and not _unsafe_text_reason(x)))
    mapping, blocked = dictionary(db, words)
    known, decisions, requests = {}, {}, []
    for raw in words:
        name = canonical(raw)
        if name in blocked:
            decisions[key(raw)] = {"manual_negative": True}
            continue
        candidates = (neighbours or {}).get(key(raw), set())
        base, context = parse_parenthetical(raw)
        if name in mapping:
            known[raw] = mapping[name][0]
        elif context or candidates:
            requests.append(("name", raw, {"work": work, "revision": revision, "context": context}))
        else:
            requests.append(("word", raw, {}))
        if context or len(candidates) > 1 or (candidates and not any(r == "work" and not c for _, r, c in candidates)):
            other=None
            if context and len(candidates)==1:
                cid, role, wc=next(iter(candidates))
                if role=="character" and wc and key(wc)==key(context):
                    other=sql(db,"SELECT primary_display_name FROM blombooru_source_concepts WHERE id=:cid AND status='active'",
                              cid=cid).scalar()
            requests.append(("relation", raw, dict(work=work, revision=revision, context=context, other=other,
                candidates=sorted([str(cid), role, ctx or ""] for cid, role, ctx in candidates))))
    items = queue_terms(db, requests)
    missing = []
    for ck, item in items.items():
        if item.status != "ready":
            missing.append(ck)
            continue
        if item.kind == "relation":
            decisions[key(item.original)] = item.result
        elif item.result.get("display") and not is_display_alias_manually_revoked(item.result["display"]):
            for raw in words:
                if (canonical(raw) if item.kind == "word" else raw) == item.original:
                    known[raw] = item.result["display"]
    return known, decisions, missing


def source_terms(db, item):
    info = row(db, "SELECT * FROM violet_daily_work WHERE provider='pixiv' AND work=:w AND state='ready'",
               w=item["work"])
    page = info["metadata"][str(item["page"])]
    revision = digest((POLICY, info["revision"], item["work"], sorted(page["tags"])))
    return lookup(db, page["tags"], work=item["work"], revision=revision, neighbours=existing_neighbours(db, page))


def localize(db, v):
    confirmed = sql(db, """SELECT t.id,t.name,t.category FROM blombooru_media_tags mt
        JOIN blombooru_tags t ON t.id=mt.tag_id WHERE mt.media_id=:mid AND mt.source='ai_wd'
        AND NOT mt.is_suggestion""", mid=v["media_id"]).all()
    words = [i.name for i in confirmed if core._tag_category_name(i.category) in core.LOCALIZABLE_TAG_CATEGORIES]
    names, _, pending = lookup(db, words)
    # The dictionary wins over machine output. Never overwrite a decision.
    static = _load_static_dict().get("tags", {})
    inserted = False
    for tag in confirmed:
        if tag.name in static or tag.name not in names:
            continue
        if sql(db, "SELECT 1 FROM violet_daily_term WHERE original=:name AND kind='word' AND status='ready'",
               name=tag.name).scalar():
            written = db.execute(insert(TagTranslation).values(
                tag_id=tag.id, canonical_name=tag.name, language="zh-CN", display_name=names[tag.name],
                source="daily", status="translated", category=core._tag_category_name(tag.category),
                provider=POLICY).on_conflict_do_nothing())
            inserted |= bool(written.rowcount)
    if inserted:
        invalidate_translation_cache()
        advance(db)
    stage = "awaiting_budget" if pending else ("ready" if words else "not_applicable")
    source=db.get(DynamicSourceItem,v["source_item_id"])
    if not source or (source.media_id,source.file_size,source.mtime_ns)!=(v["media_id"],v["size_bytes"],v["mtime_ns"]):
        raise ValueError("stale_local_binding")
    source.localization_status={"ready":"localized","not_applicable":"skipped_no_localizable_tags"}.get(stage,stage)
    change(db, v["version"], stages={"translation": stage},
           facts={"tags": len(confirmed), "localizable": len(words), "translated": len(names),
                  "local_terms_pending": pending, "translation_at": now().isoformat()})
    return stage


def inherit_tag_ownership(db, v):
    """Carry only still-owned WD rows across same-content source revisions."""
    if v["facts"].get("own_tags"):
        return
    owner = row(db, """SELECT live,facts FROM violet_daily_item
        WHERE scope=:s AND media_id=:m AND content_hash=:hash
          AND (live OR state='superseded') AND facts ? 'own_tags' AND facts->>'wd'=:wd
          AND facts->>'wd_done'='true'
        ORDER BY live DESC,updated DESC,version LIMIT 1""",
        s=v["scope"], m=v["media_id"], hash=v["content_hash"], wd=WD)
    if not owner or owner["live"]:
        return
    # Never re-claim deleted, edited, locked or human-confirmed rows.
    stamps = dict(sql(db, """SELECT tag_id,updated_at FROM blombooru_media_tags
        WHERE media_id=:m AND source='ai_wd' AND NOT is_locked""", m=v["media_id"]).all())
    links = [link for link in owner["facts"]["own_tags"]
             if stamps.get(link["tag"]) and stamps[link["tag"]].isoformat() == link["stamp"]]
    if links:
        change(db, v["version"], facts={"own_tags":links, "wd":WD, "wd_done":True})


def process(db, version, active):
    """Classify first. A suggestion is never confirmation of an identity or a search hit."""
    v = current(db, version)
    media = db.get(Media, v["media_id"])
    source = db.get(DynamicSourceItem, v["source_item_id"])
    if (not media or media.hash != v["content_hash"] or not source or source.media_id != media.id
            or (source.file_size, source.mtime_ns) != (v["size_bytes"], v["mtime_ns"])):
        raise ValueError("stale_local_binding")
    if not settings.CONTENT_CLASSIFICATION_ENABLED or settings.CONTENT_CLASSIFICATION_METHOD != "clip":
        raise RuntimeError("classification_disabled")
    if not active():
        return "paused"
    reuse_class = bool(media.content_class_locked or (media.content_class_source and
        core._media_content_class_value(media) not in {"unclassified", "none", "null"}))
    if not reuse_class:
        outcome = core._classify_imported_media(db, media.id)
        if outcome.get("error") or outcome.get("skipped"):
            raise RuntimeError("classification_unavailable")
        db.refresh(media)
    source.classification_status = "classified_reused" if reuse_class else "classified"
    cls = core._media_content_class_value(media)
    eligibility, reason = core._manual_sync_media_ai_eligibility(
        media, SimpleNamespace(classification_status=source.classification_status))
    change(db, version, facts={"class": cls, "class_reuse": reuse_class, "class_at": now().isoformat(),
        "classifier": media.content_class_model, "class_source": media.content_class_source,
        "clip": CLIP if not reuse_class else v["facts"].get("clip"), "eligibility": reason})
    db.commit()
    inherit_tag_ownership(db, v)
    if eligibility == "non_target":
        class_dependents(db,media.id,suppress=True)
        source.ai_tagging_status = "ai_tagging_skipped_non_target"
        source.localization_status = "localization_not_applicable_non_target"
        change(db, version, stages={"local": "non_target", "translation": "not_applicable"},
               facts={"local_terms_pending": [], "tags":0, "translated":0, "local_at": now().isoformat()})
        db.commit()
        return "non_target"
    if eligibility not in ("eligible", "eligible_unknown") or not settings.AI_TAGGING_ENABLED:
        raise RuntimeError("tagging_disabled")
    if not active():
        return "paused"
    if settings.AI_MODEL_NAME != "wd-swinv2-tagger-v3":
        raise RuntimeError("unverified_wd_model")
    class_dependents(db,media.id,suppress=False)
    donor = row(db, """SELECT facts FROM violet_daily_item WHERE media_id=:m AND content_hash=:hash
        AND facts->>'wd'=:wd AND facts->>'wd_done'='true' ORDER BY updated DESC LIMIT 1""",
        m=media.id, hash=media.hash, wd=WD)
    legacy = bool(sql(db, """SELECT 1 FROM blombooru_dynamic_source_items WHERE media_id=:m AND
        ai_tagging_status='ai_tagged' AND content_hash=:hash LIMIT 1""", m=media.id, hash=media.hash).scalar()
        or sql(db, """SELECT 1 FROM blombooru_media_tags WHERE media_id=:m AND source='ai_wd' LIMIT 1""",
               m=media.id).scalar())
    facts = {"wd_reuse": bool(donor or legacy), "wd_done": True,
             "wd": WD if donor or not legacy else "existing_ai_wd", "local_at": now().isoformat()}
    if not donor and not legacy:
        from .ai_tagging_service import run_ai_tagging
        db.commit()
        summary = run_ai_tagging(db, media.id, suggest_identities=True, local_files_only=True,
                                 schedule_localization=False, defer_commit=True)
        if summary.get("error") or not summary.get("predictions"):
            raise RuntimeError("tagger_unavailable")
        owned = sql(db,"""SELECT tag_id,updated_at FROM blombooru_media_tags WHERE media_id=:mid
             AND source='ai_wd' AND NOT is_locked AND NOT is_suggestion AND tag_id=ANY(:ids)""",
             mid=media.id, ids=summary.get("owned_confirmed_ids",[])).all()
        facts["own_tags"]=[dict(tag=x.tag_id,stamp=x.updated_at.isoformat()) for x in owned]
        facts.update(added=summary["tags_added"], suggestions=summary["suggestions_added"],
                     model=settings.AI_MODEL_NAME, thresholds=summary["provenance"]["thresholds"])
        advance(db)
    db.refresh(media)
    if core._media_content_class_value(media) != cls:
        db.rollback()
        raise RuntimeError("class_changed")
    source.ai_tagging_status = "ai_tagged"
    change(db, version, stages={"local": "ready"}, facts=facts)
    # Durable inference result first, then a recoverable, cheap dictionary join.
    db.commit()
    localize(db, current(db, version))
    db.commit()
    return "ready"


def active_terms(db, scope, *, ready=False, routes=("word","name")):
    # The two references are durable work lists, not all labels in the database.
    query = """WITH needed AS (
      SELECT DISTINCT jsonb_array_elements_text(coalesce(facts->'source_terms_pending','[]'::jsonb) ||
               coalesce(facts->'local_terms_pending','[]'::jsonb)) AS k FROM violet_daily_item
      WHERE scope=:s AND live AND media_id IS NOT NULL AND
            (stages->>'source'='ready' OR stages->>'local'='ready'))
      SELECT t.* FROM needed n JOIN violet_daily_term t ON t.cache_key=n.k
      WHERE t.available<=now() AND t.status=ANY(:states)
        AND (:resolved OR (
            (CASE WHEN t.status='upgrade' THEN 'dispute' ELSE t.kind END)=ANY(:routes)
            AND ((t.kind <> 'relation' AND t.status <> 'upgrade') OR (
                nullif(btrim(t.provenance#>>'{context,other}'),'') IS NOT NULL
                AND nullif(btrim(t.provenance#>>'{context,context}'),'') IS NOT NULL))))
      ORDER BY t.updated,t.cache_key LIMIT 256"""
    # Apply consumer eligibility BEFORE the page limit. Incomplete pairs remain pending.
    return sql(db,query,s=scope,resolved=ready,routes=list(routes),
               states=(["ready"] if ready else ["awaiting_budget","upgrade"])).mappings().all()


def recheck_terms(db,scope):
    # Also accept a later human or dictionary translation without a network request.
    missing=active_terms(db,scope)
    usable=[x for x in missing if x["kind"] in ("word","name")]
    words,blocked=dictionary(db,[x["original"] for x in usable]) if usable else ({},set())
    for t in usable:
        name=canonical(t["original"])
        if name in words and name not in blocked:
            display,origin=words[name]
            sql(db,"""UPDATE violet_daily_term SET status='ready',result=CAST(:result AS jsonb),
                updated=clock_timestamp() WHERE cache_key=:k AND status='awaiting_budget'""",
                result=pack({"display":display,"origin":origin}),k=t["cache_key"])
        elif len(missing)==256:
            sql(db,"UPDATE violet_daily_term SET updated=clock_timestamp() WHERE cache_key=:k",
                k=t["cache_key"])
    resolved=[x["cache_key"] for x in active_terms(db,scope,ready=True)]
    if resolved:
        for field,lane,stage in (("source_terms_pending","source","source"),("local_terms_pending","local","translation")):
            sql(db,f"""UPDATE violet_daily_item SET state='downstream',available=now(),
                updated=clock_timestamp(),stages=stages||CAST(:new AS jsonb)
                WHERE scope=:s AND live AND stages->>'{lane}'='ready'
                AND jsonb_exists_any(facts->'{field}',:keys)""",
                keys=resolved,new=pack({stage:"pending"}),s=scope)
    db.commit()


def consume_missing(db,binding,active):
    """Only public provider and WD labels. A model answer is never an identity decision by itself."""
    from . import daily_budget as budget
    budget.check_book(binding.get("book"), now())
    if not active():
        return False
    words=[]
    kind=None
    for t in active_terms(db,binding["scope"],routes=binding["book"].get("verified_routes",{})):
        k=t["kind"] if t["status"]!="upgrade" else "dispute"
        if k not in binding["book"].get("verified_routes",{}) or kind not in (None,k):
            continue
        ctx=t["provenance"]["context"]
        word=dict(key=t["cache_key"],label=t["original"],context=ctx.get("context"))
        if k in ("relation","dispute"):
            # Restrict disambiguation to an evidenced contextual pair. Never send ids.
            other=ctx.get("other")
            if not other or not ctx.get("context"):
                continue
            word.update(other=other)
        try:
            budget.request(k,words+[word])
        except budget.BillingBlocked:
            if words:
                break
            sql(db,"""UPDATE violet_daily_term SET status='needs_review', updated=clock_timestamp()
                   WHERE cache_key=:k""",k=t["cache_key"])
            continue
        kind=k
        words.append(word)
        if len(words)==12:
            break
    db.commit()
    if not words or not active():
        return False
    rid,receipt=budget.dispatch(db,binding,kind,words)
    for word,answer in zip(words,receipt,strict=True):
        result=dict(request=rid,prompt=budget.PROMPT,model=budget.ROUTE[kind],answer=answer["answer"])
        state="needs_review"
        if kind in ("word","name") and answer["answer"]=="translation":
            label=answer["display"]
            if not _unsafe_text_reason(label) and not is_display_alias_manually_revoked(label):
                state="ready"
                result["display"]=label
        elif kind=="relation" and answer["answer"]=="uncertain":
            state="upgrade"
        elif kind in ("relation","dispute") and answer["answer"]=="distinct":
            state="ready"
            result["disposition"]="cannot_link"
        sql(db,"""UPDATE violet_daily_term SET result=CAST(:data AS jsonb),status=:state,attempts=attempts+1,
            updated=clock_timestamp() WHERE cache_key=:k AND status IN ('awaiting_budget','upgrade')""",
            data=pack(result),state=state,k=word["key"])
    db.commit()
    recheck_terms(db,binding["scope"])
    return True


def class_dependents(db,media_id, *, suppress):
    # Reclassification can only change our exact unlocked high-confidence rows.
    # No deleted, confirmed, edited or independently supported tag is restored.
    from ..routes.media import update_tag_counts
    affected=[]
    for owner,links in sql(db,"""SELECT version,facts->'own_tags' FROM violet_daily_item
            WHERE media_id=:m AND live AND facts ? 'own_tags'""",m=media_id).all():
        dirty=False
        for link in links:
            if link.get("hidden",False)==suppress:
                continue
            stamp=sql(db,"""UPDATE blombooru_media_tags SET is_suggestion=:hide,updated_at=clock_timestamp()
                WHERE media_id=:mid AND tag_id=:tid AND NOT is_locked AND source='ai_wd'
                AND updated_at=CAST(:stamp AS timestamptz) AND is_suggestion<>:hide RETURNING updated_at""",
                hide=suppress,stamp=link["stamp"],mid=media_id,tid=link["tag"]).scalar()
            if stamp:
                link.update(stamp=stamp.isoformat(),hidden=suppress)
                affected.append(link["tag"])
                dirty=True
        if dirty:
            change(db,owner,facts={"own_tags":links})
    if affected:
        update_tag_counts(db,affected)
        advance(db)
