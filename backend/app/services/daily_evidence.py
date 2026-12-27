"""An explicit work marker is evidence. A number by itself is never a dispatch."""
from datetime import datetime
from pathlib import Path
import re

from .pixiv_filename_prior_service import PixivFilenamePrior, parse_approved_fields, distinct_work_pages

ID = r"([1-9][0-9]{5,11})"
MARK = re.compile(r"(?<![a-zA-Z0-9])" + ID + r"[_-]p([0-9]{1,5})(?![a-zA-Z0-9])", re.I)
PREFIX = re.compile(r"(?:pixiv|illust(?:ration)?)[ _-]?" + ID, re.I)
URL = re.compile(r"https://(?:www\.)?pixiv\.net/(?:[a-z]{2}/)?artworks/" + ID + r"/?", re.I)
BRIDGE = re.compile(r"(?:__w_[a-f0-9]{16})?(?:__v_[a-f0-9]{16})$|__w_[a-f0-9]{16}$", re.I)
STAMP = re.compile(r"(?:-(20[0-9]{6})-([0-9]{6})-[a-f0-9]{12}|-(20[0-9]{12}))$", re.I)
DOWNLOAD = re.compile(r"((?:pixiv|illust(?:ration)?)[ _-]?[1-9][0-9]{5,11})[_-](20[0-9]{6})[_-]([0-9]{6})$", re.I)
SECONDS = re.compile(r"(?<=\d)_(1[0-9]{9})\.[0-9]{4,9}(?:_[0-9]{1,3})?$")
COPY = re.compile(r" ?\([0-9]{1,4}\)$")
NUMBER = re.compile(r"(?<![0-9])[0-9]{6,12}(?![0-9])")
ATTACHED = re.compile(r"(?:pixiv|illust(?:ration)?)([1-9][0-9]{5,11})[_-]p([0-9]{1,5})", re.I)


def calendar(value):
    try:
        return len(value) == 14 and datetime.strptime(value, "%Y%m%d%H%M%S").year >= 2000
    except ValueError:
        return False


EXPORT = re.compile(
    r"(?:(?P<name>[^\W\d_][^\W\d_]{0,63})_)?(?P<uid>[1-9][0-9]{5,11})_"
    r"(?:(?P<date>20[0-9]{2}_[0-9]{2}_[0-9]{2})_)?"
    r"(?P<work>[1-9][0-9]{5,11})_p(?P<page>[0-9]{1,5})(?:_1[0-9]{9}\.[0-9]{4,9})?", re.I)


def creator_page(name, archive):
    """Disambiguate an explicit work_page only with independent identity evidence."""
    m = EXPORT.fullmatch(Path(name).stem)
    if not m or bool(m["name"]) != bool(m["date"]):
        return None
    uid, work, page = m["uid"], m["work"], int(m["page"])
    if uid == work:
        return None
    cached = archive.get("cache", {}).get(work, {})
    entry = cached.get(str(page))
    if any(x.get("creator_id") != uid for x in cached.values()):
        return None
    if m["date"]:
        if not calendar(m["date"].replace("_", "") + "000000"):
            return None
        if not entry or m["name"].casefold() != (entry.get("creator_name") or "").casefold():
            return None
    if not entry and uid not in archive.get("verified_creators", {}):
        return None
    return uid, work, page


def filename(name):
    """Return proof type, work, explicit page (-1 if metadata must prove single page), hints."""
    raw = Path(str(name or "")).stem
    stem = COPY.sub("", BRIDGE.sub("", COPY.sub("", raw)))
    tail = STAMP.search(stem)
    if tail and calendar(tail[3] or tail[1] + tail[2]):
        stem = COPY.sub("", stem[:tail.start()])
    # A fractional Unix export time is a suffix only in a page-marked name.
    seconds = SECONDS.search(stem)
    if seconds and MARK.search(stem[:seconds.start()]) and 1_000_000_000 <= int(seconds[1]) < 2_000_000_000:
        stem = stem[:seconds.start()]
    prefix = DOWNLOAD.fullmatch(stem)
    if prefix and calendar(prefix[2] + prefix[3]):
        stem = prefix[1]
    hints = parse_approved_fields((("filename", stem),))
    attached = ATTACHED.fullmatch(stem)
    marks = [attached] if attached else list(MARK.finditer(stem))
    if marks:
        exact = {(m[1], int(m[2])) for m in marks}
        other = NUMBER.findall("" if attached else MARK.sub(" ", stem))
        if len(exact) != 1 or other:
            return "conflict", None, None, hints
        w, p = next(iter(exact))
        if (w,p) not in distinct_work_pages(hints):
            hints = (*hints, PixivFilenamePrior(w,p,"filename",marks[0][0]))
        return "page_marker", w, p, hints
    if prefix := PREFIX.fullmatch(stem):
        return "provider_marker", prefix[1], -1, hints
    n = len(distinct_work_pages(hints))
    return ("conflict" if n > 1 else "weak" if n else "not_applicable"), None, None, hints


def prior_for_version(name):
    kind, work, page, hints = filename(name)
    if kind == "page_marker":
        return "pending", work, page, hints
    # Page-less prefixes use the independent edition-aware consumer. A daily
    # record may not default a missing page to zero, even for a single work.
    return ("weak" if work else kind), None, None, hints
