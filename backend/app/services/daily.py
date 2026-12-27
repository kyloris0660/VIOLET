"""Daily data plane. PostgreSQL only, with explicit installation and opt-in."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

from .pixiv_filename_prior_service import distinct_work_pages, parse_approved_fields

POLICY = "daily-v272.1"
TABLES = ("control", "item", "work", "term", "support", "expense")
# Distinct keys for long-lived writer ownership, short admissions and billing.
WRITER, ADMISSION, BILLING = 27242601, 27242602, 27242603


def now():
    return datetime.now(timezone.utc)


def pack(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def digest(value):
    return hashlib.sha256(pack(value).encode()).hexdigest()


def sql(db, query, **params):
    return db.execute(text(query), params)


def row(db, query, **params):
    return sql(db, query, **params).mappings().one_or_none()


def installed(db):
    if not hasattr(db, "get_bind") or db.get_bind().dialect.name != "postgresql":
        return False
    if "daily_schema" not in db.info:
        db.info["daily_schema"] = sql(db, "SELECT to_regclass('public.violet_daily_control') IS NOT NULL").scalar_one()
    return db.info["daily_schema"]


def advance(db):
    result = sql(db, "UPDATE blombooru_source_binding_cache_epoch SET revision=revision+1 WHERE id=1")
    if result.rowcount != 1:
        raise RuntimeError("source_epoch_missing")


def prior_for_version(name):
    """Ignore only the bridge's terminal hash fields, never arbitrary conflicting ids."""
    stem = re.sub(r"(?:_{2,}[wv]_[a-f0-9]{16})+$", "", Path(name).stem, flags=re.I)
    hints = parse_approved_fields((("filename", stem),))
    pairs = distinct_work_pages(hints)
    if not pairs:
        return "not_applicable", None, None, hints
    if len(pairs) != 1:
        return "conflict", None, None, hints
    work, page = pairs[0]
    strong = re.search(r"(?<![a-zA-Z0-9])([1-9][0-9]{6,11})[_-]p([0-9]{1,5})(?![a-zA-Z0-9])", stem, re.I)
    if not ((strong and (strong[1], int(strong[2])) == pairs[0]) or
            re.fullmatch(r"(?:pixiv[ _-]+)?[1-9][0-9]{6,12}", stem, re.I)):
        return "weak", None, None, hints
    return "pending", work, page, hints


# A candidate is addressable only by its exact internal version. All public
# search paths still require live. Failed candidates leave the old row live.
OWNED = "(live OR facts->>'publication'='pending')"


def current(db, version):
    return row(db, "SELECT * FROM violet_daily_item WHERE version=:v AND " + OWNED, v=version)


def admission(db):
    if db.get_bind().dialect.name == "postgresql":
        if not sql(db, "SELECT pg_try_advisory_xact_lock(:k)", k=ADMISSION).scalar_one():
            raise RuntimeError("sync_busy")


def change(db, version, *, stages=None, facts=None, **fields):
    valid = {"state", "reason", "attempts", "available", "media_id", "run_id", "content_hash",
             "source_item_id", "revision", "record_id", "work", "page", "batch", "live"}
    if set(fields) - valid:
        raise ValueError("invalid_progress_field")
    setters = [f"{k}=:{k}" for k in fields]
    for key, data in (("stages", stages), ("facts", facts)):
        if data:
            setters.append(f"{key}={key}||CAST(:{key} AS jsonb)")
            fields[key] = pack(data)
    setters.append("updated=clock_timestamp()")
    result = sql(db, "UPDATE violet_daily_item SET " + ",".join(setters) + " WHERE version=:v AND " + OWNED,
                 v=version, **fields)
    if result.rowcount != 1:
        raise RuntimeError("version_no_longer_current")


def app_origin():
    return os.getenv("VIOLET_DAILY_RUNTIME", "") == "managed-v275"
