import random
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import desc,func
import time
from ..services import daily_load
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..database import get_db
from ..models import Media
from ..schemas import MediaResponse
from ..services.source_assertion_search_service import (
    apply_endpoint_equivalent_text_search,
    apply_source_layer_filters,
    has_source_layer_filters,
    resolve_source_filter_labels,
)
from ..services.source_concept_search_service import (
    resolve_source_concept_query_expansions,
)
from ..utils.cache import cache_response
from ..utils.media_helpers import VALID_CONTENT_CLASSES, apply_content_class_filter
from ..utils.search_parser import parse_search_query

router = APIRouter(prefix="/api/search", tags=["search"])


def _has_query_order(parsed: dict) -> bool:
    meta = parsed.get("meta") or {}
    return bool(meta.get("order") or meta.get("sort"))


def _is_default_gallery_sort(sort: Optional[str], order: Optional[str]) -> bool:
    return (sort in (None, "uploaded_at")) and (order in (None, "desc"))


def _should_apply_external_sort(request: Request, parsed: dict, sort: Optional[str], order: Optional[str]) -> bool:
    has_external_sort_param = "sort" in request.query_params or "order" in request.query_params
    if not has_external_sort_param:
        return False
    if _has_query_order(parsed) and _is_default_gallery_sort(sort, order):
        return False
    return True


def _apply_search_sort(query, sort: Optional[str], order: Optional[str]):
    query = query.order_by(None)
    sort_column = Media.uploaded_at
    if sort == "filename":
        sort_column = Media.filename
    elif sort == "file_size":
        sort_column = Media.file_size
    elif sort == "file_type":
        sort_column = Media.file_type

    if order == "asc":
        return query.order_by(sort_column.asc(), Media.id.asc())
    return query.order_by(sort_column.desc(), Media.id.desc())

@router.get("/")
@router.get("")
@cache_response(expire=3600, key_prefix="search")
async def search_media(
    request: Request,
    q: str = Query("", description="Search query"),
    rating: Optional[str] = None,
    content_class: Optional[str] = Query(None),
    source_assertion: Optional[List[str]] = Query(None),
    source_tag: Optional[List[str]] = Query(None),
    include_source_needs_review: bool = Query(False),
    sort: Optional[str] = None,
    order: Optional[str] = None,
    page: int = 1,
    limit: int = Query(None),
    db: Session = Depends(get_db)
):
    """Search media with tag-based and read-only source-layer filters."""
    started=time.monotonic()
    if limit is None:
        limit = settings.get_items_per_page()

    query = db.query(Media).options(selectinload(Media.tags))
    parsed = parse_search_query(q, db=db)
    source_concept_include_needs_review = True
    source_concept_expansions = resolve_source_concept_query_expansions(
        db,
        parsed,
        include_needs_review=source_concept_include_needs_review,
    )
    source_concept_review_hints = []
    
    if rating and rating != "explicit":
        rating_value = "safe" if rating == "safe" else "safe,questionable"
        
        if 'rating' not in parsed['meta']:
            parsed['meta']['rating'] = []
        parsed['meta']['rating'].append({'value': rating_value, 'negated': False})

    # Apply all criteria
    query = apply_endpoint_equivalent_text_search(
        query,
        parsed,
        db,
        include_source_needs_review=include_source_needs_review,
    )
    query = apply_source_layer_filters(
        query,
        source_assertions=source_assertion,
        source_tags=source_tag,
        include_needs_review=include_source_needs_review,
        db=db,
    )
    query = apply_content_class_filter(query, content_class)
    if _should_apply_external_sort(request, parsed, sort, order):
        query = _apply_search_sort(query, sort, order)

    # Pagination
    offset = (page - 1) * limit
    # The soft tag predicates are expensive. Evaluate them once for a normal
    # page, keeping the old path for meta sorts/grouping and out-of-range pages.
    if (q and not parsed.get("meta") and not source_assertion and not source_tag
            and limit>0 and db.get_bind().dialect.name=="postgresql"):
        page_rows = query.add_columns(func.count().over()).offset(offset).limit(limit).all()
        total = page_rows[0][1] if page_rows else query.order_by(None).count() if offset else 0
        media_list = [item[0] for item in page_rows]
    else:
        total = query.count()
        media_list = query.offset(offset).limit(limit).all()
    
    items = [MediaResponse.model_validate(m) for m in media_list]
    
    result = {
        "items": items,
        "total": total,
        "page": page,
        "pages": max(1, (total + limit - 1) // limit),
        "query": q,
        "source_layer": "unconfirmed_source_assertion",
        "source_assertion_filters": source_assertion or [],
        "source_tag_filters": source_tag or [],
        "source_concept_expansions": source_concept_expansions,
        "source_concept_review_hints": source_concept_review_hints,
    }
    if has_source_layer_filters(source_assertion, source_tag):
        result["source_filters"] = resolve_source_filter_labels(
            db,
            source_assertions=source_assertion,
            source_tags=source_tag,
            include_needs_review=include_source_needs_review,
        )
    if q:
        daily_load.sample(hash((q, rating,content_class,tuple(source_assertion or ()),tuple(source_tag or ()),
                                sort,order,page,limit)), time.monotonic()-started)
    return result

@router.get("/random")
async def get_random_media(
    q: str = Query("", description="Search query"),
    rating: Optional[str] = None,
    source_assertion: Optional[List[str]] = Query(None),
    source_tag: Optional[List[str]] = Query(None),
    include_source_needs_review: bool = Query(False),
    db: Session = Depends(get_db)
):
    """Get a random media ID matching the search criteria"""
    query = db.query(Media.id)
    parsed = parse_search_query(q, db=db)
    source_concept_include_needs_review = True
    
    if rating and rating != "explicit":
        rating_value = "safe" if rating == "safe" else "safe,questionable"
        
        if 'rating' not in parsed['meta']:
            parsed['meta']['rating'] = []
        parsed['meta']['rating'].append({'value': rating_value, 'negated': False})

    query = apply_endpoint_equivalent_text_search(
        query,
        parsed,
        db,
        include_source_needs_review=include_source_needs_review,
    )
    query = apply_source_layer_filters(
        query,
        source_assertions=source_assertion,
        source_tags=source_tag,
        include_needs_review=include_source_needs_review,
        db=db,
    )
    total = query.count()
    
    if total == 0:
        return {"id": None}
    
    offset = random.randint(0, total - 1)
    media_id = query.offset(offset).limit(1).scalar()
    
    return {"id": media_id}
