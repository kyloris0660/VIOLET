"""Exact source delta and affected verification after the one authorized full run.

The full run remains evidence for its actual source. This contract permits only
the registered launcher, live source-revision, complete owned-business, and
concept-chip evidence, review102 literal-component boundary, and reviews103104
business-valid source and trusted candidate Git corrections, including the
same validity rule for retained role responses in review105.
Review106 adds strict settled-call admission before runtime exact, semantic,
or legacy cache reuse, with the original paid ticket retained on migration.
Reviews107-109 apply that admission to role units, bind the exact historical
88 nodes and preserve every original debit field under the sealed backfill.
Reviews110-111 bind the canonical launcher root to trusted Git and refuse
actual reservation/cap overruns in settlement, cache and native source proof.
Reviews113-114 bind every correction predecessor to its exact paid input and
revalidate cached role projections on every read before they shape paid pairs.
It never describes that correction as documentation-only or as another full run.
"""
import hashlib
import json
from datetime import datetime
from pathlib import Path

BASELINE = 'd26bd0c5cde6865a2760a8c59b749a9fb4652ace'
REGISTRY = 'docs/state/production-pixiv-a2-post-full-fix.json'
REGISTRY_SCOPE = 'verified-launcher-runtime-metadata-live-source-revision-owned-business-chip-literal-component-and-source-git-release-gates'
LITERAL_QUERY_FILE = 'backend/app/services/source_concept_search_service.py'
LITERAL_QUERY_BEFORE_SHA256 = 'fc2b7f14691c5a536661aed9615971f116b9a9784840d85bd85bfb6d8c4d01bd'
LITERAL_QUERY_AFTER_SHA256 = '2af2abadb0a6d9671c4f8a3d6b8acfdae756b9889f665fe2884777799b75b34f'
RELEASE_GATE_SOURCE_DELTAS = {'backend/app/services/production_pixiv_role_extraction.py': {'before_sha256': '286f861a58842384ce5b862fd67fc988c703ad3fbaaf73efc6a3a2f903ff87ca', 'after_sha256': 'c7fd5bf31279299026b4fc56a9f0fcc8b50c0eeed54dd1d41aff923c5babc61a'}, 'scripts/production_pixiv_budget_authority.py': {'before_sha256': '2094979b1c6e1427b81513e46128d6f136c660ca205215e7d841ce182a567744', 'after_sha256': '27a20b36948d1cff9ef1c9ef4f9e5e7e109c697f1777212a657e8ed325b9686a'}, 'backend/app/services/source_concept_budget.py': {'before_sha256': '236f32512630b3c5f050eaf394bd3c5215ba8eb97daa5dd915f8273586df1c57', 'after_sha256': 'da798e3fbabad3412528d44f72a2944b8395acb86554a9a0c58bfb9aaf85209d'}, 'backend/app/services/source_concept_resolver_service.py': {'before_sha256': 'b1639c8ee41001799a6bffc7d4a87cdb3b3223e7ac88c25d5145d736041f92e3', 'after_sha256': '04d20cf9fd096c3a5da0957bc1679204a6226dca1f58527ec60326999f7def2f'}, 'backend/app/services/production_pixiv_release_provenance.py': {'before_sha256': '2b73db3e16e7c54e00fccb9744489d70ca558ee5a70f3d26adec8d3cc1aabe10', 'after_sha256': '8cf46e018a7d67fee0ff2d328f1351ae680d18432222d2f891a5e5eff1d46b0b'}, 'scripts/trusted_git.py': {'before_sha256': '3cd8e062d3c897ba2eab8f84da3d6221de79c51f9fda5b1a5a0dd18d449ea4c1', 'after_sha256': '26080c26731ea8a78d76cca7492de61aa73dab2c4aca28039583fcc02dfb9691'}, 'scripts/production_pixiv_a2_evidence.py': {'before_sha256': 'cbbf71fe6594197e4503c30fd8cfc4f269659ce1350a79f2ed1ab84be15b8822', 'after_sha256': 'f4a845853129abf1862f27904b188c55a2a3244bf36a4585844680be0dcd1ddf'}, 'backend/app/services/production_pixiv_pair_correction.py': {'before_sha256': 'ca118bcded130e1043e9ebd3afe245faf1211e51e29c1731b16990b1c124841f', 'after_sha256': '8f094f52f3778238d4801d8fb39e9afb8bf9adae77db27fe98b5cd7d8a8a4d85'}}
ALLOWED_FILES = frozenset({
    'tests/test_production_pixiv_prefix_keyword_recall.py',
    'docs/state/production-pixiv-a2-approved-run.json',
    'scripts/production_pixiv_a2_service_evidence.py',
    'tests/test_production_pixiv_correction_gates.py',
    'tests/test_production_pixiv_review79.py',
    'backend/app/services/production_pixiv_role_sources.py',
    'backend/app/services/production_pixiv_role_recovery.py',
    'backend/app/services/production_pixiv_semantics.py',
    'backend/app/services/production_pixiv_release_inputs.py',
    'scripts/production_pixiv_runtime_snapshot.py',
    'tests/test_production_pixiv_role_sources.py',
    'tests/test_production_pixiv_role_recovery.py',
    'tests/test_production_pixiv_runtime_snapshot.py',
    'backend/app/services/production_pixiv_pair_correction.py',
    'tests/test_production_pixiv_reviews113_114.py',
    'backend/app/services/production_pixiv_role_extraction.py',
    'scripts/production_pixiv_budget_authority.py',
    'docs/state/production-pixiv-a2-budget-prefix-compatibility.json',
    'tests/test_production_pixiv_role_extraction.py', 'tests/test_production_pixiv_reviews107_109.py',
    'tests/test_production_pixiv_role_coverage.py',
    'tests/test_production_pixiv_reviews110_111.py',
    'backend/app/services/source_concept_resolver_service.py',
    'backend/app/services/source_concept_budget.py', 'tests/test_source_concept_task_budget.py',
    'scripts/trusted_git.py', 'scripts/production_pixiv_a2_full_suite.py',
    'scripts/production_pixiv_a2_post_full_fix.py', 'scripts/check_production_pixiv_a2.py',
    'tests/test_trusted_git.py', 'tests/test_production_pixiv_a2_post_full_fix.py',
    'docs/state/production-pixiv-a2-required-tests.json',
    'scripts/production_pixiv_a2_evidence.py', 'tests/test_production_pixiv_a2.py',
    'tests/test_production_pixiv_a2_evidence.py', 'docs/state/production-pixiv-a2-approved-projection.json',
    'scripts/violet_production_control.py', 'tests/test_production_launcher_control.py',
    LITERAL_QUERY_FILE, 'tests/test_production_pixiv_a2_api.py',
    'docs/state/production-pixiv-a2-ignored-inputs.json',
    'backend/app/services/production_pixiv_release_provenance.py',
    'tests/test_production_pixiv_adjudication.py',
    'tests/test_production_pixiv_release_inputs.py',
    'tests/test_production_pixiv_review68.py',
    'tests/test_production_pixiv_review60.py', 'tests/test_production_pixiv_correction29.py',
    'tests/test_production_pixiv_a1_contract.py',
})
BOUNDED_ROUND_AUTHORIZATION = {
    'owner_task': 'VIOLET-A2-候选修复与完整副本验收任务-20261210.md',
    'owner_task_sha256': '73d47b2ffa0fae1e6060389060a7605f9568091660726cb511fd175d5790938e',
    'previous_delivery_head': '1041673112bb9af864d3f77dd639cc0e83aa50c0',
    'scope': 'album_order_registry_bytes_review120_and_bounded_candidate_copy_admission',
    'additional_full_invocations': 0,
    'provider_calls': 0,
    'production_acceptance_claimed': False,
}
BOUNDED_ROUND_FILES = frozenset({
    '.gitattributes',
    'AGENTS.md', 'backend/app/utils/cache.py',
    'backend/app/services/pixiv_product_integration_service.py',
    'backend/app/services/production_pixiv_service.py',
    'scripts/production_pixiv_a2_state.py',
    'tests/test_production_pixiv_reviews117_118.py',
    'backend/app/routes/albums.py',
    'scripts/check_documentation_state.py',
})
# This is the owner's conditional envelope, never an apply token. The previous
# round remains a distinct, closed authorization in the predecessor registry.
ENGINEERING_ROUND_AUTHORIZATION = {
    'owner_task': 'VIOLET-A2-工程交付任务-20261212.md',
    'owner_task_sha256': '4e6ea7a10f6fed6aa939d21e867256094ad002e15e5cda771f704027b6111146',
    'bundle_sha256': '0560b173760e55a2bb31537bcc73ec3efc8ba565248631107da6a46d012db3e1',
    'previous_delivery_head': '6f4fea9e88bb58c2709fb12bf58a20878f259975',
    'round_id': 'a2-20261212-141825-p1',
    'mode': 'P1',
    'started_at_utc': '2026-12-12T14:18:25Z',
    'advancement_cutoff_utc': '2026-12-13T12:18:25Z',
    'deadline_utc': '2026-12-13T14:18:25Z',
    'unattended_limit_seconds': 86_400,
    'closeout_reserve_seconds': 7_200,
    'temporary_peak_limit_bytes': 20_000_000_000,
    'review_package_limit_bytes': 100_000_000,
    'additional_full_invocations': 0,
    'provider_calls': 0,
    'new_media_imports': 0,
    'formal_candidate_limit': 1,
    'formal_correction_allowance': 1,
    'environment_correction_allowance': 1,
    'isolated_copy_limit': 1,
    'controlled_production_window_limit': 1,
    'forward_commit_limit': 1,
    'necessary_rehearsed_recovery_limit': 1,
    'scope_fingerprint': '7e3db56668de893bfdde03dc979f16931954746c80c54f88bc41431667d30042',
    'replace_only': 'scv2-px3:762dd305bc4c468ae65df18213f5861f',
    'approved_projection': 'scv2-px3:61bf88218dee4f1236e155ee9ea10862',
    'production_requires_all': [
        'current_candidate_validation_and_raw_evidence',
        'cache_only_native_and_independent_original_sources',
        'all_13_fresh_copy_gates',
        'old_production_recovery_rehearsal_on_same_copy',
        'live_identity_scope_ownership_assets_and_current_backup',
        'no_conflicting_activity_or_unexplained_locks',
        'normal_launcher_and_isolated_edge_available',
        'independent_supervision_and_rehearsed_recovery',
        'remaining_validation_plus_twice_recovery_plus_margin_and_closeout',
        'peak_space_within_limit',
        'fresh_full_production_plan_bound_to_fixed_t0',
    ],
    'stop_after_delivery': True,
}
ENGINEERING_ROUND_FILES = frozenset({
    'AGENTS.md', 'scripts/production_pixiv_a2_state.py',
    'scripts/production_pixiv_a2_post_full_fix.py',
    'tests/test_production_pixiv_a2_post_full_fix.py',
    'tests/test_production_pixiv_a2.py', 'tests/test_production_pixiv_review60.py',
})
ENGINEERING_PROJECTIONS = frozenset({
    'docs/state/current-phase.json', 'docs/current-handoff.md',
    'docs/roadmap/current-mainline-roadmap.md', 'docs/project-roadmap.md',
    'docs/plans/production-pixiv-a2.md', 'docs/development/agent-runbook.md',
    'docs/phase-contracts.md', 'docs/reports/production-pixiv-a2-result.md',
    'docs/reports/production-pixiv-a2-summary.json',
})
R21_ROUND_AUTHORIZATION = {
    'owner_task': 'VIOLET-A2-R2.1-最终交付与合并.md',
    'owner_task_sha256': 'c0de5b52504b006dd459c2a1246680787d98e171cb35c2e2d4e6eabeff74881c',
    'bundle_sha256': 'a2e8c70d4d6843bc21af93e4875fbdccb27b3005058215c95f9f1afc51b836d2',
    'previous_delivery_head': '197c7a8e56ac936fb862303384ed82dc46d34fa2',
    'previous_business_head': '433bc3dd48937d16325c49f492ecf9dc7bacdf54',
    'accepted_mainline_base': '2b742ca3e49d4b7d361300e98e0b2d9c1a0eb63d',
    'round_id': 'a2-r21-20261213-000058',
    'started_at_utc': '2026-12-12T16:00:58.8449690Z',
    'advancement_cutoff_utc': '2026-12-13T14:00:58.8449690Z',
    'deadline_utc': '2026-12-13T16:00:58.8449690Z',
    'unattended_limit_seconds': 86_400,
    'closeout_reserve_seconds': 7_200,
    'temporary_peak_limit_bytes': 20_000_000_000,
    'review_package_limit_bytes': 100_000_000,
    'provider_calls': 0,
    'new_media_imports': 0,
    'additional_full_invocations': 0,
    'unpublished_candidate_replacement_limit': 1,
    'isolated_copy_limit': 1,
    'P1': True,
    'scope_fingerprint': '7e3db56668de893bfdde03dc979f16931954746c80c54f88bc41431667d30042',
    'replace_only': 'scv2-px3:762dd305bc4c468ae65df18213f5861f',
    'approved_projection': 'scv2-px3:61bf88218dee4f1236e155ee9ea10862',
    'controlled_production_window_limit': 1,
    'necessary_rehearsed_recovery_limit': 1,
    'production_requires_all': list(ENGINEERING_ROUND_AUTHORIZATION['production_requires_all']),
    'M1': True,
    'repository': 'kyloris0660/VIOLET',
    'pr_number': 153,
    'merge_attempt_limit': 1,
    'merge_requires_all': ['verified_production_delivery', 'separate_final_review_go',
                           'exact_reviewed_head_and_base', 'required_checks_and_repository_rules'],
    'stop_after_delivery': True,
}
R21_PRIOR_REGISTRY_SHA256 = '3f5f5355220bf651824df60b197f09e23ed66854d4b12ea77a5292d7aa054b19'
R21_REVIEW89 = 'tests/test_production_pixiv_review89.py'
R21_REVIEW89_BEFORE = 'b89ba8dab58b3c6c265ad9e6d165a4c89d555f7ef4ecfe3c5a21dcd348faec2c'
R21_BUDGET = 'backend/app/services/source_concept_budget.py'
R21_SERVICE = 'backend/app/services/production_pixiv_service.py'
R21_SOURCE_PINS = {
    R21_BUDGET: (RELEASE_GATE_SOURCE_DELTAS[R21_BUDGET]['after_sha256'],
                 '717a3fe4497ce0a6a562380672c2b6dbe9d3972a400da6b9cbfe588b9772cf99'),
    R21_SERVICE: ('e18c4e6dd222073ac85d6c3cb67a12381a72a240fb1cf4cefaf89103b1e53fde',
                  '3cff3d3bd34e79f4ca62c63e70445ddc2cab090a9d08214bc0723848f026d224'),
}
R21_FILES = frozenset({
    'AGENTS.md', R21_REVIEW89, R21_BUDGET, R21_SERVICE, 'tests/test_source_concept_task_budget.py',
    'scripts/production_pixiv_a2_post_full_fix.py', 'scripts/production_pixiv_a2_state.py',
    'scripts/check_documentation_state.py', 'tests/test_production_pixiv_a2_post_full_fix.py',
    'tests/test_production_pixiv_a2.py', 'tests/test_production_pixiv_review60.py',
    'tests/test_production_pixiv_release_inputs.py', 'tests/test_production_pixiv_a2_api.py',
})
SOURCE_REPLAY_HEAD = '8aeefb5e3f785360ca8b0cd55de7674d6ea62c3f'
REPLAY_SOURCE_FILES = frozenset({
    'scripts/run_production_pixiv_a2_concepts.py', 'scripts/run_production_pixiv_a2_metadata.py',
    'scripts/run_production_pixiv_a2_product.py', 'scripts/check_python_env.py', 'scripts/trusted_git.py',
})
REPLAY_GATE_FILES = frozenset({
    'tests/test_production_pixiv_prefix_keyword_recall.py',
    'docs/state/production-pixiv-a2-approved-run.json',
    'scripts/production_pixiv_a2_service_evidence.py',
    'backend/app/services/production_pixiv_pair_correction.py',
    'tests/test_production_pixiv_reviews113_114.py',
    'backend/app/services/production_pixiv_role_extraction.py',
    'scripts/production_pixiv_budget_authority.py',
    'docs/state/production-pixiv-a2-budget-prefix-compatibility.json',
    'tests/test_production_pixiv_role_extraction.py', 'tests/test_production_pixiv_reviews107_109.py',
    'tests/test_production_pixiv_role_coverage.py',
    'tests/test_production_pixiv_reviews110_111.py',
    'backend/app/services/source_concept_resolver_service.py',
    'backend/app/services/source_concept_budget.py', 'tests/test_source_concept_task_budget.py',
    'docs/state/production-pixiv-a2-required-tests.json',
    'scripts/check_production_pixiv_a2.py', 'scripts/production_pixiv_a2_evidence.py',
    'scripts/production_pixiv_a2_post_full_fix.py', 'tests/test_production_pixiv_a2.py',
    'tests/test_production_pixiv_a2_evidence.py', 'tests/test_production_pixiv_a2_post_full_fix.py',
    'docs/state/production-pixiv-a2-approved-projection.json', REGISTRY,
    'scripts/violet_production_control.py', 'tests/test_production_launcher_control.py',
    LITERAL_QUERY_FILE, 'tests/test_production_pixiv_a2_api.py',
    'docs/state/production-pixiv-a2-ignored-inputs.json',
    'scripts/trusted_git.py', 'backend/app/services/production_pixiv_release_provenance.py',
    'tests/test_production_pixiv_adjudication.py', 'tests/test_trusted_git.py',
    'tests/test_production_pixiv_release_inputs.py',
    'tests/test_production_pixiv_review68.py',
    'tests/test_production_pixiv_review60.py', 'tests/test_production_pixiv_correction29.py',
    'tests/test_production_pixiv_a1_contract.py',
})


def verify_literal_query_delta(before, after):
    """Admit only the exact isolated-PG/API-verified query correction.

    These hashes pin the whole old/new module, not a selected function summary.
    Full source loaders and current query/precision gates still run natively.
    This does not make the query correction behavior-neutral.
    """
    from scripts.check_production_pixiv_a2 import require
    digest = lambda value: hashlib.sha256(value).hexdigest()
    require(digest(before) == LITERAL_QUERY_BEFORE_SHA256
            and digest(after) == LITERAL_QUERY_AFTER_SHA256,
            'post_full_unregistered_literal_query_delta')
    return {'file': LITERAL_QUERY_FILE, 'before_sha256': digest(before),
            'after_sha256': digest(after), 'behavior_neutral_claimed': False,
            'current_query_and_precision_verification_required': True}


def verify_release_gate_source_delta(name, before, after):
    """Pin the two bounded release-gate corrections as complete source modules.

    Actual B3 evidence keeps its historical validator identity. A current full
    native replay must apply the stricter validity and trusted Git checks again.
    """
    from scripts.check_production_pixiv_a2 import require
    digest = lambda value: hashlib.sha256(value).hexdigest()
    require(name in RELEASE_GATE_SOURCE_DELTAS, 'source_replay_unregistered_release_gate')
    hashes = {'before_sha256': digest(before), 'after_sha256': digest(after)}
    require(hashes == RELEASE_GATE_SOURCE_DELTAS[name], 'source_replay_release_gate_delta')
    return {'file': name, **hashes, 'behavior_neutral_claimed': False,
            'current_full_native_readmission_required': True}


def verify_source_replay_carry_forward(root, *, candidate, prior_head, command, manifest,
                                     approved_identity, ledger_sha256):
    """Keep B3's actual source receipt while admitting exact bounded gate fixes.

    This validates only unchanged source computation and input identity. The
    current product loader must still perform its real full source verification.
    """
    from scripts.check_production_pixiv_a2 import require
    from scripts.trusted_git import resolve_trusted_git_executable, run_trusted_git_bytes
    root = Path(root).resolve(strict=True)
    git = resolve_trusted_git_executable(repo_root=root)
    def operation(*args):
        result = run_trusted_git_bytes(root, args, git=git)
        require(result.returncode == 0, 'source_replay_git_operation')
        return result.stdout
    registration = verify_registered_delta(root, BASELINE, candidate)
    require(not registration.get('r21_round'), 'source_replay_r21_native_required')
    require(prior_head == SOURCE_REPLAY_HEAD and candidate != prior_head
            and operation('rev-parse', 'HEAD').decode().strip() == candidate
            and operation('merge-base', prior_head, candidate).decode().strip() == prior_head,
            'source_replay_candidate_ancestry')
    require(command.get('status') == 'finished' and command.get('exit_code') == 0
            and command.get('source_head') == command.get('source_head_after') == prior_head
            and command.get('behavior_guard_after') is True
            and command.get('frozen_release_candidate') is True
            and command.get('provider_dispatch_authorized_in_this_invocation') is False
            and command.get('ledger_before_sha256') == command.get('ledger_after_sha256') == ledger_sha256
            and Path(command.get('cwd', '')).resolve() == root
            and '--cache-only' in command.get('argv', [])
            and str(root / 'scripts/run_production_pixiv_a2_concepts.py') in command.get('argv', []),
            'source_replay_actual_command')
    processing = manifest.get('processing', {})
    require(manifest.get('candidate_head') == prior_head and manifest.get('input_identity') == approved_identity
            and processing.get('selected_pair_count') == processing.get('judgment_count')
            and type(processing.get('judgment_count')) is int and processing['judgment_count'] > 0
            and processing.get('error_count') == processing.get('remaining_missing_pair_count') == 0,
            'source_replay_approved_inputs')
    changed = set(filter(None, operation('diff', '--name-only', '-z', prior_head, candidate).decode().split('\0')))
    projections = {'docs/state/current-phase.json', 'docs/reports/production-pixiv-a2-summary.json'}
    require(all(name in REPLAY_GATE_FILES | projections or (name.startswith('docs/') and name.endswith('.md'))
                for name in changed), 'source_replay_semantic_source_changed')
    backend = set(filter(None, operation('ls-tree', '-r', '--name-only', prior_head, '--', 'backend').decode().splitlines()))
    require(backend and backend == set(filter(None, operation('ls-tree', '-r', '--name-only', candidate, '--', 'backend').decode().splitlines())),
            'source_replay_backend_inventory')
    query_delta = verify_literal_query_delta(
        operation('show', prior_head + ':' + LITERAL_QUERY_FILE),
        operation('show', candidate + ':' + LITERAL_QUERY_FILE))
    gate_deltas = {name: verify_release_gate_source_delta(name,
        operation('show', prior_head + ':' + name), operation('show', candidate + ':' + name))
        for name in sorted(RELEASE_GATE_SOURCE_DELTAS)}
    blobs = {}
    for name in sorted(((backend - {LITERAL_QUERY_FILE}) | REPLAY_SOURCE_FILES)
                       - RELEASE_GATE_SOURCE_DELTAS.keys()):
        before = operation('rev-parse', prior_head + ':' + name).decode().strip()
        after = operation('rev-parse', candidate + ':' + name).decode().strip()
        require(before == after, 'source_replay_semantic_blob_changed')
        blobs[name] = before
    return {'schema_version': 'violet.production-pixiv-a2.source-replay-carry-forward.v1',
            'actual_source_head': prior_head, 'candidate_head': candidate,
            'unchanged_source_blobs': blobs, 'changed_gate_paths': sorted(changed),
            'exact_literal_query_source_delta': query_delta,
            'exact_release_gate_source_deltas': gate_deltas,
            'input_identity': approved_identity, 'ledger_sha256': ledger_sha256,
            'original_invocation_not_relabelled': True, 'current_full_native_readmission_required': True,
            'new_provider_calls': 0, 'additional_full_suite_invocations': 0}


def engineering_registry_bytes(previous_raw, before, after):
    """Build the complete LF registry from Git blobs, never checkout text.

    The original baseline hashes stay put. Both the previous registry and its
    per-file after-images are checked before updating the six candidate hashes.
    """
    from scripts.check_production_pixiv_a2 import require
    previous = json.loads(previous_raw)
    require('engineering_round' not in previous and 'engineering_delta' not in previous
            and previous.get('baseline_head') == BASELINE
            and previous.get('bounded_round') == BOUNDED_ROUND_AUTHORIZATION
            and set(previous['files']) == ALLOWED_FILES | BOUNDED_ROUND_FILES,
            'post_full_engineering_prior_registration')
    require(set(before) == set(after) == ENGINEERING_ROUND_FILES,
            'post_full_engineering_file_set')
    delta = {}
    for name in sorted(ENGINEERING_ROUND_FILES):
        first = hashlib.sha256(before[name]).hexdigest()
        last = hashlib.sha256(after[name]).hexdigest()
        require(first == previous['files'][name]['after_sha256'] and first != last,
                'post_full_engineering_predecessor_blob')
        delta[name] = {'before_sha256': first, 'after_sha256': last}
        previous['files'][name]['after_sha256'] = last
    previous['engineering_round'] = ENGINEERING_ROUND_AUTHORIZATION
    previous['engineering_delta'] = {
        'previous_registry_sha256': hashlib.sha256(previous_raw).hexdigest(),
        'files': delta,
    }
    return (json.dumps(previous, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def _engineering_paths(command, base, tip):
    """No additions, deletions, renames, symlinks, executable or mode changes."""
    from scripts.check_production_pixiv_a2 import require
    raw = command('diff', '--raw', '-z', '--no-renames', '--no-ext-diff', base, tip)
    records = raw.split(b'\0')
    require(records.pop() == b'' and len(records) % 2 == 0, 'post_full_engineering_diff')
    for entry in records[::2]:
        require(entry.startswith(b':100644 100644 ') and entry.endswith(b' M'),
                'post_full_engineering_file_mode')
    return {path.decode('utf-8') for path in records[1::2]}


def _verify_engineering_delta(command, candidate, raw, *, head=None):
    from scripts.check_production_pixiv_a2 import require
    previous = ENGINEERING_ROUND_AUTHORIZATION['previous_delivery_head']
    require(command('rev-list', '--parents', '-1', candidate).decode().split() == [candidate, previous],
            'post_full_engineering_parent')
    paths = _engineering_paths(command, previous, candidate)
    require(paths - ENGINEERING_PROJECTIONS == ENGINEERING_ROUND_FILES | {REGISTRY},
            'post_full_engineering_scope')
    if head is None:
        head = command('rev-parse', 'HEAD').decode().strip()
    if head != candidate:
        require(command('rev-list', '--parents', '-1', head).decode().split() == [head, candidate]
                and _engineering_paths(command, candidate, head) <= ENGINEERING_PROJECTIONS,
                'post_full_engineering_document_successor')
    prior = command('show', previous + ':' + REGISTRY)
    images = [{name: command('show', commit + ':' + name) for name in ENGINEERING_ROUND_FILES}
              for commit in (previous, candidate)]
    require(raw == engineering_registry_bytes(prior, *images),
            'post_full_engineering_exact_registration')


def r21_registry_bytes(previous_raw, before, after):
    """Extend D0's pinned registration with one exact Git-blob increment."""
    from scripts.check_production_pixiv_a2 import require
    digest = lambda data: hashlib.sha256(data).hexdigest()
    require(digest(previous_raw) == R21_PRIOR_REGISTRY_SHA256, 'post_full_r21_prior_registry')
    record = json.loads(previous_raw)
    require(set(before) == set(after) and set(before) - ENGINEERING_PROJECTIONS == R21_FILES
            and set(record['files']) == ALLOWED_FILES | BOUNDED_ROUND_FILES
            and R21_REVIEW89 not in record['files'], 'post_full_r21_file_set')
    delta = {}
    for name in sorted(before):
        first, last = digest(before[name]), digest(after[name])
        require(first != last, 'post_full_r21_unchanged_file')
        if name in R21_SOURCE_PINS:
            require((first, last) == R21_SOURCE_PINS[name], 'post_full_r21_protected_module')
        delta[name] = {'before_sha256': first, 'after_sha256': last}
        if name == R21_REVIEW89:
            require(first == R21_REVIEW89_BEFORE, 'post_full_r21_review89_preimage')
            record['files'][name] = delta[name]
        elif name in R21_FILES:
            require(record['files'][name]['after_sha256'] == first, 'post_full_r21_predecessor_blob')
            record['files'][name]['after_sha256'] = last
    record['r21_round'] = R21_ROUND_AUTHORIZATION
    record['r21_delta'] = {'previous_registry_sha256': digest(previous_raw), 'files': delta}
    return (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def _verify_r21_delta(command, candidate, raw):
    from scripts.check_production_pixiv_a2 import require
    auth = R21_ROUND_AUTHORIZATION
    d0, c0 = auth['previous_delivery_head'], auth['previous_business_head']
    prior = command('show', d0 + ':' + REGISTRY)
    _verify_engineering_delta(command, c0, prior, head=d0)
    require(command('rev-list', '--parents', '-1', candidate).decode().split() == [candidate, d0],
            'post_full_r21_parent')
    paths = _engineering_paths(command, d0, candidate)
    require(paths - ENGINEERING_PROJECTIONS == R21_FILES | {REGISTRY}, 'post_full_r21_scope')
    paths.remove(REGISTRY)
    images = [{name: command('show', commit + ':' + name) for name in paths}
              for commit in (d0, candidate)]
    require(raw == r21_registry_bytes(prior, *images), 'post_full_r21_exact_registration')

    # Only a merge of H into the fixed main base may follow the single C[/D]
    # chain. A renamed feature branch, reordered parents or different tree fail.
    head = command('rev-parse', 'HEAD').decode().strip()
    tip = head
    if command('rev-parse', '--abbrev-ref', 'HEAD').strip() == b'main':
        parents = command('rev-list', '--parents', '-1', head).decode().split()
        base = auth['accepted_mainline_base']
        require(len(parents) == 3 and parents[:2] == [head, base]
                and command('rev-parse', 'refs/remotes/origin/main').decode().strip() == head
                and command('merge-base', base, candidate).decode().strip() == base
                and command('rev-parse', head + '^{tree}') == command('rev-parse', parents[2] + '^{tree}'),
                'post_full_r21_merge')
        tip = parents[2]
    if tip != candidate:
        require(command('rev-list', '--parents', '-1', tip).decode().split() == [tip, candidate]
                and _engineering_paths(command, candidate, tip) <= ENGINEERING_PROJECTIONS,
                'post_full_r21_document_successor')
    return {'reviewed_head': tip, 'merge_head': head if head != tip else None}


def _check_r21_runtime(command, candidate, runtime_head, proof):
    """Recompute detached R from C. No local profile or fetchable R is needed."""
    import re
    from scripts.check_production_pixiv_a2 import require
    from scripts.production_pixiv_runtime_snapshot import REGISTRY as relocation, _deployment_registry, _json_bytes
    require(all(isinstance(oid, str) and re.fullmatch('[0-9a-f]{40}', oid)
                for oid in (candidate, runtime_head)) and isinstance(proof, dict)
            and set(proof) == {'git_timestamp', 'stable_fields_sha256'}
            and re.fullmatch(r'[0-9]{10} [+-][0-9]{4}', proof['git_timestamp'])
            and re.fullmatch('[0-9a-f]{64}', proof['stable_fields_sha256']), 'post_full_r21_runtime_proof')
    def oid(kind, data):
        return hashlib.sha1(f'{kind} {len(data)}\0'.encode() + data).digest()
    source = json.loads(command('show', candidate + ':' + relocation))
    moved = _deployment_registry(source, {})
    moved['candidate_profile']['stable_fields_sha256'] = proof['stable_fields_sha256']
    new = oid('blob', _json_bytes(moved))
    # Replace precisely one existing binary tree entry per level.
    for path in (relocation, 'docs/state', 'docs'):
        parent, _, name = path.rpartition('/')
        raw = command('cat-file', 'tree', candidate + (':' + parent if parent else '^{tree}'))
        marker = (b'100644 ' if path == relocation else b'40000 ') + name.encode() + b'\0'
        old = bytes.fromhex(command('rev-parse', candidate + ':' + path).decode().strip())
        require(raw.count(marker + old) == 1, 'post_full_r21_runtime_tree')
        new = oid('tree', raw.replace(marker + old, marker + new))
    identity = command('show', '-s', '--format=%cn <%ce>', candidate).rstrip(b'\n')
    stamp = identity + b' ' + proof['git_timestamp'].encode()
    commit = (b'tree ' + new.hex().encode() + b'\nparent ' + candidate.encode() + b'\nauthor ' + stamp
              + b'\ncommitter ' + stamp + b'\n\nBind fixed deployment directory for ' + candidate.encode() + b'\n')
    require(oid('commit', commit).hex() == runtime_head, 'post_full_r21_runtime_commit')


def r21_runtime_proof(root, candidate, runtime_head):
    """Record just the two variable fields of an already verified deployment."""
    from scripts.production_pixiv_runtime_snapshot import REGISTRY as relocation
    command = _registration_git(Path(root).resolve(strict=True))
    registry = json.loads(command('show', runtime_head + ':' + relocation))
    header = command('cat-file', 'commit', runtime_head).split(b'\n\n', 1)[0]
    proof = {'stable_fields_sha256': registry['candidate_profile']['stable_fields_sha256'],
             'git_timestamp': header.rsplit(b' ', 2)[-2].decode() + ' ' + header.rsplit(b' ', 1)[-1].decode()}
    _check_r21_runtime(command, candidate, runtime_head, proof)
    return proof


def verify_r21_main(root, candidate, runtime_head, proof):
    """Check merged ancestry and the witnessed R object, never authorize a merge."""
    from scripts.check_documentation_state import DocumentationStateError
    from scripts.check_production_pixiv_a2 import require
    try:
        root = Path(root).resolve(strict=True)
        command = _registration_git(root)
        _check_r21_runtime(command, candidate, runtime_head, proof)
        delta = verify_registered_delta(root, BASELINE, candidate)
        require(delta.get('merge_head') and not command('diff', '--name-only', 'HEAD')
                and not command('diff', '--cached', '--name-only', 'HEAD'),
                'post_full_r21_main_not_clean_merge')
        return delta
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        raise DocumentationStateError('pixiv_a2_r21_main_identity') from exc


def _registration_git(root):
    from scripts.trusted_git import resolve_trusted_git_executable, run_trusted_git_bytes
    git = resolve_trusted_git_executable(repo_root=root)
    def command(*args, optional=False):
        result = run_trusted_git_bytes(root, args, git=git)
        if result.returncode != 0 and not optional:
            raise ValueError('a2_post_full_git_operation:' + repr(args) + ':'
                             + result.stderr.decode('utf-8', errors='replace').strip())
        return result.stdout if result.returncode == 0 else None
    return command


def verify_registered_delta(root, baseline, candidate):
    from scripts.check_production_pixiv_a2 import require
    from scripts.trusted_git import _assert_no_alias_components
    root = Path(root).resolve(strict=True)
    command = _registration_git(root)
    require(baseline == BASELINE and candidate != baseline, 'post_full_registered_baseline')
    require(command('merge-base', baseline, candidate).decode().strip() == baseline,
            'post_full_baseline_ancestry')
    path = root / REGISTRY
    _assert_no_alias_components(path)
    raw = path.read_bytes()
    require(raw == command('show', candidate + ':' + REGISTRY), 'post_full_registry_live_binding')
    registry = json.loads(raw)
    require(registry.get('schema_version') == 'violet.production-pixiv-a2.post-full-fix.v1'
            and registry.get('baseline_head') == baseline
            and registry.get('authorization') == 'owner-20260929-section-2.2-impact-verification'
            and registry.get('scope') == REGISTRY_SCOPE, 'post_full_registry_scope')
    allowed = ALLOWED_FILES
    if 'bounded_round' in registry:
        require(registry['bounded_round'] == BOUNDED_ROUND_AUTHORIZATION,
                'post_full_bounded_round_authorization')
        predecessor = BOUNDED_ROUND_AUTHORIZATION['previous_delivery_head']
        require(command('merge-base', predecessor, candidate).decode().strip() == predecessor,
                'post_full_bounded_round_ancestry')
        allowed = allowed | BOUNDED_ROUND_FILES
    previous = ENGINEERING_ROUND_AUTHORIZATION['previous_delivery_head']
    # Legacy receipts stay verifiable on their own history. A child of the
    # December 10 delivery cannot opt out by dropping the new fields.
    ancestor = command('merge-base', previous, candidate, optional='bounded_round' not in registry)
    d0 = R21_ROUND_AUTHORIZATION['previous_delivery_head']
    current = ('r21_round' in registry or 'r21_delta' in registry
               or command('merge-base', d0, candidate, optional=True) == (d0 + '\n').encode())
    lineage = {}
    if current:
        lineage = _verify_r21_delta(command, candidate, raw)
        allowed = allowed | {R21_REVIEW89}
    elif ('engineering_round' in registry or 'engineering_delta' in registry
          or (ancestor is not None and ancestor.decode().strip() != candidate)):
        _verify_engineering_delta(command, candidate, raw)
    require(set(registry.get('files', {})) == allowed, 'post_full_registry_file_set')
    changed = set(filter(None, command('diff', '--name-only', '-z', baseline, candidate).decode().split('\0')))
    # Existing executable documentation carry-forward permits these projections;
    # every other changed runtime, module, package, test or configuration is exact.
    projections = {'docs/state/current-phase.json', 'docs/reports/production-pixiv-a2-summary.json'}
    bounded = {p for p in changed if p not in projections
               and not (p.startswith('docs/') and p.endswith('.md'))}
    require(bounded == allowed | {REGISTRY}, 'post_full_unregistered_source_delta')
    for name, evidence in registry['files'].items():
        before = command('show', baseline + ':' + name, optional=True)
        after = command('show', candidate + ':' + name)
        require(set(evidence) == {'before_sha256', 'after_sha256'}, 'post_full_delta_fields')
        digest = lambda value: hashlib.sha256(value).hexdigest() if value is not None else None
        require(digest(before) == evidence['before_sha256'] and digest(after) == evidence['after_sha256'],
                'post_full_delta_digest')
        if name == LITERAL_QUERY_FILE:
            verify_literal_query_delta(before, after)
        if current and name == R21_BUDGET:
            require(digest(after) == R21_SOURCE_PINS[name][1], 'post_full_r21_budget_pin')
        elif name in RELEASE_GATE_SOURCE_DELTAS:
            require(digest(after) == RELEASE_GATE_SOURCE_DELTAS[name]['after_sha256'],
                    'post_full_release_gate_source_delta')
        _assert_no_alias_components(root / name)
        # Working-tree CRLF conversion is permitted only when Git's normalized
        # source is still the registered candidate blob.
        require((root / name).read_bytes().replace(b'\r\n', b'\n') == after,
                'post_full_live_source_changed')
    return {'baseline_head': baseline, 'candidate_head': candidate,
            'registered_files': sorted(allowed), 'registry_sha256': hashlib.sha256(raw).hexdigest(),
            'bounded_round': registry.get('bounded_round'),
            'engineering_round': registry.get('engineering_round'),
            'engineering_delta': registry.get('engineering_delta'),
            'r21_round': registry.get('r21_round'), 'r21_delta': registry.get('r21_delta'), **lineage,
            'historical_full_results_relabelled': False}


def verify_post_full_fix(private, gate, *, candidate, root, baseline_result):
    from scripts.check_production_pixiv_a2 import (read, evidence_path, require,
                                                verify_required_test_command)
    from scripts.production_pixiv_a2_evidence import pytest_outcome
    from scripts.trusted_git import candidate_behavior_carry_forward
    baseline = baseline_result['source_head']
    delta = verify_registered_delta(root, baseline, candidate)
    require(candidate_behavior_carry_forward(root, candidate), 'post_full_current_behavior')
    receipt = read(private, gate['post_full_fix'])
    require(receipt.get('schema_version') == 'violet.production-pixiv-a2.post-full-fix-evidence.v1'
            and receipt.get('baseline_head') == baseline and receipt.get('candidate_head') == candidate
            and receipt.get('registry_sha256') == delta['registry_sha256']
            and receipt.get('additional_full_invocations') == 0
            and receipt.get('behavior_neutral_claimed') is False, 'post_full_evidence_identity')
    full_command = read(private, gate['command'])
    results = {}
    for kind in ('focused', 'postgresql', 'historical'):
        item = receipt[kind]
        cmd = read(private, item['command'])
        log_path = evidence_path(private, item['log'])
        xml_path = evidence_path(private, item['xml'])
        require(cmd.get('status') == 'finished' and cmd.get('source_head') == candidate
                and cmd.get('source_head_after') == candidate and cmd.get('behavior_guard_after') is True,
                'post_full_affected_source')
        require(datetime.fromisoformat(cmd['started_at']) > datetime.fromisoformat(full_command['finished_at']),
                'post_full_affected_time')
        require(hashlib.sha256(log_path.read_bytes()).hexdigest() == cmd['log_sha256'],
                'post_full_affected_log_digest')
        if kind != 'historical':
            verify_required_test_command(private, item, cmd, kind)
        else:
            verify_exact_historical_tests(root,cmd,xml_path)
        counts, failures = pytest_outcome(cmd, log_path.read_text(encoding='utf-8'), xml_path)
        require(not failures and counts['failed'] == counts['errors'] == 0 and counts['passed'] > 0
                and all(counts[k] == item[k] for k in ('passed', 'failed', 'skipped', 'errors')),
                'post_full_affected_result')
        if kind == 'historical':
            require(counts['passed'] == 88 and counts['skipped'] == 0, 'post_full_historical_coverage')
        results[kind] = counts
    return {**delta, 'affected_verification': results, 'additional_full_invocations': 0,
            'behavior_neutral_claimed': False, 'coverage_scope': 'registered source delta and affected verification'}


def verify_exact_historical_tests(root,command,xml_path):
    """Bind every original failure node, interpreter, cwd and actual XML case."""
    import sys
    from xml.etree import ElementTree as ET
    from scripts.check_production_pixiv_a2 import require
    root=Path(root).resolve(strict=True)
    manifest=json.loads((root/'docs/state/production-pixiv-a2-required-tests.json').read_text(encoding='utf-8'))
    expected=manifest['historical'];argv=command.get('argv',[])
    require(len(expected)==len(set(expected))==88,'post_full_historical_registration')
    require(len(argv)==len(expected)+5 and argv[1:3]==['-m','pytest']
        and argv[3:-2]==expected and argv[-2]=='-v' and argv[-1].startswith('--junitxml='),
        'post_full_historical_command')
    require(Path(argv[0]).resolve()==Path(sys.executable).resolve()
        and Path(command.get('cwd','')).resolve()==root,'post_full_historical_runtime')
    require(Path(argv[-1].split('=',1)[1]).resolve()==Path(xml_path).resolve(),
        'post_full_historical_xml')
    cases=list(ET.parse(xml_path).iter('testcase'))
    actual=[case.attrib['classname'].replace('.','/')+'.py::'+case.attrib['name'] for case in cases]
    require(len(actual)==len(set(actual))==88 and set(actual)==set(expected),
        'post_full_historical_exact_nodes')
    return {'exact_historical_nodes':88,'runtime_and_cwd_bound':True}
