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
        require(round_state.get('provider_calls') == 0 and state.get('target_met') is False, 'round_acceptance_boundary')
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
    require(not any(p.search(json.dumps(state, ensure_ascii=False)) for p in PUBLIC_FORBIDDEN), 'redaction')
    for link in state['durable_links']:
        path = Path(link['path'])
        require(not path.is_absolute() and '..' not in path.parts and (root / path).is_file(), 'link')
    if state.get('target_met'):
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
    if state.get('execution_round'):
        round_state = state['execution_round']
        lines = ['# 当前交接', '', '<!-- GENERATED: docs/state/current-phase.json -->', '',
                 '当前状态以 docs/state/current-phase.json 为准。', '',
                 f"- 阶段：`{PHASE}`；状态：`{state['current_status']}`。",
                 f"- 分支：`{state['branch']}`；PR：`{state.get('pr_number')}`。",
                 f"- 业务候选：`{state['candidate_head']}`；A2三个标志均为false。",
                 f"- 本轮授权：{round_state['owner_task']}。",
                 '- 本轮处理相册分页、登记原字节、#120 幂等事务、T2 只读盘点和存量分类。通过正式测试及原生准入后才验收新鲜副本。', '',
                 '## 本轮事实', '']
        lines += ['- ' + item for item in state['completed_checkpoints']]
        lines += ['', '## 当前阻断与停止点', '', state['active_blocker'], '',
                  f"下一检查点：{state['next_required_checkpoint']}", '',
                  '- 旧部分副本已放弃；本轮仅允许当前候选的一次新鲜隔离副本，不继承旧续跑断点。',
                  '- 正式focused/PG/API与原生准入通过，且剩余时间和20GB峰值满足时才启动完整副本；否则交付确切下一命令。',
                  '- 不跑完整non-E2E、不调用provider、不启动新增媒体写入、不apply或切换原生产。',
                  '- 不merge/main/force/reviewer/resolve/A3；开工与交付各一次远端核对。',
                  '- 本轮上限六小时，保留三十分钟交付。环境和正式业务验证各有一次修正额度，第二次正式失败或新类别问题即停止该链。',
                  '- 临时峰值20,000,000,000字节；一个≤100,000,000字节待审ZIP；当轮临时材料用后清理。',
                  '- 历史结果按已核验包SHA和精确成员引用，不转记为本候选完整验收。', '',
                  '## 保护与证据', '',
                  '- 正式原图、缩略图、人工标签、相册和确认Entity仍属保护集合。',
                  '- 生产profile/anchor/稳定运行目录、源码/Git/环境和凭据保留。',
                  '- 固定T0、实际metadata、模型原答、唯一裁决缓存与费用/尝试账本按真实消费者保留。',
                  '- 验证投影、运输编码、重复归档和临时恢复库不得归类为永久文档或运行输入。',
                  '- NTFS逻辑量、实际分配和压缩字节分列；硬链接去重，重解析点不跟随。',
                  '- 数据库只通过引用标识符的数据库级删除；共享WAL和物理集群不清理。',
                  '- 本轮仅向新建隔离fixture及通过准入的一次副本写入；本轮临时库与输出用后删除。',
                  '- A2三个标志与cleanup/album_search/public_redaction/native_admission/copy_acceptance/new_media_inventory分别记录。',
                  '- 自动化验证、Lead复审及Owner实际接受分别记账。', '',
                  '## 下轮准备边界', '',
                  '- 本轮最终候选先交Lead复审，下一轮范围由Owner与Lead明确。',
                  '- 已核验的角色来源事实不回退为9543条待授权。',
                  '- 未改变的语义来源只按既有可执行续接合同引用。',
                  '- 新候选的完整副本、实际质量、恢复、Edge与性能须重新实际执行。',
                  '- 生产推进还须另行明确执行窗口和正常EXE/18项契约。',
                  '- 本轮最多一个完整副本与一个确需oracle，使用后清理；原生产正常入口验收等待另行批准。',
                  '- 新评论只列入待裁决清单，不自动成为本轮修复范围。', '', '## 持久入口', '']
        lines += [f"- [{link['label']}](../{link['path']})" for link in state['durable_links']]
        return '\n'.join(lines) + '\n'
    lines = ['# 当前交接', '', '<!-- GENERATED: docs/state/current-phase.json -->', '',
             '当前状态以 docs/state/current-phase.json 为准。', '',
             f"- 阶段：`{PHASE}`；状态：`{state['current_status']}`。",
             f"- 分支：`{state['branch']}`；PR：`{state.get('pr_number')}`。",
             f'- 已接受并合并基线：PR #152 / `{BASE}`。',
             f"- 工程目标完成：`{state['target_met']}`；负责人接受：`{state['manual_acceptance_status']}`。",
             f"- 新LLM调用累计上限USD {state['llm_budget_usd']}；既有消费不清零，原图不下载、不上传。", '', '## 已完成检查点', '']
    lines += ['- ' + item for item in state['completed_checkpoints']]
    lines += ['', '## 后续执行', '',
              '1. 固定T0、兼容输入和累计所有权。',
              '2. metadata仅回放、缓存复用和完整概念裁决；真实dispatch保持禁止。',
              '3. 全量原生产落地、搜索/详情、质量与恢复验收。', '',
              '## 范围和复用', '',
              '- T0固定Media/work/page对应关系，T0后新增单独记账。',
              '- 单先验不自动等同可信绑定；冲突有明确归宿。',
              '- 真实metadata、保存payload和兼容judgments优先复用。',
              '- 作者稳定ID保留，角色/作品所需context保留。', '',
              '## 验证', '',
              '- focused与隔离PostgreSQL覆盖实际变化。',
              '- 保留历史首次完整non-E2E；2026-09-29授权冻结后新增一次，绑定实际节点与原始日志。',
              '- 备份恢复、原子replacement、owned rollback及分批等价。',
              '- 真实搜索/详情和正常launcher，记录当前全量性能。',
              '- 工程完成由A2可执行结果契约检查。', '',
              '## 操作边界', '',
              '- 原生产在长时间回放和计算期间继续可用。',
              '- 不重复导入、分类、WD标签和本地化基础工作。',
              '- 不修改人工标签、相册、确认Entity或原文件。',
              '- 不合并、不推main、不触发额外reviewer、不进入A3。',
              '- 自动验证、负责人接受及产品用户体验分别记账。', '',
              f"下一检查点：{state['next_required_checkpoint']}", '', '## 持久入口', '']
    lines += [f"- [{link['label']}](../{link['path']})" for link in state['durable_links']]
    return '\n'.join(lines) + '\n'
