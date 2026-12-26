# V.I.O.L.E.T. 当前交接

由 docs/state/current-phase.json 生成，修改状态后重新生成。

## 维护范围

- 本次维护为 PIXIV-SOURCE-FIXES。
- 状态为 SOURCE_FIXES_ONLY_A2_RELEASE_FROZEN。
- 维护分支为 codex/pixiv-source-resolution-fixes。
- PR #152 已合并，主线基准为 2b742ca3e49d4b7d361300e98e0b2d9c1a0eb63d。
- PR #153 仅供对照，取样自 43771db7379c4d96498590ad227212156808a8d9。
- 两个修复均由主线独立承接，不合入该 PR 的其余改动。

## 来源身份

- 系列描述中的 id 和 title 属于系列。
- 作品、页、集合与其他来源标识继续检查。
- 同一作品多页保持各自页序，重复页仍须一致。
- 递归查找改为迭代，继续以字典序最小成员为根。
- 分组约束、标签、排序及数据库结构不变。

## 验证范围

- 深链与不同合并顺序的定向回归见 test_phase45_sc1_source_concept_resolver.py。
- 系列、事件与混入其他作品的回归见 test_pixiv_metadata_ingestion_service.py。
- 项目负责人复审时以当前 PR 的提交、差异与实际验证记录为准。
- 本次维护未进行人工体验验收。
- 历史恢复报告只对应原候选，不能证明当前版本已上线。

## 保留与停止

- PR #153 成果去向核清前保持开放。
- 在线替换冻结，原 PR 的生产验收条件不变。
- 当前代码合并与服务部署分开。
- 不运行新 provider、LLM，不写现役库。
- 原图、人工标签、相册、确认实体保留。
- 本页不授权同步真实目录或启用自动任务。
- 既有延后事项与已解决事项保留在状态文件。
- 独立维护变更可按 PR 回退，无数据迁移。

## 下一项用户结果

恢复积压图库的增量接收，让新图可见、可查、可持续更新。
导入、补标和来源更新分开记进度，单项失败可重新处理。
优先验证常用联合标签检索体验。
新阶段需单独明确范围，本次没有启动。

## 持久参考

- [实施与恢复方案](plans/production-import-recovery.md)
- [工程与恢复报告](reports/production-import-recovery.md)
- [执行runbook](development/agent-runbook.md)
- [生产启动器](production-launcher.md)
- [阶段契约](phase-contracts.md)
- [当前主线路线](roadmap/current-mainline-roadmap.md)

前两项属于已合并的导入恢复工作。
实际服务版本、运行身份和授权在使用前另核。
