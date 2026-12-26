from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError
from app.models import SourceConceptProductRun,SourceConceptProductMediaBinding,SourceMetadataRecord,Media
from app.models import SourceNameObservation, SourceTagObservation
from app.services import pixiv_product_integration_service as product
from app.services.production_pixiv_service import build_production_inputs, replace_production_projection
from test_production_pixiv_a1 import real_api,ids
from test_production_pixiv_a2 import scope_for,build,apply,seed_historical_partial
from test_production_pixiv_a2 import _seed_untyped_alias_occurrence


def _epoch(db):
    return db.execute(text('SELECT revision FROM blombooru_source_binding_cache_epoch WHERE id=1')).scalar_one()


def _active_snapshot(factory, expected):
    with factory() as db:
        runs = db.query(SourceConceptProductRun).order_by(SourceConceptProductRun.id).all()
        assert {r.run_key for r in runs if r.status == 'active'} == expected
        ownership = [(r.run_key, r.status, r.result_fingerprint, product._rollback_ownership_fingerprint(db, r))
                     for r in runs]
        bindings = db.execute(text('SELECT * FROM blombooru_source_concept_product_media_bindings ORDER BY id')).all()
        return ownership, bindings, _epoch(db)


def _assert_unlocked(factory):
    with factory() as contender:
        assert contender.execute(text('SELECT pg_try_advisory_xact_lock(74125152)')).scalar_one()
        contender.execute(text('LOCK TABLE blombooru_media, blombooru_source_metadata_records, '
            'blombooru_source_name_observations, blombooru_source_tag_observations IN ROW EXCLUSIVE MODE NOWAIT'))


def _same_page_source(db):
    src = db.get(SourceMetadataRecord, 104)
    values = {col.name: getattr(src, col.name) for col in SourceMetadataRecord.__table__.columns
              if col.name not in ('id', 'provider_record_key', 'created_at', 'updated_at', 'artist_name')}
    db.add(SourceMetadataRecord(id=999, provider_record_key='new-same-work-page-media',
                                artist_name='NewGardenName', **values))


def _add_name(db):
    db.add(SourceNameObservation(source_metadata_record_id=104, provider='pixiv', observation_key='fixture-account',
        media_id=4, source_work_id='910000003', source_page_index=0, raw_name='FourthAccount',
        normalized_name='fourthaccount', canonical_name_key='fourthaccount', name_role='artist',
        source_field='pixiv_user_account', status='observed'))


@pytest.mark.parametrize('change', ['same_page', 'title', 'delete', 'work', 'page', 'eligibility', 'name', 'tag'])
def test_pg_final_reread_rejects_committed_drift_after_graph_and_plan(real_api, change, record_property):
    _, factory, independent, engine = real_api
    if engine.dialect.name != 'postgresql':
        pytest.skip('two real PostgreSQL connections required')
    with factory() as owner, factory() as writer:
        if change == 'name':
            _add_name(owner)
            owner.commit()
        scope = scope_for(owner)
        old = seed_historical_partial(owner, build(owner, ['910000001']), scope)
        expected = {old['run_key'], independent['run_key']}
        # Emulate the CLI's long-lived initial read-only snapshot.
        owner.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        records, _ = build_production_inputs(owner, scope)
        run = build(owner)
        plan = replace_production_projection(owner, run, scope=scope)
        pid = writer.execute(text('SELECT pg_backend_pid()')).scalar_one()
        assert pid != owner.execute(text('SELECT pg_backend_pid()')).scalar_one()
        src = writer.get(SourceMetadataRecord, 104)
        if change == 'same_page':
            _same_page_source(writer)
        elif change == 'delete':
            writer.delete(src)
        elif change == 'name':
            writer.query(SourceNameObservation).filter_by(source_metadata_record_id=104).one().raw_name = 'ChangedAccount'
        elif change == 'tag':
            writer.query(SourceTagObservation).filter_by(source_metadata_record_id=104).one().raw_tag = 'UpdatedPetal'
        else:
            field, value = {'title': ('title', 'ChangedGarden'), 'work': ('source_work_id', '910000004'),
                            'page': ('source_page_index', 1), 'eligibility': ('status', 'metadata_pending')}[change]
            setattr(src, field, value)
        writer.commit()
        assert build_production_inputs(owner, scope)[0] == records
        current, coverage = build_production_inputs(writer, scope)
        assert current != records
        if change == 'same_page':
            assert next(r['eligible_record_ids'] for r in coverage['items'] if r['media_id'] == 4) == [104, 999]
            assert coverage['counts'] == {'metadata_complete': 4}
            assert product.binding_plan_summary(product.plan_media_bindings(writer, run)) == plan['media_binding']
        before = _active_snapshot(factory, expected)
        with pytest.raises(ValueError, match='complete_source_snapshot_changed'):
            replace_production_projection(owner, run, scope=scope)
        owner.rollback()
        with pytest.raises(ValueError, match='complete_source_snapshot_changed'):
            replace_production_projection(owner, run, scope=scope, apply=True, accepted_plan=plan)
        assert not owner.in_transaction()
        _assert_unlocked(factory)
        assert _active_snapshot(factory, expected) == before
        record_property('drift_rejected', change)


@pytest.mark.parametrize('change', ['title', 'name', 'tag'])
def test_pg_commit_after_projection_mutex_before_reread_forces_refresh(real_api, change, record_property):
    _, factory, independent, engine = real_api
    if engine.dialect.name != 'postgresql':
        pytest.skip('two real PostgreSQL connections required')
    with factory() as owner, factory() as writer:
        _add_name(owner)
        owner.commit()
        scope = scope_for(owner)
        old = seed_historical_partial(owner, build(owner, ['910000001']), scope)
        expected = {old['run_key'], independent['run_key']}
        run = build(owner)
        plan = replace_production_projection(owner, run, scope=scope)
        model, key, value = {'title': (SourceMetadataRecord, 'title', 'ChangedGarden'),
                             'name': (SourceNameObservation, 'raw_name', 'ChangedAccount'),
                             'tag': (SourceTagObservation, 'raw_tag', 'ChangedPetal')}[change]
        def read(db):
            if model is SourceMetadataRecord:
                return db.get(model, 104)
            return db.query(model).filter_by(source_metadata_record_id=104).one()
        retained = read(owner)
        original = getattr(retained, key)
        pids = [db.execute(text('SELECT pg_backend_pid()')).scalar_one() for db in (owner, writer)]
        assert len(set(pids)) == 2
        barrier = []
        def after_mutex(conn, cursor, statement, parameters, context, executemany):
            if 'pg_advisory_xact_lock(74125152)' in statement and not barrier:
                assert not writer.execute(text('SELECT pg_try_advisory_xact_lock(74125152)')).scalar_one()
                setattr(read(writer), key, value)
                writer.commit()
                assert getattr(retained, key) == original
                barrier.append(_active_snapshot(factory, expected))
        event.listen(owner.connection(), 'after_cursor_execute', after_mutex)
        with pytest.raises(ValueError, match='complete_source_snapshot_changed'):
            replace_production_projection(owner, run, scope=scope, apply=True, accepted_plan=plan)
        assert not owner.in_transaction()
        assert barrier == [_active_snapshot(factory, expected)]
        _assert_unlocked(factory)
        assert getattr(read(owner), key) == value
        record_property('owner_writer_pids', ','.join(map(str, pids)))


def test_pg_source_writer_waits_through_projection_commit_then_invalidates_binding(real_api, record_property):
    from app.services.pixiv_product_media_binding import current_binding_columns_condition
    client, factory, independent, engine = real_api
    if engine.dialect.name != 'postgresql':
        pytest.skip('two real PostgreSQL connections required')
    started = Queue()
    def update():
        with factory() as writer:
            writer.execute(text("SET LOCAL statement_timeout='10s'"))
            started.put(writer.execute(text('SELECT pg_backend_pid()')).scalar_one())
            writer.execute(text("UPDATE blombooru_source_metadata_records SET title='AfterCommit' WHERE id=104"))
            writer.commit()
    with ThreadPoolExecutor(max_workers=1) as pool, factory() as owner:
        scope = scope_for(owner)
        run = build(owner)
        plan = replace_production_projection(owner, run, scope=scope)
        owner_pid = owner.execute(text('SELECT pg_backend_pid()')).scalar_one()
        pending = []
        def before_commit(session):
            # The new projection is visible locally. The writer must block at
            # the relation, even before PostgreSQL chooses any existing row.
            bind = SourceConceptProductMediaBinding
            assert session.query(bind).filter_by(source_metadata_record_id=104).count()
            revision = _epoch(session)
            job = pool.submit(update)
            pid = started.get(timeout=5)
            assert pid != owner_pid
            deadline = monotonic() + 5
            while monotonic() < deadline:
                blocked = session.execute(text("""
                    SELECT EXISTS (SELECT 1 FROM pg_locks WHERE pid=:pid AND NOT granted
                        AND relation='blombooru_source_metadata_records'::regclass AND mode='RowExclusiveLock')
                        AND pg_backend_pid()=ANY(pg_blocking_pids(:pid))
                """), {'pid': pid}).scalar_one()
                if blocked:
                    break
                if job.done():
                    job.result()
                    pytest.fail('source writer escaped before commit')
            assert blocked and not job.done()
            pending.append((job, revision))
            record_property('verified_relation_wait', f'{owner_pid} blocks {pid}')
        event.listen(owner, 'before_commit', before_commit, once=True)
        result = replace_production_projection(owner, run, scope=scope, apply=True, accepted_plan=plan)
        assert result['applied'] and len(pending) == 1
        job, revision = pending[0]
        job.result(timeout=10)
        assert _epoch(owner) == revision + 1
        assert owner.get(SourceMetadataRecord, 104).title == 'AfterCommit'
        bind = SourceConceptProductMediaBinding
        active = owner.query(bind).filter(current_binding_columns_condition(bind, SourceConceptProductRun,
                                                                            SourceMetadataRecord))
        assert not active.filter(bind.source_metadata_record_id == 104).count()
        assert active.filter(bind.source_metadata_record_id == 103).count()
        assert owner.query(SourceConceptProductRun).filter_by(run_key=independent['run_key'], status='active').count() == 1
    assert 4 not in ids(client, 'OtherGarden')


def test_pg_insert_and_observation_guards_rollback_timeout_and_replay_release(real_api, record_property):
    _, factory, independent, engine = real_api
    if engine.dialect.name != 'postgresql':
        pytest.skip('two real PostgreSQL connections required')
    with factory() as owner, factory() as writer:
        scope = scope_for(owner)
        run = build(owner)
        plan = replace_production_projection(owner, run, scope=scope)
        initial = _active_snapshot(factory, {independent['run_key']})
        writer.execute(text("UPDATE blombooru_source_tag_observations SET raw_tag='Guarded' WHERE source_metadata_record_id=104"))
        owner.execute(text("SET LOCAL lock_timeout='200ms'"))
        with pytest.raises(OperationalError) as error:
            replace_production_projection(owner, run, scope=scope, apply=True, accepted_plan=plan)
        assert error.value.orig.pgcode == '55P03' and not owner.in_transaction()
        writer.rollback()
        _assert_unlocked(factory)
        assert _active_snapshot(factory, {independent['run_key']}) == initial
        owner.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ'))
        with pytest.raises(ValueError, match='read_committed_transaction_required'):
            replace_production_projection(owner, run, scope=scope, apply=True, accepted_plan=plan)
        assert not owner.in_transaction()
        blocked = []
        def before_commit(session):
            for table, mutate in (
                ('metadata', _same_page_source), ('names', _add_name),
                ('tags', lambda db: db.execute(text("DELETE FROM blombooru_source_tag_observations WHERE source_metadata_record_id=104"))),
                ('media', lambda db: db.execute(text("UPDATE blombooru_media SET filename='other.png' WHERE id=4"))),
            ):
                writer.execute(text("SET LOCAL lock_timeout='200ms'"))
                with pytest.raises(OperationalError) as failure:
                    mutate(writer)
                    writer.flush()
                assert failure.value.orig.pgcode == '55P03'
                blocked.append(table)
                writer.rollback()
        event.listen(owner, 'before_commit', before_commit, once=True)
        first = replace_production_projection(owner, run, scope=scope, apply=True, accepted_plan=plan)
        assert blocked == ['metadata', 'names', 'tags', 'media']
        record_property('write_lock_timeouts', ','.join(blocked))
        _assert_unlocked(factory)
        expected = {first['run_key'], independent['run_key']}
        before = _active_snapshot(factory, expected)
        assert apply(owner, run, scope)['idempotent_replay']
        assert not owner.in_transaction()
        _assert_unlocked(factory)
        assert _active_snapshot(factory, expected) == before


@pytest.mark.parametrize('case',['constraint','typed_review','extra_member','unassigned_literal'])
def test_untyped_alias_real_api_keeps_component_boundary_and_set_algebra(real_api,case):
    from app.models import SourceConcept,SourceConceptSignal,SourceConceptSignalLink
    client,factory,_,_=real_api
    with factory() as db:
        _,signal,_=_seed_untyped_alias_occurrence(db,cannot_link=case=='constraint')
        if case in {'typed_review','extra_member'}:
            link=db.query(SourceConceptSignalLink).filter_by(signal_id=signal.id).one()
            concept=db.get(SourceConcept,link.concept_id)
            if case=='typed_review':concept.concept_type_hint='work'
            else:
                peer=db.query(SourceConceptSignal).filter(SourceConceptSignal.id!=signal.id).first()
                db.add(SourceConceptSignalLink(signal_id=peer.id,concept_id=concept.id,link_status='needs_review',run_id=link.run_id,
                    resolver_version='isolated-constraint-regression',resolution_reason_code='constraint_component_member'))
        db.commit()
    expected={1,2,3,4} if case=='unassigned_literal' else {1,2,3}
    assert ids(client,'MoonPetal')==expected
    literal_and_alias=ids(client,'SunPetal')
    assert literal_and_alias=={1,2,3,4}
    assert ids(client,'MoonPetal SunPetal')==expected&literal_and_alias
    assert ids(client,'SunPetal -MoonPetal')==literal_and_alias-expected


def test_completion_non_name_withdraws_source_search_support(real_api,tmp_path):
    from app.services.production_pixiv_service import production_consumer,build_production_clustering
    from app.services.pixiv_metadata_projection_service import build_canonical_pixiv_aggregates_from_session
    from app.services.production_pixiv_role_extraction import ROLE_SCHEMA,complete_contextual_production_roles
    from app.services.production_pixiv_semantics import build_semantic_vocabulary,adapt_production_semantics
    from test_production_pixiv_role_coverage import Responses,candidate
    from test_production_pixiv_role_extraction import task_budget
    client,factory,independent,_=real_api
    with factory() as db:
        # Explicitly isolate this fixture's production source path; no real
        # media, accepted ordinary tag or independent run is altered.
        product.rollback_pixiv_product_run(db,independent['run_key'])
        consumer=production_consumer(build_canonical_pixiv_aggregates_from_session(db))
        apply(db,build_production_clustering(consumer),scope_for(db))
    before=client.get('/api/search',params={'q':'SunPetal','limit':100}).json()
    assert {r['id'] for r in before['items']}=={3,4}
    assert before['source_concept_expansions']
    vocabulary=build_semantic_vocabulary([])
    provider=Responses(lambda group:([],[{'raw_value':tag['raw_tag'],'disposition':'non_name','reason_code':'fixture_description'}
        for tag in group['tags']]))
    facts=complete_contextual_production_roles(consumer,vocabulary,{'schema_version':ROLE_SCHEMA,'records':{}},
        provider=provider,budget=task_budget(tmp_path,provider),cache_dir=tmp_path/'roles')
    checked=adapt_production_semantics(consumer,vocabulary,facts)
    assert all(s.status=='rejected' for s in checked.signals if s.raw_value=='SunPetal'),[(s.raw_value,s.role_hint,s.status,s.evidence_payload) for s in checked.signals if s.raw_value=='SunPetal']
    with factory() as db:
        apply(db,build_production_clustering(consumer,vocabulary=vocabulary,role_facts=facts),scope_for(db))
    after=client.get('/api/search',params={'q':'SunPetal','limit':100}).json()
    assert after['source_concept_expansions']==[]
    # Literal source-tag retrieval is an independent valid support. A non-name
    # decision removes concept expansion, never the underlying provider tag.
    assert {r['id'] for r in after['items']}=={3,4}
    assert ids(client,'AsterHistorical')=={1,2,3}


@pytest.mark.parametrize('other_status',['active','needs_review'])
def test_alias_literal_recall_respects_another_typed_cannot_link_concept(real_api,other_status):
    from dataclasses import replace
    from app.services.production_pixiv_service import production_consumer,build_production_clustering
    from app.services.pixiv_metadata_projection_service import build_canonical_pixiv_aggregates_from_session
    client,factory,_,_=real_api
    with factory() as db:
        consumer=production_consumer(build_canonical_pixiv_aggregates_from_session(db))
        consumer=replace(consumer,signals=tuple(replace(s,role_hint='work',work_context_key=None,
            status=other_status if s.evidence_payload['work_id']=='910000003' else 'active',
            trust_tier='medium' if other_status=='needs_review' and s.evidence_payload['work_id']=='910000003' else 'strong')
            if s.origin_type=='pixiv_tag_observation' else s for s in consumer.signals))
        initial=build_production_clustering(consumer)
        by_work={s.evidence_payload['work_id']:s for s in initial.resolution.signals if s.origin_type=='pixiv_tag_observation'}
        a,b,c=[by_work[w] for w in ('910000001','910000002','910000003')]
        judgments=[{'left_signal_key':left.signal_key,'right_signal_key':right.signal_key,
            'decision':decision,'confidence':.99,'cache_key':'separated-alias-'+str(index)}
            for index,(left,right,decision) in enumerate(((a,b,'must_link'),(b,c,'cannot_link')))]
        run=build_production_clustering(consumer,judgments=judgments)
        links={r.signal_key:r.concept_key for r in run.resolution.links}
        assert links[a.signal_key]==links[b.signal_key] and links[c.signal_key]!=links[b.signal_key]
        apply(db,run,scope_for(db))
    # The literal SunPetal query may match both identities. MoonPetal may not
    # inherit the same-name occurrence that the accepted constraint separated.
    assert 4 in ids(client,'SunPetal')
    assert 4 not in ids(client,'MoonPetal')
    assert ids(client,'MoonPetal')=={1,2,3}
    assert 4 not in ids(client,'MoonPetal SunPetal')
    assert ids(client,'SunPetal -MoonPetal')=={4}


def test_cumulative_projection_search_and_owned_rollback_preserve_independent_consumer(real_api):
    client,factory,independent,engine=real_api
    baseline={query:ids(client,query) for query in ('AsterCurrent','AsterHistorical','AsterCurrent MoonGarden','AsterCurrent -MoonGarden')}
    with factory() as db:
        independent_row=db.query(SourceConceptProductRun).filter_by(run_key=independent['run_key']).one()
        independent_fingerprint=product._rollback_ownership_fingerprint(db,independent_row)
        scope=scope_for(db)
        first=seed_historical_partial(db,build(db,['910000001']),scope)
        full=apply(db,build(db),scope)
        assert product._rollback_ownership_fingerprint(db,independent_row)==independent_fingerprint
        owned=db.query(SourceConceptProductRun).filter_by(run_key=full['run_key']).one()
        assert {row.media_id for row in db.query(SourceConceptProductMediaBinding).filter_by(product_run_id=owned.id)}=={1,2,3,4}
    assert ids(client,'AsterHistorical')=={1,2,3}
    assert ids(client,'AsterCurrent MoonGarden')=={1,2}
    assert ids(client,'AsterCurrent -MoonGarden')=={3,4}
    assert client.get('/api/media/1').status_code==200
    with factory() as db:
        product.rollback_pixiv_product_run(db,full['run_key'])
        assert db.query(SourceConceptProductRun).filter_by(run_key=independent['run_key']).one().status=='active'
        assert db.query(SourceConceptProductRun).filter_by(run_key=first['run_key']).one().status=='rolled_back'
        assert product._rollback_ownership_fingerprint(db,independent_row)==independent_fingerprint
    assert {query:ids(client,query) for query in baseline}==baseline


@pytest.mark.parametrize('change',['update','partial_update','delete','transaction_rollback'])
def test_full_scope_source_change_withdrawal_and_formal_replacement(real_api,change):
    client,factory,independent,engine=real_api
    with factory() as db:
        scope=scope_for(db);first=apply(db,build(db),scope)
        independent_key=independent['run_key']
    assert 1 in ids(client,'MoonGarden')
    with factory() as db:
        selected=db.get(SourceMetadataRecord,101)
        if change=='delete':db.delete(selected)
        else:
            selected.title='ReplacementGarden'
            if change=='update':
                for record in db.query(SourceMetadataRecord).filter_by(source_work_id=selected.source_work_id):
                    record.title='ReplacementGarden'
        if change=='transaction_rollback':db.rollback()
        else:db.commit()
    assert (1 in ids(client,'MoonGarden')) is (change=='transaction_rollback')
    with factory() as db:
        if change in {'partial_update','delete'}:
            before=[(b.id,b.product_run_id,b.media_id) for b in db.query(SourceConceptProductMediaBinding).order_by(SourceConceptProductMediaBinding.id)]
            with pytest.raises(ValueError,match='fixed_media'):
                apply(db,build(db),scope)
            assert before==[(b.id,b.product_run_id,b.media_id) for b in db.query(SourceConceptProductMediaBinding).order_by(SourceConceptProductMediaBinding.id)]
            assert db.query(SourceConceptProductRun).filter_by(run_key=first['run_key']).one().status=='active'
            assert db.query(SourceConceptProductRun).filter_by(run_key=independent_key).one().status=='active'
            return
        withdrawn=product.rollback_pixiv_product_run(db,first['run_key'])
        assert withdrawn['rolled_back']
        assert product.rollback_pixiv_product_run(db,first['run_key'])['idempotent_replay']
        assert db.query(SourceConceptProductRun).filter_by(run_key=independent_key).one().status=='active'
        replacement=apply(db,build(db),scope)
        assert apply(db,build(db),scope)['idempotent_replay']
        assert db.query(Media).count()==4
        owned=db.query(SourceConceptProductRun).filter_by(run_key=replacement['run_key']).one()
        media_ids={b.media_id for b in db.query(SourceConceptProductMediaBinding).filter_by(product_run_id=owned.id)}
        expected={'delete':{2,3,4},'partial_update':{3,4}}.get(change,{1,2,3,4})
        assert media_ids==expected
    if change=='update':assert 1 in ids(client,'ReplacementGarden')
    assert 3 in ids(client,'AsterHistorical')


def test_real_api_recalls_current_literal_alias_without_overlay_or_identity_promotion(real_api,monkeypatch):
    from dataclasses import replace
    from app.models import SourceConceptSignal
    from app.services.production_pixiv_service import production_consumer,build_production_clustering
    from app.services.pixiv_metadata_projection_service import build_canonical_pixiv_aggregates_from_session
    from app.services import source_concept_search_service as source_search
    client,factory,_,_=real_api
    with factory() as db:
        consumer=production_consumer(build_canonical_pixiv_aggregates_from_session(db))
        consumer=replace(consumer,signals=tuple(replace(s,role_hint='work',trust_tier='strong',status='active',work_context_key=None)
            if s.origin_type=='pixiv_tag_observation' and s.evidence_payload['work_id']!='910000003' else s for s in consumer.signals))
        initial=build_production_clustering(consumer)
        typed=[s for s in initial.resolution.signals if s.origin_type=='pixiv_tag_observation' and s.role_hint=='work']
        run=build_production_clustering(consumer,judgments=[{'left_signal_key':typed[0].signal_key,
            'right_signal_key':typed[1].signal_key,'decision':'must_link','confidence':.99,'cache_key':'api-alias-recall-fixture'}])
        apply(db,run,scope_for(db))
        assert 4 not in source_search.source_layer_search_path_media_ids(db,'MoonPetal',include_needs_review=False)['identity']
    monkeypatch.setattr(source_search,'_overlay_fallback_media_ids',lambda *a:(_ for _ in ()).throw(AssertionError('unrelated overlay enabled')))
    assert 4 in ids(client,'MoonPetal')
    assert 4 in ids(client,'MoonPetal SunPetal')
    assert 4 not in ids(client,'MoonPetal -SunPetal')
    with factory() as db:
        signal=db.query(SourceConceptSignal).filter_by(created_by_run_id=run.resolution.run_id,
            canonical_key='sunpetal',role_hint='unknown').one()
        assert signal.role_hint=='unknown'
        signal.origin_type='pixiv_title_observation';db.commit()
    assert 4 not in ids(client,'MoonPetal')
    with factory() as db:
        signal=db.query(SourceConceptSignal).filter_by(created_by_run_id=run.resolution.run_id,
            canonical_key='sunpetal',role_hint='unknown').one()
        signal.origin_type='pixiv_tag_observation';db.get(SourceMetadataRecord,104).title='Changed revision';db.commit()
    assert 4 not in ids(client,'MoonPetal')
