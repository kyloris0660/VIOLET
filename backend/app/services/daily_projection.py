"""Publish only support owned by an exact daily source version.

Each support is one incidence of the version -> concept graph. Neighbours are
joined through a stable anchor at read time; cutting the last edge splits the
component immediately, without rewriting or taking ownership of its peers.
"""
from __future__ import annotations

import re
from collections import defaultdict

from sqlalchemy import text

from ..models import SourceMetadataRecord
from .daily import POLICY, advance, change, current, digest, installed, supplement_installed, now, pack, prior_for_version, row, sql
from . import pixiv_metadata_ingestion_service as pixiv
from .pixiv_metadata_ingestion_service import PixivMetadataState as Status
from .source_concept_resolver_service import parse_parenthetical
from .source_concept_search_service import _unsafe_text_reason
from .source_metadata_registry_service import canonical_source_key as key, normalize_source_text
from .tag_localization_policy import is_display_alias_manually_revoked, is_translation_effectively_accepted


def conflicts(db, media_id, work, page):
    if supplement_installed(db) and sql(db,"""SELECT 1 FROM violet_source_edge e
           JOIN blombooru_media m ON m.id=e.media_id AND m.hash=e.content_hash
           JOIN violet_daily_control c ON c.scope=e.scope AND c.id=1
           WHERE e.media_id=:mid AND e.work=:w AND (e.page=:p OR e.claim=:p)
           AND e.denied LIMIT 1""",mid=media_id,w=work,p=page).scalar():
        return True
    if pixiv._has_mismatched_pixiv_identity(db, media_id, work, page):
        return True
    for r in db.query(SourceMetadataRecord).filter_by(
            media_id=media_id, provider="pixiv", metadata_kind=pixiv.QUEUE_METADATA_KIND,
            status=Status.COMPLETE.value):
        if (r.source_work_id, r.source_page_index) != (work, page) and pixiv.is_trusted_complete_pixiv_metadata_record(r):
            return True
    return bool(sql(db, """SELECT 1 FROM violet_daily_item WHERE live AND media_id=:id
        AND work IS NOT NULL AND (work,page) IS DISTINCT FROM (:work,:page)
        AND stages->>'source' NOT IN ('conflict','page_mismatch','identity_mismatch') LIMIT 1""",
        id=media_id, work=work, page=page).scalar())


def register_source(db, item, media_id, *, new=False):
    """Called at Media flush, or for an alias of already committed content."""
    version = item["version"]
    state, work, page, hints = prior_for_version(item["relative_path"])
    owned = db.query(SourceMetadataRecord).filter_by(
        provider="pixiv", provider_record_key="daily:" + version).one_or_none()
    if owned is not None:
        if (owned.media_id, owned.source_work_id, owned.source_page_index) != (media_id, work, page):
            raise ValueError("daily_identity_changed")
        return owned
    status = {"pending": Status.PENDING, "weak": Status.CONFLICT,
              "conflict": Status.CONFLICT, "not_applicable": Status.NOT_APPLICABLE}[state]
    if work and conflicts(db, media_id, work, page):
        status = Status.CONFLICT
        state = "conflict"
    # Do not borrow a canonical record owned by an earlier version or reopen it.
    owned = SourceMetadataRecord(
        provider="pixiv", provider_record_key="daily:" + version,
        media_id=media_id, source_work_id=work, source_page_index=page,
        metadata_kind=pixiv.QUEUE_METADATA_KIND, data_type_label="local_runtime_source_prior",
        status=status.value, raw_metadata_json={
            "parser_version": pixiv.PARSER_VERSION, "pixiv_ingestion_state": status.value,
            "parser_evidence": [{"work_id": x.work_id, "page_index": x.page_index} for x in hints],
        }, provenance={"source": "daily_filename", "version": version, "policy": POLICY})
    db.add(owned)
    db.flush()
    change(db, version, record_id=owned.id, media_id=media_id, work=work, page=page,
           stages={"source": state}, facts={"created_media": new, "record_revision": int(owned.binding_revision)})
    return owned


def visible_sql():  # Original daily predicate, retained for independent accounting.
    return """
      FROM violet_daily_support s JOIN violet_daily_item i ON i.version=s.version
        AND i.live AND i.revision=s.revision AND i.media_id=s.media_id
        AND i.stages->>'source' NOT IN ('conflict','private','remote_unavailable','identity_mismatch','page_mismatch')
      JOIN blombooru_source_metadata_records r ON r.id=i.record_id AND r.media_id=s.media_id
        AND r.provider='pixiv' AND r.status='metadata_complete'
        AND r.source_work_id=i.work AND r.source_page_index=i.page
        AND r.binding_revision=(i.facts->>'record_revision')::int
        AND r.provider_record_key='daily:'||i.version
      JOIN violet_daily_work w ON w.provider='pixiv' AND w.work=i.work
        AND w.state='ready' AND (w.revision=i.facts->>'work_revision'
          OR jsonb_exists(coalesce(w.audit->'serving'->(i.page::text),'[]'::jsonb),i.facts->>'work_revision'))
        AND jsonb_exists(w.metadata,i.page::text)
    """


EXTRA = """
      FROM violet_source_support s JOIN violet_source_edge i ON i.version=s.version
        AND i.revision=s.revision AND i.media_id=s.media_id AND NOT i.denied
        AND i.state IN ('ready','rebuild','terms_retry')
      JOIN violet_daily_control a ON a.id=1 AND a.scope=i.scope
      JOIN blombooru_media m ON m.id=i.media_id AND m.hash=i.content_hash
      JOIN violet_daily_work w ON w.provider=i.provider AND w.work=i.work
        AND w.state='ready' AND (w.revision=i.facts->>'work_revision'
          OR jsonb_exists(coalesce(w.audit->'serving'->(i.page::text),'[]'::jsonb),i.facts->>'work_revision'))
        AND jsonb_exists(w.metadata,i.page::text)
"""


def incidence(db, select, where):
    tables = [visible_sql()]
    if supplement_installed(db):
        tables.append(EXTRA)
    return " UNION ALL ".join(select + source + where for source in tables)


# Existing active author supports can join new names only through the provider's
# stable id, never a common display name. No changes to the historical run.
OLD = """
 FROM blombooru_source_metadata_records r
 JOIN blombooru_source_concept_product_media_bindings b
   ON b.source_metadata_record_id=r.id AND b.media_id=r.media_id AND b.source_revision=r.binding_revision
 JOIN blombooru_source_concept_product_runs p ON p.id=b.product_run_id AND p.status='active'
 JOIN blombooru_source_concept_evidence e ON e.id=b.evidence_id AND e.status='active'
 JOIN blombooru_source_concepts c ON c.id=e.concept_id AND c.status='active'
 JOIN blombooru_source_concept_signals g ON g.id=e.signal_id AND g.status IN ('active','needs_review')
   AND r.status IN ('observed','active','accepted','metadata_complete') AND c.superseded_by_concept_id IS NULL
   AND NOT EXISTS(SELECT 1 FROM blombooru_source_concept_signal_links l
     WHERE l.signal_id=g.id AND l.concept_id=c.id AND l.link_status<>'superseded' AND l.negative_reason_code IS NOT NULL OFFSET 0)
"""


# Read-through for previously bound pages. This path never adopts or rewrites
# their supports. The page and stable creator must agree with the live evidence.
OLD_PAGE = """
    r.provider='pixiv' AND g.provider='pixiv' AND g.status='active'
    AND c.concept_type_hint='artist' AND g.role_hint='artist'
    AND g.source_kind='pixiv_stable_creator_identity'
    AND g.canonical_key='pixiv_creator_'||r.artist_id
    AND g.evidence_payload->>'work_id'=r.source_work_id
    AND g.evidence_payload->>'page_index'=r.source_page_index::text
    AND r.source_page_index>=0 AND r.source_work_id ~ '^[1-9][0-9]{0,17}$'
    AND r.artist_id ~ '^[1-9][0-9]{0,17}$'
    AND NOT EXISTS(SELECT 1 FROM blombooru_source_metadata_records v WHERE v.media_id=r.media_id
        AND v.provider='pixiv' AND v.status=ANY(:veto)
        AND (v.source_work_id IS NULL OR v.source_work_id=r.source_work_id)
        AND (v.source_page_index IS NULL OR v.source_page_index=r.source_page_index))
    AND NOT EXISTS(SELECT 1 FROM violet_source_edge i WHERE i.media_id=r.media_id AND i.provider='pixiv'
        AND i.work=r.source_work_id AND (i.claim=-1 OR coalesce(i.page,i.claim)=r.source_page_index)
        AND (i.denied OR i.revision IS NOT NULL))
    AND NOT EXISTS(SELECT 1 FROM violet_daily_item i WHERE i.live AND i.media_id=r.media_id
        AND i.work=r.source_work_id AND i.page=r.source_page_index AND i.stages->>'source'='ready')
"""


def _bound_lookup(db, *, media=None, predicate="", **params):
    from ..config import settings
    from .daily_library import VETO
    # Even explicit lookups require the same product and R17 schema gates.
    if not settings.SCV2_PX3_PRODUCT_INTEGRATION_ENABLED or not supplement_installed(db):
        return []
    if media is not None:
        predicate = " AND b.media_id=:mid"
        params = {"mid":media}
    if not predicate:
        return []
    return sql(db,"SELECT DISTINCT r.id,r.media_id,r.source_work_id,r.source_page_index,r.artist_id "
               + OLD + " WHERE " + OLD_PAGE + predicate, veto=list(VETO), **params).all()


def _bound_readings(db, *, raw=None, values=None):
    """Closed spellings only. Do not infer names, aliases or relationships."""
    from .daily_lexicon import WORDS, TITLES
    from .daily_local import canonical, dictionary
    pairs = {k:v for k,v in (WORDS | TITLES).items()
             if k != v and not is_display_alias_manually_revoked(k) and (raw is None or k in raw) and (values is None or key(v) in values)
             and not is_display_alias_manually_revoked(v) and is_translation_effectively_accepted(k)}
    if not pairs:
        return {}
    known, blocked = dictionary(db, pairs)
    ambiguous = set(sql(db, """SELECT DISTINCT canonical_key FROM blombooru_source_concept_signals
        WHERE canonical_key=ANY(:keys) AND role_hint IN ('person','character')
          AND status IN ('active','needs_review')""", keys=list(map(key,pairs))).scalars())
    result = {}
    for k, v in pairs.items():
        name = canonical(k)
        prior = known.get(name)
        if key(k) in ambiguous or name in blocked:
            continue
        if prior and prior[1] in ("manual","reviewed","owner") and prior[0]!=v:
            continue
        result[k] = v
    return result


def _bound_ids(db, values, *, tags=False):
    from ..config import settings
    if not values or not settings.SCV2_PX3_PRODUCT_INTEGRATION_ENABLED or not supplement_installed(db):
        return set()
    result = set()
    if not tags:
        for value in values:
            page = re.fullmatch(r"([1-9][0-9]{0,17})(?:_p(0|[1-9][0-9]{0,8}))?", value)
            uid = re.fullmatch(r"uid_([1-9][0-9]{0,17})", value)
            if page:
                clause = " AND r.source_work_id=:work"
                args = {"work":page[1]}
                if page[2] is not None:
                    clause += " AND r.source_page_index=:pg"
                    args["pg"] = int(page[2])
            elif uid:
                clause = " AND g.canonical_key=:uid"
                args = {"uid":"pixiv_creator_"+uid[1]}
            else:
                continue
            result.update(x[1] for x in _bound_lookup(db,predicate=clause,**args))
    readings = _bound_readings(db,values=values)
    if readings:
        result.update(x[1] for x in _bound_lookup(db,predicate="""
          AND r.id IN (SELECT o.source_metadata_record_id FROM blombooru_source_tag_observations o
           WHERE o.provider='pixiv' AND o.status='observed' AND o.canonical_tag_key=ANY(:keys)
            AND o.raw_tag=ANY(:raw))""",keys=list(map(key,readings)),raw=list(readings)))
    return result


def _bound_details(db, mid):
    pages = _bound_lookup(db, media=mid)
    if not pages:
        return []
    tags = defaultdict(list)
    for rid, label in sql(db,"""SELECT source_metadata_record_id,raw_tag FROM blombooru_source_tag_observations
       WHERE source_metadata_record_id=ANY(:ids) AND provider='pixiv' AND status='observed'
       ORDER BY order_index,id""",ids=[r[0] for r in pages]):
        if not _unsafe_text_reason(label) and not is_display_alias_manually_revoked(label) and key(label):
            tags[rid].append(label)
    values = _bound_readings(db,raw={t for group in tags.values() for t in group})
    result = []
    for rid, _, work, page, uid in pages:
        terms = [dict(kind=k,label=v) for k,v in (
            ("work_id",work),("page",f"{work}_p{page}"),("artist","uid_"+uid))]
        terms.extend(dict(kind="source_tag",label=t) for t in tags[rid])
        terms.extend(dict(kind="translation",label=values[t],original=t) for t in tags[rid] if t in values)
        result.append(dict(provider="Pixiv",work=work,page=page,legacy=True,terms=terms,readings={}))
    return result


def prior_nodes(db, value):
    # Only a current historical alias with live approved support may
    # retrieve a daily peer. Do not copy it into a new revision.
    nodes = set()
    if not supplement_installed(db) and not sql(db, "SELECT 1 FROM violet_daily_support LIMIT 1").scalar():
        return nodes
    for cid, role, uid in sql(db, """SELECT DISTINCT c.id, c.concept_type_hint, r.artist_id """ + OLD + """
      JOIN blombooru_source_concept_aliases a ON a.concept_id=c.id AND a.status='active'
      WHERE a.alias_key=:k AND r.provider='pixiv' AND g.status='active' AND (
          (c.concept_type_hint='artist' AND g.source_kind='pixiv_stable_creator_identity'
             AND a.alias_role IN ('pixiv_creator_identity_anchor','pixiv_creator_observation'))
          OR (c.concept_type_hint IN ('character','work') AND g.role_hint=c.concept_type_hint
             AND g.source_kind IN ('pixiv_tag','provider_tag') AND a.alias_role='pixiv_tag_observation'))
        AND EXISTS (SELECT 1 FROM """ + ("(SELECT node FROM violet_daily_support UNION ALL SELECT node FROM violet_source_support)"
            if supplement_installed(db) else "violet_daily_support") + """ ns WHERE ns.node=CASE
            WHEN c.concept_type_hint='artist' THEN 'artist:'||r.artist_id ELSE 'established:'||c.id::text END)
        """, k=value):
        if role == "artist" and uid:
            nodes.add("artist:" + uid)
        elif role in ("work","character"):
            nodes.add("established:" + str(cid))
    return nodes


def search_ids(db, term):
    if not installed(db) or not term or is_display_alias_manually_revoked(term):
        return set()
    value = key(term)
    if not value:
        return set()
    result = _bound_ids(db, {value})
    backward = prior_nodes(db, value)
    nodes = set()
    # Narrow the relation first. A common name may select several separate
    # nodes. Expanding an alias of one never crosses into the other.
    for mid, node, kind in sql(db, incidence(db, "SELECT DISTINCT s.media_id,s.node,s.kind ",
                              " WHERE s.term=:k"), k=value):
        result.add(mid)
        if kind in ("artist", "artist_alias", "character", "work", "approved_alias"):
            nodes.add(node)
    if nodes or backward:
        result.update(sql(db, incidence(db,"SELECT DISTINCT s.media_id ",
                          " WHERE s.node=ANY(:nodes)"), nodes=list(nodes | backward)).scalars())
    prior = [int(n[12:]) for n in nodes if n.startswith("established:")]
    if prior:
        result.update(sql(db,"SELECT DISTINCT b.media_id " + OLD + """
            WHERE r.provider='pixiv' AND c.id=ANY(:ids) AND g.status='active'
            AND g.role_hint=c.concept_type_hint AND c.concept_type_hint IN ('character','work')
            AND g.source_kind IN ('pixiv_tag','provider_tag')""", ids=prior).scalars())
    artists = [n[7:] for n in nodes if n.startswith("artist:")]
    if artists:
        result.update(sql(db, "SELECT DISTINCT b.media_id " + OLD + """
          WHERE r.provider='pixiv' AND r.artist_id=ANY(:artists) AND c.concept_type_hint='artist'
          AND g.source_kind='pixiv_stable_creator_identity'""", artists=artists).scalars())
    return result


def filtered_ids(db, terms, provider, role=None, *, tags=False):
    """Exact daily incidences, constrained by the same role as the requested chip."""
    if provider not in (None,"","pixiv") or not installed(db):
        return set()
    values = {key(x) for x in terms if x and key(x) and not is_display_alias_manually_revoked(x)}
    if not values:
        return set()
    names = {"artist":["artist","artist_alias","artist_name"], "creator":["artist","artist_alias"],
             "author":["artist","artist_alias"], "character":["character"],"work":["work","title"],
             "source_title":["title"]}
    kinds = (["source_tag","translation","character","work","approved_alias","surface","context"]
             if tags else names.get(role,[]) if role else [x for xs in names.values() for x in xs])
    if not kinds:
        return set()
    old = _bound_ids(db,values,tags=True) if tags else set()
    return old | set(sql(db,incidence(db,"SELECT DISTINCT s.media_id ",
        " WHERE s.term=ANY(:keys) AND s.kind=ANY(:kinds)"),keys=list(values),kinds=kinds).scalars())


def _current_readings(readings, linked):
    # A rejected or uncertain response does not republish the source page.
    # Overlay its status only for this page's own references. Never change a label.
    from .daily_local import canonical
    review = {(kind, raw) for kind, raw, status in linked if status == "needs_review"}
    return {raw: (dict(info, status="needs_review")
                  if info.get("status") == "awaiting_budget" and
                  (("name", raw) in review or ("word", canonical(raw)) in review) else info)
            for raw, info in readings.items()}


def details(db, media_id):
    if not installed(db):
        return []
    result = {}
    pending = {}
    for rec in sql(db, incidence(db, """SELECT i.version,i.work,i.page,s.kind,s.label,s.node,s.evidence,
                         i.facts->'source_terms_pending' pending,
                         i.facts->'readings' readings,i.revision,i.updated,s.term """ ,
                   " WHERE s.media_id=:m") + " ORDER BY work,page,kind,term", m=media_id).mappings():
        pending[rec["version"]] = rec["pending"] or []
        x = result.setdefault(rec["version"], {"work": rec["work"], "page": rec["page"],
                                                "provider": "Pixiv", "terms": [], "readings":rec["readings"] or {},
                                                "supplement":rec["version"].startswith("library:"),
                                                "edit":digest([rec["version"],rec["revision"],rec["updated"]])})
        if not _unsafe_text_reason(rec["label"]):
            x["terms"].append({"kind": rec["kind"], "label": rec["label"],
                               "origin": rec["evidence"]["origin"],
                               "original": rec["evidence"].get("original")})
    keys = {k for refs in pending.values() for k in refs}
    if keys:
        linked = {k: (kind, raw, status) for k, kind, raw, status in sql(db, """
            SELECT cache_key,kind,original,status FROM violet_daily_term
            WHERE cache_key=ANY(:keys) AND kind IN ('word','name') AND status='needs_review'""", keys=list(keys))}
        for version, page in result.items():
            page["readings"] = _current_readings(page["readings"], [linked[k] for k in pending[version] if k in linked])
    return list(result.values()) + _bound_details(db, media_id)


def clean_page(page):
    """Keep only normalized public metadata, never provider account/session payloads."""
    fields = {k: page.get(k) for k in ("work_id", "page_index", "page_count", "title",
                                      "creator_id", "creator_name", "creator_account", "tags", "normalizer_version")}
    fields["tags"] = list(fields.get("tags") or [])
    # Only retain a provider translation paired with its normalized original.
    # Absence and present-but-empty are distinct observations.
    raw_page = page.get("raw") or {}
    if all(type(raw_page.get(k)) is int and raw_page[k] > 0 for k in ("width","height")):
        fields["dimensions"] = [raw_page["width"], raw_page["height"]]
    hints = {}
    present = empty = 0
    for pair in (page.get("raw") or {}).get("tags") or ():
        if not isinstance(pair, dict) or "translated_name" not in pair:
            continue
        raw = normalize_source_text(pair.get("name"))
        if raw not in fields["tags"]:
            continue
        present += 1
        label = normalize_source_text(pair.get("translated_name"))
        if not label:
            empty += 1
        elif len(label) <= 128 and not _unsafe_text_reason(label):
            hints.setdefault(raw,set()).add(label)
    fields["translated"] = {k:next(iter(v)) for k,v in hints.items() if len(v)==1}
    fields["translation_fields"] = {"names":len(fields["tags"]),"present":present,"empty":empty}
    return fields


def record_from_page(record, page, version):
    if record.provider_record_key != "daily:" + version or (
        record.source_work_id, record.source_page_index
    ) != (page["work_id"], page["page_index"]):
        raise ValueError("wrong_work_page")
    record.title = page.get("title")
    record.artist_id = page.get("creator_id")
    record.artist_name = page.get("creator_name")
    record.data_type_label = "authenticated_provider_metadata"
    record.status = Status.COMPLETE.value
    record.retrieved_at = now()
    record.raw_metadata_json = {"id": page["work_id"], "num": page["page_index"],
        "tags": page["tags"], "title": page.get("title"), "user_id": page.get("creator_id"),
        "user_name": page.get("creator_name"), "user_account": page.get("creator_account"),
        "category": "pixiv", **({"page_count": page["page_count"]} if page.get("page_count") else {})}
    record.provenance = {"source": "gallery_dl_authenticated_metadata", "version": version,
        "parser_version": pixiv.PARSER_VERSION, "metadata_normalizer_version": page["normalizer_version"],
        "stable_identity_key": {"provider": "pixiv", "work_id": page["work_id"], "page_index": page["page_index"]}}
    if not pixiv.is_trusted_complete_pixiv_metadata_record(record):
        raise ValueError("incomplete_provider_evidence")


def existing_neighbours(db, page):
    """Lookup scoped old candidates by indexed signal key. Never scan old candidate pairs."""
    raw = {key(t) for t in page["tags"] if key(t)}
    candidates = defaultdict(set)
    if raw:
        # Anchor on the indexed signal keys. Keep the evidence and exclusion
        # lookups correlated, including when the restored DB has cold statistics.
        for k, cid, role, context in sql(db, """
          SELECT DISTINCT g.canonical_key,c.id,c.concept_type_hint,g.work_context_key
          FROM blombooru_source_concept_signals g
          JOIN LATERAL (SELECT id,concept_id,signal_id FROM blombooru_source_concept_evidence
            WHERE signal_id=g.id AND status='active' OFFSET 0) e ON true
          JOIN blombooru_source_concepts c ON c.id=e.concept_id AND c.status='active'
          WHERE g.canonical_key=ANY(:keys) AND g.status='active'
            AND g.source_kind IN ('pixiv_tag','provider_tag') AND g.role_hint=c.concept_type_hint
            AND c.concept_type_hint IN ('character','work') AND c.superseded_by_concept_id IS NULL
            AND NOT EXISTS(SELECT 1 FROM blombooru_source_concept_signal_links l
                 WHERE l.signal_id=g.id AND l.concept_id=c.id AND l.link_status<>'superseded'
                 AND l.negative_reason_code IS NOT NULL OFFSET 0)
            AND EXISTS(SELECT 1 FROM blombooru_source_concept_product_media_bindings b
                 JOIN blombooru_source_concept_product_runs p ON p.id=b.product_run_id AND p.status='active'
                 JOIN blombooru_source_metadata_records r ON r.id=b.source_metadata_record_id
                 AND r.media_id=b.media_id AND r.binding_revision=b.source_revision
                 WHERE b.evidence_id=e.id AND r.provider='pixiv'
                 AND r.status IN ('observed','active','accepted','metadata_complete') OFFSET 0)""", keys=sorted(raw)):
            candidates[k].add((cid, role, context))
    return candidates


def resolution(candidates, context, words):
    """The same unambiguous match drives planning and publication."""
    keys = {key(x) for x in words}
    if context:
        keys.add(key(context))
    if len(candidates) != 1:
        return None
    cid, role, wc = next(iter(candidates))
    if context and wc and key(context)!=key(wc):
        return None
    if (role == "work" and not wc and not context) or (wc and key(wc) in keys):
        return cid,role
    return None


def projection(db, page, revision, translations=None, decisions=None):
    """Plan in a read transaction. Lexical observations alone are not identity edges."""
    terms = {}
    old = existing_neighbours(db, page)
    decisions = decisions or {}
    translations = translations or {}
    work = page["work_id"]
    creator = page.get("creator_id")
    context = {key(t) for t in page["tags"]}
    counts = dict(candidates=sum(map(len, old.values())), reused=0, pending=0, cannot_link=0)

    def put(node, kind, value, origin="pixiv", original=None):
        label = normalize_source_text(value)
        if not label or len(label) > 256 or _unsafe_text_reason(label):
            return
        k = key(label)
        if k:
            terms[node, kind, k] = (label, {"origin": origin, "policy": POLICY, "work": work,
                "page": page["page_index"], "original": original, "revision": revision})

    put("work:" + work, "work_id", work)
    put("work:" + work, "title", page.get("title"))
    put("page:" + work + ":" + str(page["page_index"]), "page", f"{work}_p{page['page_index']}")
    node = "artist:" + creator if creator else "unverified:" + revision
    put(node, "artist" if creator else "artist_name", page.get("creator_name"))
    put(node, "artist_alias" if creator else "artist_name", page.get("creator_account"))
    if creator:
        put(node, "artist", "uid_" + creator)
        # Historical aliases are joined on demand.
    for raw in page["tags"]:
        k = key(raw)
        if not k or _unsafe_text_reason(raw):
            continue
        base, ctx = parse_parenthetical(raw)
        if ctx:
            put("context:" + digest((work, ctx)), "context", ctx)
            put("surface:" + digest((work, k)), "surface", base)
        role = "source_tag"
        anchor = "observation:" + digest((revision, k))
        candidates = old.get(k, set())
        # A prior approval must match the role AND work context. Competing
        # concept ids remain candidates, even if their visible labels match.
        matching = resolution(candidates,ctx,page["tags"])
        decision = decisions.get(k, {})
        if decision.get("disposition") == "cannot_link" or decision.get("manual_negative"):
            counts["cannot_link"] += 1
        elif matching:
            cid,role = matching
            anchor = "established:" + str(cid)
            counts["reused"] += 1
        elif (decision.get("disposition") == "must_link" and decision.get("revision") == revision
              and decision.get("policy") == POLICY and decision.get("role") in ("character", "work")
              and key(decision.get("context")) in context and decision.get("accepted") is True):
            role = decision["role"]
            anchor = "approved:" + digest((role, key(decision["context"]), decision["identity"]))
            counts["reused"] += 1
            for alias in decision.get("aliases", ()):
                put(anchor, "approved_alias", alias, "approved_context", raw)
        elif candidates or ctx:
            counts["pending"] += 1
        put(anchor, role, raw)
        translation = translations.get(raw)
        if (translation and translation != raw and is_translation_effectively_accepted(raw)
                and not decision.get("manual_negative") and not is_display_alias_manually_revoked(translation)):
            put(anchor, "translation", translation, decision.get("translation_origin","zh-CN"), raw)
    return terms, counts


def publish(db, version, *, translations=None, decisions=None):
    item = current(db, version)
    if not item or not item["media_id"] or not item["work"]:
        raise ValueError("unbound_daily_source")
    if translations is None or decisions is None:
        raise ValueError("missing_source_decision")
    work = row(db, "SELECT * FROM violet_daily_work WHERE provider='pixiv' AND work=:work", work=item["work"])
    if not work or work["state"] != "ready":
        raise ValueError("stale_provider_revision")
    page = work["metadata"].get(str(item["page"]))
    if not page:
        raise ValueError("page_mismatch")
    revision = digest((POLICY, work["revision"], item["page"], version))
    terms, counts = projection(db, page, revision, translations, decisions)
    if not terms:
        raise ValueError("empty_source_support")
    # Commit readings and support together in apply_owned, including idempotent replays.
    from .pixiv_product_integration_service import apply_incremental_pixiv_support
    return apply_incremental_pixiv_support(db, item, page, work["revision"], revision, terms, counts)


def apply_owned(db, item, page, work_revision, revision, terms, counts):
    """Only the incoming version's support is mutable; no global active-key replacement."""
    sql(db, "SET LOCAL lock_timeout='1200ms'")
    sql(db, "SET LOCAL statement_timeout='5s'")
    v = item["version"]
    live = row(db, """SELECT i.* FROM violet_daily_item i JOIN violet_daily_work w ON w.work=i.work
        AND w.provider='pixiv' AND w.state='ready' AND w.revision=:wr
        WHERE i.version=:v AND i.live FOR UPDATE OF i,w""", v=v, wr=work_revision)
    if not live or any(live[k] != item[k] for k in ("record_id", "media_id", "revision", "updated")):
        raise ValueError("stale_daily_plan")
    record = db.query(SourceMetadataRecord).filter_by(id=item["record_id"]).populate_existing().with_for_update().one()
    if (record.media_id != item["media_id"] or record.binding_revision != item["facts"]["record_revision"]
            or record.status not in pixiv.OPEN_ACQUISITION_STATES | {Status.COMPLETE.value}):
        raise ValueError("source_revision_conflict")
    before = {(r.node, r.kind, r.term): (r.label, r.evidence) for r in sql(db,
              "SELECT * FROM violet_daily_support WHERE version=:v", v=v)}
    dropped = set(before) - set(terms)
    added = set(terms) - set(before)
    diff = dict(added=len(added), removed=len(dropped), kept=len(before) - len(dropped))
    if live["revision"] == revision and before == terms:
        if live["stages"]["source"] != "ready" or live["facts"].get("republish"):
            change(db, v, stages={"source":"ready"},facts={"republish":False})
        db.commit()
        return diff
    if live["revision"] != revision:
        record_from_page(record, page, v)
        db.flush()
        db.refresh(record)
    for node, kind, term in dropped:
        sql(db, """DELETE FROM violet_daily_support WHERE version=:v AND revision=:rev
            AND node=:node AND kind=:kind AND term=:term""", v=v, rev=live["revision"], node=node, kind=kind, term=term)
    db.execute(text("""INSERT INTO violet_daily_support(version,revision,media_id,node,kind,term,label,evidence)
        VALUES(:v,:rev,:mid,:node,:kind,:term,:label,CAST(:ev AS jsonb))
        ON CONFLICT(version,revision,node,kind,term) DO UPDATE SET label=excluded.label,evidence=excluded.evidence"""),
        [{"v": v, "rev": revision, "mid": live["media_id"], "node": node, "kind": kind, "term": term,
          "label": label, "ev": pack(ev)} for (node, kind, term), (label, ev) in terms.items()])
    if live["revision"] and live["revision"] != revision:
        sql(db, "DELETE FROM violet_daily_support WHERE version=:v AND revision=:r", v=v, r=live["revision"])
    counts.update(diff, nodes=len({n for n, _, _ in terms}),
                  affected_nodes=len({n for n, _, _ in set(terms) | set(before)}))
    change(db, v, revision=revision, stages={"source": "ready"}, facts={
        "work_revision": work_revision, "record_revision": record.binding_revision, "republish":False,
        "source_at": now().isoformat(), "graph": counts})
    advance(db)
    db.commit()
    return diff


def withdraw(db, version, reason="superseded"):
    """A missing root never calls this. Withdraw only positively superseded/rolled back versions."""
    item = row(db, "SELECT * FROM violet_daily_item WHERE version=:v AND live FOR UPDATE", v=version)
    if item:
        # Transfer the precise ownership proof while the original row is still visible.
        # A later classification change on another live origin must see the stamps.
        if item["media_id"] and item["facts"].get("own_tags"):
            heir = row(db,"""SELECT * FROM violet_daily_item WHERE media_id=:mid AND scope=:s
                      AND content_hash=:h AND version<>:v AND live ORDER BY updated DESC LIMIT 1 FOR UPDATE""",
                      mid=item["media_id"],s=item["scope"],h=item["content_hash"],v=version)
            if heir:
                from .daily_local import transfer_links
                transfer_links(db,heir,item["facts"])
        change(db, version, live=False, state=reason, reason=reason)
        sql(db, """UPDATE blombooru_source_metadata_records SET status='superseded'
               WHERE id=:rid AND provider_record_key=:key AND binding_revision=:rev
               AND status NOT IN ('invalid','rejected','superseded')""",
            rid=item["record_id"], key="daily:" + version, rev=item["facts"].get("record_revision"))
        advance(db)
