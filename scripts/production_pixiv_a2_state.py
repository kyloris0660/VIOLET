"""A2 state projection; earlier phase evidence remains historical."""
import json
from pathlib import Path

PHASE = 'PRODUCTION-PIXIV-A2'
BASE = '2b742ca3e49d4b7d361300e98e0b2d9c1a0eb63d'


def validate(state, root):
    from scripts.check_documentation_state import DocumentationStateError, PUBLIC_FORBIDDEN

    def require(ok, reason):
        if not ok:
            raise DocumentationStateError('pixiv_a2_' + reason)

    require(state.get('schema_version') == 'violet.current-phase.v2', 'schema')
    require(state.get('branch') == 'codex/production-pixiv-a2', 'branch')
    require(state.get('accepted_mainline_base') == BASE, 'base')
    require(state.get('planning_approved') is True, 'authorization')
    require(state.get('llm_budget_usd') in (10, 30), 'budget')
    if state.get('llm_budget_usd') == 30:
        require(state.get('budget_authorization') == {
            'source': '43-CODEX-A2-QUALITY-CLOSEOUT.zh-CN.md',
            'previous_cap_usd': 10, 'cumulative_cap_usd': 30}, 'budget_authorization')
    require(state.get('safe_to_merge') is False and state.get('route_approved') is False, 'owner_boundary')
    require(state.get('next_phase_started') is False, 'no_a3')
    for key in ('merge', 'push_main', 'additional_reviewer', 'original_file_mutation', 'confirmed_entity_write'):
        require(state['authorities'].get(key) is False, 'forbidden_' + key)
    historical_authorities = {
        'production':True,'additive_migration':True,'metadata_only_provider':False,
        'bounded_llm_adjudication':True,'pixiv_apply':True,'merge':False,'push_main':False,
        'additional_reviewer':False,'original_file_mutation':False,'confirmed_entity_write':False}
    round_state = state.get('execution_round')
    require(isinstance(round_state, dict) and bool(round_state), 'round_authorization')
    expected_authorities = historical_authorities
    if round_state:
        expected_authorities = {**historical_authorities, 'additive_migration': False,
                                'bounded_llm_adjudication': False, 'pixiv_apply': False}
        from scripts.production_pixiv_a2_post_full_fix import BOUNDED_ROUND_AUTHORIZATION
        require(all(round_state.get(k) == BOUNDED_ROUND_AUTHORIZATION[k]
                    for k in ('owner_task', 'owner_task_sha256')), 'round_authorization')
        require(round_state.get('temporary_peak_limit_bytes') == 20_000_000_000, 'round_space_limit')
        require(round_state.get('unattended_limit_seconds') == 21_600
                and round_state.get('closeout_reserve_seconds') == 1_800, 'round_time_limit')
        require(type(round_state.get('provider_calls')) is int and round_state['provider_calls'] == 0
                and round_state.get('deadline_expired_no_new_business_execution') is True
                and round_state.get('copy_acceptance_passed') is False, 'round_acceptance_boundary')
        require(round_state.get('old_partial_copy') == 'abandoned_fresh_backup_required'
                and round_state.get('isolated_copy_authorized') is True
                and round_state.get('native_candidate_profile_authorized') is True
                and round_state.get('production_apply_authorized') is False
                and round_state.get('new_media_inventory_readonly') is True, 'round_copy_boundary')
        remote = round_state.get('remote_checks', {})
        require(set(remote) == {'opening', 'delivery', 'polling'}
                and remote['opening'] == 1 and type(remote['delivery']) is int
                and remote['delivery'] in (0, 1) and remote['polling'] is False, 'round_remote_boundary')
        require(round_state.get('started_at_utc') == '2026-12-10T12:38:56Z'
                and round_state.get('deadline_utc') == '2026-12-10T18:38:56Z', 'round_deadline_not_reset')
        require(round_state.get('environment_correction_allowance') == 1
                and type(round_state.get('environment_corrections_used')) is int
                and round_state['environment_corrections_used'] in (0, 1), 'round_environment_boundary')
        require(round_state.get('formal_correction_allowance') == 1
                and type(round_state.get('formal_corrections_used')) is int
                and round_state['formal_corrections_used'] in (0, 1)
                and round_state.get('stop_after_delivery') is True, 'round_stop_boundary')
    require(state['authorities'] == expected_authorities, 'authority_map')
    from scripts.production_pixiv_a2_post_full_fix import ENGINEERING_ROUND_AUTHORIZATION
    # execution_round is the expired December 10 grant. It cannot authorize a
    # new result. Only the separate, immutable owner instructions describe P1.
    require(json.dumps(state.get('engineering_round'), sort_keys=True) ==
            json.dumps(ENGINEERING_ROUND_AUTHORIZATION, sort_keys=True), 'engineering_round')
    require(state.get('phase_id') == PHASE and state.get('pr_number') == 153
            and state.get('llm_budget_usd') == 30 and type(state.get('target_met')) is bool,
            'engineering_identity')
    progress = state.get('engineering_progress', {})
    require(isinstance(progress, dict) and set(progress) == {
        'stage', 'environment_corrections_used', 'formal_corrections_used', 'live_recheck_available'},
        'engineering_progress')
    require(type(progress['environment_corrections_used']) is int
            and progress['environment_corrections_used'] == 1
            and type(progress['formal_corrections_used']) is int
            and progress['formal_corrections_used'] in (0, 1), 'correction_caps')
    from scripts.production_pixiv_a2_post_full_fix import R21_ROUND_AUTHORIZATION
    require(progress['stage'] == 'stopped' and progress['live_recheck_available'] is False
            and progress['formal_corrections_used'] == 0, 'engineering_round_closed')
    require(json.dumps(state.get('r21_round'), sort_keys=True) ==
            json.dumps(R21_ROUND_AUTHORIZATION, sort_keys=True), 'r21_round')
    progress = state.get('r21_progress')
    counters = {'candidate_replacements', 'environment_corrections', 'local_fixes'}
    require(isinstance(progress, dict) and set(progress) == counters | {'stage', 'live_recheck_available'}
            and all(type(progress[k]) is int and progress[k] >= 0 for k in counters)
            and progress['candidate_replacements'] <= 1, 'r21_progress')
    live = progress['stage'] == 'live'
    require(progress['stage'] in ('preparing', 'live', 'stopped', 'retired')
            and progress['live_recheck_available'] is live and live is state['target_met']
            and (progress['stage'] == 'retired') == ('evidence_lifecycle' in state),
            'round_acceptance_boundary')
    require(state.get('manual_acceptance_status') == 'pending_project_lead_review', 'lead_boundary')
    require(not any(p.search(json.dumps(state, ensure_ascii=False)) for p in PUBLIC_FORBIDDEN), 'redaction')
    for link in state['durable_links']:
        path = Path(link['path'])
        require(not path.is_absolute() and '..' not in path.parts and (root / path).is_file(), 'link')
    if not live:
        if 'evidence_lifecycle' in state:
            validate_delivery_state(state, root)
        return
    if live:
        from scripts.check_production_pixiv_a2 import check_public_result,derive_result
        from scripts.trusted_git import candidate_behavior_carry_forward
        require(state.get('result_path')=='docs/reports/production-pixiv-a2-summary.json','result_location')
        path=(root/state['result_path']).resolve(strict=True)
        require(path.is_relative_to(root.resolve()) and path.is_file(),'result_location')
        result=json.loads(path.read_text(encoding='utf-8'))
        check_public_result(result,root=root)
        require(result['candidate_head']==state.get('candidate_head'),'result_candidate')
        require(candidate_behavior_carry_forward(root,result['candidate_head']),'result_current_behavior')
        try:
            private=(root/'.local_manifests/pixiv-a2').resolve(strict=True)
            require(private.is_relative_to(root.resolve()) and private.is_dir(),'result_evidence_location')
            derived=derive_result(private,root)
        except Exception as error:
            raise DocumentationStateError('pixiv_a2_result_private_contract') from error
        require(derived==result,'result_private_contract_mismatch')


def render(state):
    grant = state['r21_round']
    progress = state['r21_progress']
    stage = {'preparing': '准备唯一候选，尚无现场验收结论', 'live': '现场原件仍在，须执行完整复验',
             'stopped': '本轮停止，未取得正式通过结果', 'retired': '交付时已核验，私证已退役，等待复审'}[progress['stage']]
    candidate = state.get('candidate_head') or '由冻结后的实际提交和命令收据绑定'
    lines = [
        '# 当前交接', '', '<!-- GENERATED: docs/state/current-phase.json -->', '',
        '当前状态以 docs/state/current-phase.json 为准。', '',
        f"- 阶段 `{PHASE}`，分支 `{state['branch']}`，PR #{state['pr_number']}。",
        f"- 已接受并合并基线：PR #152 / `{BASE}`。",
        f"- 业务候选 `{candidate}`。",
        f"- 生产代码 `{state['production_candidate_head']}`。",
        f"- 当前状态 `{state['current_status']}`，{stage}。",
        f"- 活动 target_met={str(state['target_met']).lower()}，safe_to_merge=false，route_approved=false。",
        f"- 负责人接受状态为 `{state['manual_acceptance_status']}`，自动验收和所有者使用体验分别记录。",
        '', '## 已核实的进度', '']
    lines.extend('- ' + fact for fact in state['completed_checkpoints'])
    lines += [
        '', '## 当前断点', '',
        state['active_blocker'] or '没有已知的工程阻断，仍需负责人复审。', '',
        state['next_required_checkpoint'], '',
        '## 本轮操作范围', '',
        f"- 任务为 {grant['owner_task']}，所有者选择 P1，编号 `{grant['round_id']}`。",
        f"- UTC 从 {grant['started_at_utc']} 到 {grant['deadline_utc']}，不得续期。",
        f"- {grant['advancement_cutoff_utc']} 起只做恢复、保护、核对与交付。",
        '- 最多一个业务候选、一份完整副本与一个必要的对照库。临时峰值上限 20 GB。',
        '- 正式回归和证据预验完成之前至多替换一次未发布候选。完成预验后不得改变行为。',
        '- 固定 T0 的 Media、作品和页码范围。后续增量单列，本轮不导入。',
        '- metadata仅回放，不发起真实请求，不新增模型调用。历史累计费用上限 USD 30。',
        '- 不修改人工标签、相册、确认Entity或原文件。保留缩略图和来源队列。',
        '- 未过工程、恢复及 GitHub 强制门时不合并、不推main。任何情况都禁止直接推送主线。',
        '- 所有者另授 M1。只有独立复核最终提交通过，才可通过 GitHub 合并 #153 一次并核实远端。',
        '- 不触发额外审查，不自动处理新评论。A3 未启动。', '',
        '## 晋级判据', '',
        '- 历史两次完整测试只证明原执行时点。保留原始失败、例外及固定改名。',
        '- 当前提交须独立完成 35 组聚焦测试、3 组 PostgreSQL 测试和 88 个精确节点。',
        '- 逐项复算当前语义输入、缓存原答、来源和预算，不继承上轮中断状态。',
        '- 在新鲜副本完成 13 门，另用稳定旧代码证明可以恢复原活动投影。',
        '- 生产前再核原库、用户保护、时间余量和独立恢复能力。长计算期间旧服务保持可用。',
        '- 仅在全部前置成立时允许一次受控切换和固定 T0 自有投影提交。',
        '- 正常生产入口、实际查询、系统 Edge、质量和性能均须独立验收。',
        '- 原库提交后遇失败，只按演练方式回退一次并复核实际持久状态。', '',
        '## 证据与交付', '',
        '- 现场契约 production_pixiv_a2_v1 必须读取真实原件与实时生产数据。',
        '- 退役后的交付记录只证明原时点。历史接受另需独立的负责人锚点。',
        '- 维护所需原件与临时验证件分列。已被拒绝的清理对象不重试。',
        '- 提交一个不超过 100,000,000 字节的待审包、中文报告和包外收据后停止。',
        '', '## 持久入口', '']
    lines.extend(f"- [{link['label']}](../{link['path']})" for link in state['durable_links'])
    return '\n'.join(lines) + '\n'


# A receipt can preserve an observation. It cannot authorize or replace a live check.
_DELIVERY_SUMMARY = 'docs/reports/production-pixiv-a2-summary.json'
_DELIVERY_STATUS = 'engineering_verified_at_delivery_pending_lead'
_DELIVERY_GATES = (
    'backup', 'restore', 'plan', 'copy_apply', 'copy_replay', 'copy_rollback',
    'copy_repeated_rollback', 'copy_reapply', 'preservation', 'source_batch',
    'quality', 'edge', 'workload', 'old_recovery', 'validation', 'native',
    'production', 'phase_contract',
)
# Only a later independently accepted baseline can supply this pin. Never use
# HEAD, user-supplied JSON, an environment variable or the ZIP as an authority.
_ACCEPTED_DELIVERY_BASE = None


def _delivery_require(condition, reason):
    if not condition:
        raise ValueError('pixiv_a2_delivery_' + reason)


def _delivery_digest(value):
    import hashlib
    raw = value if isinstance(value, bytes) else json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _delivery_file(root, name):
    from scripts.trusted_git import validate_git_path, _assert_no_alias_components
    from scripts.check_production_pixiv_a2 import evidence_path
    validate_git_path(name)
    _delivery_require(':' not in name, 'path')
    _assert_no_alias_components(root / name)
    return evidence_path(root, name).read_bytes()


def _delivery_identity(root, summary, runtime):
    import re
    from scripts.check_production_pixiv_a2 import check_public_result
    from scripts.production_pixiv_a2_post_full_fix import R21_ROUND_AUTHORIZATION
    check_public_result(summary, root=root)
    approved = json.loads(_delivery_file(root, 'docs/state/production-pixiv-a2-approved-run.json'))
    frozen = json.loads(_delivery_file(root, 'docs/state/production-pixiv-a2-approved-projection.json'))
    projected = frozen['projection']
    _delivery_require(re.fullmatch('[a-f0-9]{40}', runtime) and runtime != summary['candidate_head']
                      and approved['semantic_input_identity'] == frozen['semantic_input_identity']
                      and approved['run']['run_key'] == projected['run_key']
                      and approved['run']['result_fingerprint'] == projected['product_fingerprint'], 'identity')
    return {'candidate_head': summary['candidate_head'], 'runtime_head': runtime,
            'grant_sha256': _delivery_digest(R21_ROUND_AUTHORIZATION),
            'scope': approved['scope_fingerprint'], 'selection': approved['selection_fingerprint'],
            'inputs': approved['semantic_input_identity'], 'run': approved['run'],
            'projection': projected, 'contract_id': summary['contract_id']}


def _delivery_index(private, gates, candidate, originals):
    """Check field comparisons offline. With originals, recompute from actual private JSON."""
    import re
    from scripts.trusted_git import validate_git_path
    _delivery_require(set(gates) == set(_DELIVERY_GATES), 'gates')
    index = {}
    for name in _DELIVERY_GATES:
        gate = gates[name]
        _delivery_require(set(gate) == {'command', 'checks'} and gate['checks'], 'gate_fields')
        files = {}
        def document(path):
            validate_git_path(path)
            _delivery_require(':' not in path, 'path')
            if originals and path not in files:
                raw = _delivery_file(private, path)
                files[path] = json.loads(raw)
                index[path] = _delivery_digest(raw)
            return files.get(path)
        command = document(gate['command'])
        if originals:
            _delivery_require(command['source_head'] == candidate and command['status'] == 'finished'
                              and type(command['exit_code']) is int and command['exit_code'] == 0
                              and isinstance(command['argv'], list) and command['argv'], 'command')
        for path, keys, expected, observed in gate['checks']:
            _delivery_require(isinstance(keys, list) and keys and expected == observed
                              and re.fullmatch('[0-9a-f]{64}', expected), 'field')
            value = document(path)
            if originals:
                for key in keys:
                    value = value[key]
                _delivery_require(_delivery_digest(value) == expected, 'observation')
    return index


def build_delivery_record(root, gates, *, failures, exceptions, retire):
    """After phase-contract success only. Gate checks are (P-relative path, key list, expected)."""
    from datetime import datetime, timezone
    from scripts.check_production_pixiv_a2 import derive_result
    from scripts.production_pixiv_a2_evidence import launcher_runtime_context
    private = root / '.local_manifests/pixiv-a2'
    raw = _delivery_file(root, _DELIVERY_SUMMARY)
    result = derive_result(private, root)
    _delivery_require(_delivery_digest(result) == _delivery_digest(json.loads(raw)), 'live_mismatch')
    candidate = result['candidate_head']
    manifest = json.loads(_delivery_file(private, 'a2-final-evidence-private.json'))
    _delivery_require(manifest['candidate_head'] == candidate, 'manifest')
    launch = json.loads(_delivery_file(private, manifest['launcher']))
    runtime = launcher_runtime_context(launch, root, candidate)['runtime_head']
    compact = {}
    _delivery_require(set(gates) == set(_DELIVERY_GATES), 'gates')
    for name, gate in gates.items():
        _delivery_require(gate['checks'], 'gate_fields')
        checks = []
        for path, keys, expected in gate['checks']:
            value = json.loads(_delivery_file(private, path))
            for key in keys:
                value = value[key]
            checks.append([path, keys, _delivery_digest(expected), _delivery_digest(value)])
        compact[name] = {'command': gate['command'], 'checks': checks}
    compact['production']['checks'].extend([
        ['a2-final-evidence-private.json', ['candidate_head'], _delivery_digest(candidate), _delivery_digest(manifest['candidate_head'])],
        [manifest['launcher'], ['fixed_runtime_binding', 'deployment_head'], _delivery_digest(runtime),
         _delivery_digest(launch['fixed_runtime_binding']['deployment_head'])]])
    record = {'schema': 'violet.a2.delivery.v1', 'verified_at': datetime.now(timezone.utc).isoformat(),
              'identity': _delivery_identity(root, result, runtime), 'summary_sha256': _delivery_digest(raw),
              'gates': compact, 'artifacts': _delivery_index(private, compact, candidate, True),
              'failures': failures, 'exceptions': exceptions, 'retire': sorted(retire)}
    record['sha256'] = _delivery_digest(record)
    verify_delivery_record(root, record, originals=True)
    return record


def verify_delivery_record(root, record, *, originals=False):
    """Offline consistency is not evidence of present service health or Lead acceptance."""
    import re
    from datetime import datetime, timedelta
    from scripts.trusted_git import validate_git_path
    fields = {'schema', 'verified_at', 'identity', 'summary_sha256', 'gates', 'artifacts',
              'failures', 'exceptions', 'retire'}
    _delivery_require(set(record) == fields | {'sha256'} and record['schema'] == 'violet.a2.delivery.v1'
                      and _delivery_digest({k: record[k] for k in fields}) == record['sha256'], 'digest')
    _delivery_require(datetime.fromisoformat(record['verified_at']).utcoffset() == timedelta(0)
                      and all(isinstance(record[k], list) for k in ('failures', 'exceptions', 'retire'))
                      and record['retire'] and record['retire'] == sorted(set(record['retire'])), 'metadata')
    raw = _delivery_file(root, _DELIVERY_SUMMARY)
    identity = _delivery_identity(root, json.loads(raw), record['identity']['runtime_head'])
    _delivery_require(record['summary_sha256'] == _delivery_digest(raw)
                      and _delivery_digest(identity) == _delivery_digest(record['identity']), 'summary')
    gates = record['gates']
    index = _delivery_index(root / '.local_manifests/pixiv-a2', gates, identity['candidate_head'], originals)
    names = {g['command'] for g in gates.values()} | {c[0] for g in gates.values() for c in g['checks']}
    _delivery_require(names == set(record['artifacts']) and all(
        re.fullmatch('[0-9a-f]{64}', d) for d in record['artifacts'].values())
        and (not originals or index == record['artifacts']), 'artifacts')
    for path in record['retire']:
        validate_git_path(path)
        _delivery_require(':' not in path, 'retirement')
        if originals:
            from scripts.trusted_git import _assert_no_alias_components
            _assert_no_alias_components(root / '.local_manifests/pixiv-a2' / path)
    return identity


def retirement_projection(root, record):
    """Run after retirement. Include the private record only in the review package."""
    identity = verify_delivery_record(root, record)
    _retirement_complete(root, record)
    data = {'status': _DELIVERY_STATUS, 'live_recheck_available': False, 'verified_at': record['verified_at'],
            'identity_sha256': _delivery_digest(identity), 'record_sha256': record['sha256'],
            'summary_sha256': record['summary_sha256'], 'retired_count': len(record['retire']),
            'retired_sha256': _delivery_digest(record['retire']),
            'gates': {k: _delivery_digest(v) for k, v in record['gates'].items()}}
    return {**data, 'sha256': _delivery_digest(data)}


def validate_delivery_state(state, root):
    """Check the pending projection without requiring local files on a clean checkout."""
    import re
    from datetime import datetime, timedelta
    from scripts.check_documentation_state import DocumentationStateError
    try:
        life = dict(state['evidence_lifecycle'])
        digest = life.pop('sha256')
        _delivery_require(set(life) == {'status', 'live_recheck_available', 'verified_at', 'identity_sha256',
                         'record_sha256', 'summary_sha256', 'retired_count', 'retired_sha256', 'gates'}
                         and _delivery_digest(life) == digest and set(life['gates']) == set(_DELIVERY_GATES)
                         and type(life['retired_count']) is int and life['retired_count'] > 0
                         and datetime.fromisoformat(life['verified_at']).utcoffset() == timedelta(0)
                         and all(re.fullmatch('[a-f0-9]{64}', v) for v in [
                             *life['gates'].values(), life['record_sha256'], life['retired_sha256']]), 'receipt')
        _delivery_require(life['status'] == state['current_status'] == _DELIVERY_STATUS
                          and life['live_recheck_available'] is state['r21_progress']['live_recheck_available'] is False
                          and state['r21_progress']['stage'] == 'retired'
                          and state['manual_acceptance_status'] == 'pending_project_lead_review'
                          and state['target_met'] is False, 'status')
        raw = _delivery_file(root, _DELIVERY_SUMMARY)
        identity = _delivery_identity(root, json.loads(raw), state['production_candidate_head'])
        # The official Windows writer emits CRLF. A clean Git checkout may
        # materialize its LF blob. Reconstruct only that exact byte sequence
        # for the retired observation; live evidence still requires raw bytes.
        if b'\r' not in raw and life['summary_sha256'] != _delivery_digest(raw):
            raw = raw.replace(b'\n', b'\r\n')
        _delivery_require(state['candidate_head'] == identity['candidate_head']
                          and life['identity_sha256'] == _delivery_digest(identity)
                          and life['summary_sha256'] == _delivery_digest(raw), 'candidate')
    except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError) as exc:
        raise DocumentationStateError('pixiv_a2_delivery_invalid') from exc


def _retirement_complete(root, record):
    import stat
    for name in record['retire']:
        path = root
        for part in ('.local_manifests', 'pixiv-a2', *name.split('/')):
            path = path / part
            try:
                meta = path.lstat()
            except FileNotFoundError:
                break
            _delivery_require(not stat.S_ISLNK(meta.st_mode)
                              and not getattr(meta, 'st_file_attributes', 0) & 0x400, 'alias')
        else:
            raise ValueError('pixiv_a2_delivery_not_retired')


def verify_accepted_history(root, record, *, archive, receipt, expected_identity):
    """Future historical observation only. The external receipt binds actual retirement."""
    from scripts.check_documentation_state import _trusted_git_value
    import hashlib
    base = _ACCEPTED_DELIVERY_BASE
    _delivery_require(base and base not in (record['identity']['candidate_head'],
                                           record['identity']['runtime_head']), 'unaccepted')
    anchor = json.loads(_trusted_git_value(root, 'show', base + ':docs/state/production-pixiv-a2-accepted.json'))
    identity = verify_delivery_record(root, record)
    _delivery_require(receipt.get('retirement') == retirement_projection(root, record), 'history')
    _delivery_require(_delivery_digest(identity) == _delivery_digest(expected_identity)
                      and receipt['retired'] == record['retire']
                      and receipt['record_sha256'] == record['sha256']
                      and receipt['live_recheck_available'] is False, 'history')
    with Path(archive).open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    _delivery_require(receipt['archive_sha256'] == digest and anchor == {
        'project_lead_acceptance': 'accepted', 'archive_sha256': digest,
        'record_sha256': record['sha256'], 'receipt_sha256': _delivery_digest(receipt)}, 'anchor')
    return {'historical_observation': identity, 'live_recheck_available': False}
