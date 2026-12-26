import hashlib
import json
from functools import wraps
from typing import Callable, Optional

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import text

from ..redis_client import redis_cache
from ..utils.logger import logger

# Every response that reads the source projection shares its committed epoch.
SOURCE_PROJECTION_CACHE_PREFIXES = frozenset({
    'search', 'media_list', 'media_detail', 'danbooru', 'album_contents',
})

def cache_response(expire: int = 3600, key_prefix: str = "cache"):
    """
    FastAPI route decorator to cache JSON responses in Redis.
    """
    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            request: Optional[Request] = kwargs.get("request")
            if not request:
                for arg in args:
                    if isinstance(arg, Request):
                        request = arg
                        break
            
            if not request or not redis_cache._enabled:
                return await func(*args, **kwargs)
            
            # Generate cache key based on URL and query params
            url = str(request.url)
            if key_prefix in SOURCE_PROJECTION_CACHE_PREFIXES:
                db = kwargs.get('db')
                if db is None:
                    return await func(*args, **kwargs)
                # 同一事务维护的单行版本覆盖直接 SQL、跨进程和删除；不读取来源 payload。
                revision = db.execute(text('SELECT revision FROM blombooru_source_binding_cache_epoch WHERE id=1')).scalar_one()
                url += '|source_revision=' + str(revision)
            key = f"{key_prefix}:{hashlib.md5(url.encode()).hexdigest()}"
            
            cached_data = redis_cache.get(key)
            if cached_data:
                return cached_data
            
            result = await func(*args, **kwargs)
            
            # Store in cache
            try:
                serializable_result = jsonable_encoder(result)
                if isinstance(serializable_result, (dict, list)):
                    redis_cache.set(key, serializable_result, expire=expire)
            except Exception as e:
                logger.error(f"Error encoding result for cache: {e}")
                
            return result
        return wrapper
    return decorator

def invalidate_cache(*prefixes: str):
    """
    Invalidate all keys starting with the given prefixes.
    """
    c = redis_cache.client
    if not c:
        return
        
    try:
        all_keys = []
        for prefix in prefixes:
            for key in c.scan_iter(f"{prefix}:*", count=100):
                all_keys.append(key)
        
        if all_keys:
            c.delete(*all_keys)
            logger.debug(f"Invalidated {len(all_keys)} cache keys for prefixes: {prefixes}")
    except Exception as e:
        logger.error(f"Error invalidating cache: {e}")

def invalidate_media_cache():
    """Invalidate all media-related caches"""
    invalidate_cache("media_list", "media_detail", "search", "danbooru")

def invalidate_tag_cache():
    """Invalidate all tag-related caches"""
    invalidate_cache("tags", "tag_detail", "autocomplete", "danbooru", "media_list", "search")

def invalidate_source_concept_search_cache():
    """Invalidate search responses that depend on SourceConcept rows."""
    invalidate_cache(*sorted(SOURCE_PROJECTION_CACHE_PREFIXES))

def invalidate_source_metadata_search_cache():
    """Invalidate search responses that depend on committed source metadata."""
    invalidate_cache(*sorted(SOURCE_PROJECTION_CACHE_PREFIXES))


def invalidate_album_cache():
    """Invalidate all album-related caches"""
    invalidate_cache("album_list", "album_contents", "danbooru")

def invalidate_media_item_cache(media_id: int):
    """
    Invalidate cache for a specific media item.
    Also invalidates global lists since the item's properties or tags may have changed.
    """
    logger.debug(f"Invalidating media item cache (falling back to global invalidation) for ID {media_id}")
    invalidate_media_cache()
