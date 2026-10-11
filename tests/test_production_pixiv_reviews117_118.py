"""Bounded album epoch/API and real two-connection projection mutex regressions."""
import asyncio
import copy
import json
import os
import threading
import time
from pathlib import Path

import pytest
from fastapi import Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Album, Media, SourceConceptProductRun, SourceMetadataRecord
from app.services import pixiv_product_integration_service as product
from app.utils import cache
from test_production_pixiv_a1 import real_api, ids


@pytest.fixture
def album_api(real_api, monkeypatch):
    from app.routes import albums, search
    client, factory, run, engine = real_api
    client.app.include_router(albums.router)
    client.app.dependency_overrides[albums.get_db] = client.app.dependency_overrides[search.get_db]
    with factory() as db:
        product.rollback_pixiv_product_run(db, run['run_key'])
        source_run = product.build_clustering_from_source_metadata_session(db)
        plan = product.apply_pixiv_product_plan(
            db, source_run, scope_key='album_epoch_regression',
            source_mode='existing_source_metadata', apply=False,
        )
        run = product.apply_pixiv_product_plan(
            db, source_run, scope_key='album_epoch_regression',
            source_mode='existing_source_metadata', apply=True,
            accepted_selection_fingerprint=plan['selection_fingerprint'],
            accepted_product_fingerprint=plan['product_result_fingerprint'],
            accepted_binding_fingerprint=plan['media_binding']['local_binding_fingerprint'],
        )
        album = Album(name='isolated A2 cache fixture')
        album.media = db.query(Media).all()
        db.add(album)
        db.commit()
        album_id = album.id
    return client, factory, run, engine, album_id


@pytest.fixture
def actual_redis(monkeypatch):
    url = os.environ.get('VIOLET_A2_TEST_REDIS_URL')
    if not url:
        pytest.skip('explicit isolated Redis URL required')
    import redis
    from app.redis_client import RedisClient
    assert url == 'redis://127.0.0.1:16379/0', 'test must not clear a production Redis database'
    connection = redis.Redis.from_url(url, decode_responses=True)
    assert connection.ping()
    connection.flushdb()  # This port belongs exclusively to this round's test process.
    client = RedisClient()
    client._enabled = True
    client._client = connection
    monkeypatch.setattr(cache, 'redis_cache', client)
    yield connection, client
    connection.flushdb()
    connection.close()


@pytest.mark.parametrize('change,enabled,invalidation_outage', [
    ('source_update', True, False), ('source_update', True, True),
    ('source_update', False, False), ('rollback', True, False),
    ('rollback', True, True), ('rollback', False, False),
])
def test_album_actual_api_uses_current_projection_epoch(
    album_api, actual_redis, monkeypatch, change, enabled, invalidation_outage,
):
    client, factory, run, engine, album_id = album_api
    redis, redis_client = actual_redis
    redis_client._enabled = enabled
    if invalidation_outage:
        monkeypatch.setattr(cache, 'invalidate_cache', lambda *prefixes: None)
    # Use a currently supported album criterion. Source-only text parity is
    # separately asserted below; it must not be hidden by cache testing.
    url = f'/api/albums/{album_id}/contents?q=id:1&limit=100'

    def album_ids():
        response = client.get(url)
        assert response.status_code == 200, response.text
        return {item['id'] for item in response.json()['media']}

    before = album_ids()
    assert before == ids(client, 'id:1') == {1}
    assert album_ids() == before
    old_keys = set(redis.scan_iter('album_contents:*'))
    if enabled:
        assert old_keys and redis.info('stats')['keyspace_hits'] >= 1
    with factory() as db:
        if change == 'source_update':
            selected = db.get(SourceMetadataRecord, 101)
            for source in db.query(SourceMetadataRecord).filter_by(source_work_id=selected.source_work_id):
                source.title = 'ReplacementGarden'
            db.commit()
        else:
            product.rollback_pixiv_product_run(db, run['run_key'])
    expected = ids(client, 'id:1')
    if change == 'source_update':
        assert 1 not in ids(client, 'MoonGarden')
    assert album_ids() == expected
    if enabled:
        new_keys = set(redis.scan_iter('album_contents:*'))
        assert new_keys - old_keys, 'same album URL must use the committed projection epoch'
    # Verify the cached response against an uncached invocation of the same API.
    redis_client._enabled = False
    assert album_ids() == expected


def test_uncached_album_source_text_matches_ordinary_search_owner_gate(album_api, actual_redis):
    """Owner expectation retained, even though this is a newly discovered scope gap."""
    client, factory, run, engine, album_id = album_api
    actual_redis[1]._enabled = False
    response = client.get(f'/api/albums/{album_id}/contents?q=MoonGarden&limit=100')
    assert response.status_code == 200, response.text
    assert {item['id'] for item in response.json()['media']} == ids(client, 'MoonGarden')


def test_album_epoch_and_both_invalidation_paths_preserve_other_cache_contracts(monkeypatch):
    prefixes = []
    monkeypatch.setattr(cache, 'invalidate_cache', lambda *items: prefixes.append(set(items)))
    cache.invalidate_source_concept_search_cache()
    cache.invalidate_source_metadata_search_cache()
    assert all('album_contents' in group for group in prefixes)
    class MemoryCache:
        _enabled = True
        data = {}
        def get(self, key): return self.data.get(key)
        def set(self, key, value, expire=3600): self.data[key] = value
    monkeypatch.setattr(cache, 'redis_cache', MemoryCache())
    request = Request({'type': 'http', 'method': 'GET', 'scheme': 'http',
                       'path': '/other', 'query_string': b'', 'headers': [],
                       'server': ('testserver', 80)})
    calls = []
    @cache.cache_response(key_prefix='album_list')
    async def other(request):
        calls.append(True)
        return {'value': len(calls)}
    assert asyncio.run(other(request=request)) == {'value': 1}
    assert asyncio.run(other(request=request)) == {'value': 1}
    assert len(calls) == 1  # An unrelated cache still works without a DB/epoch.


@pytest.mark.parametrize('operation', ['rollback', 'apply'])
def test_real_pg_projection_mutators_wait_and_refresh_stale_run(real_api, operation, record_property):
    client, factory, run_result, engine = real_api
    if engine.dialect.name != 'postgresql':
        pytest.skip('two real PostgreSQL connections required')
    key = run_result['run_key']
    ready = threading.Event()
    invoke = threading.Event()
    finished = threading.Event()
    outcome = {}

    def second_executor():
        with Session(engine, expire_on_commit=False) as db:
            # Deliberately retain the pre-concurrent-update ORM identity.
            stale = db.query(SourceConceptProductRun).filter_by(run_key=key).one()
            assert stale.status == 'active'
            outcome['pid'] = db.execute(text('select pg_backend_pid()')).scalar_one()
            candidate = product.build_clustering_from_source_metadata_session(db)
            ready.set()
            try:
                assert invoke.wait(10)
                if operation == 'rollback':
                    product.rollback_pixiv_product_run(db, key)
                else:
                    product.apply_pixiv_product_plan(db, candidate, scope_key='a1_regression',
                                                     source_mode='repository_synthetic', apply=True)
                outcome['result'] = 'unexpected_success_using_old_guard'
            except product.PixivProductIntegrationError as error:
                outcome['result'] = str(error)
                db.rollback()
            except BaseException as error:
                outcome['thread_error'] = repr(error)
                db.rollback()
            finally:
                finished.set()

    worker = threading.Thread(target=second_executor, daemon=True)
    worker.start()
    owner = Session(engine)
    observed_wait = None
    try:
        assert ready.wait(10), 'second real connection did not initialize'
        owner.execute(text('SELECT pg_advisory_xact_lock(74125152)'))
        current = owner.query(SourceConceptProductRun).filter_by(run_key=key).with_for_update().one()
        if operation == 'rollback':
            guard = copy.deepcopy(current.rollback_guard_json)
            guard['rollback_available'] = False
            current.rollback_guard_json = guard
        else:
            current.result_fingerprint = 'concurrent_guard_must_be_refreshed'
        owner.flush()
        invoke.set()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            owner.execute(text('select pg_stat_clear_snapshot()'))
            wait = owner.execute(text('select wait_event_type,wait_event from pg_stat_activity where pid=:pid'),
                                 {'pid': outcome['pid']}).one_or_none()
            if wait and wait[0] == 'Lock' and wait[1] == 'advisory':
                observed_wait = tuple(wait)
                break
            if finished.is_set():
                break
            time.sleep(.02)
        owner.commit()  # Release only after the second executor's wait is observed.
        assert finished.wait(10), 'second executor did not finish after owner commit'
    finally:
        owner.rollback()
        owner.close()
        invoke.set()
        worker.join(timeout=10)
    record_property('real_pg_wait', repr(observed_wait))
    record_property('second_executor_outcome', repr(outcome))
    assert not worker.is_alive() and 'thread_error' not in outcome, outcome
    assert observed_wait == ('Lock', 'advisory'), outcome
    expected = ('px3_rollback_guard_not_satisfied' if operation == 'rollback'
                else 'px3_existing_run_fingerprint_conflict')
    assert outcome['result'] == expected
    with factory() as db:
        assert db.query(SourceConceptProductRun).filter_by(run_key=key).one().status == 'active'


@pytest.mark.parametrize('drift', ['provider', 'space', 'polling', 'old_copy', 'production_apply'])
def test_current_round_rules_reject_authority_or_resource_expansion(drift):
    from scripts.production_pixiv_a2_state import validate
    from scripts.check_documentation_state import DocumentationStateError
    root = Path(__file__).resolve().parents[1]
    state = json.loads((root/'docs/state/current-phase.json').read_text(encoding='utf8'))
    validate(state, root)
    changed = copy.deepcopy(state)
    if drift == 'provider': changed['execution_round']['provider_calls'] = 1
    if drift == 'space': changed['execution_round']['temporary_peak_limit_bytes'] += 1
    if drift == 'polling': changed['execution_round']['remote_checks']['polling'] = True
    if drift == 'old_copy': changed['execution_round']['old_partial_copy'] = 'resume_old_copy'
    if drift == 'production_apply': changed['authorities']['pixiv_apply'] = True
    with pytest.raises(DocumentationStateError):
        validate(changed, root)
