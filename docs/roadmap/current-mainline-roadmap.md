# 当前主线路线：A2 有界轮次交付

<!-- CURRENT_PHASE: PRODUCTION-PIXIV-A2 -->

本轮分支为 `codex/production-pixiv-a2`，PR [#153](https://github.com/kyloris0660/VIOLET/pull/153)。唯一当前机器状态为 `docs/state/current-phase.json`。2026-10-11 Owner任务与Lead裁决取代无限续修、旧副本续跑和全历史长期保留；总体A2目标不降低，target_met / safe_to_merge / route_approved均为false。

总体A2路线不变。PR151/A1与PR152/导入恢复已接受并合并，当前main为2b742ca3。Lead已独立核验15825角色/1929 validated raw，B21已冻结；旧f202d3d部分apply/replay断点明确放弃，下一次完整副本必须新鲜备份重新绑定。

当前唯一轮次是2026-10-11清理、现有执行规则、#117/#118以及受影响focused/真实隔离PG/API。新增provider为零，四小时硬停止；完成单业务冻结、至多一必要文档投影和一个<=100 MB ZIP后停止。正式验证最多一次集中既定范围修正；新范围问题、第二次失败或安全边界不明只记录并交付。新评论不自动扩展任务。

冻结业务候选8a717bd的正式focused 16通过、真实PG/API 37通过1失败；没有skip/error/warning。额外相册来源文本一致性差异交Lead裁决，未降低断言或开启范围外修复。已确认数百GB验证集合已删除，旧混合原始输入分类仍部分待裁决。完成一次文档投影、单包交付及当轮资源清理后停止；完整副本、质量、恢复、真实Edge/240、正常EXE和生产18门只在下一轮明确授权后实际执行。旧实际成功与历史失败分别按原HEAD/命令保留；三个A2标志继续false。

规则和资源寿命见现有AGENTS/runbook及A2计划。正式资产和真实唯一输入按实际消费者保留，纯验证、运输、失败包及临时库在证据收录后清除；已接收旧包本地副本不长期留存。默认新临时峰值20 GB，未来最多单copy加必要oracle，标准压缩和一次流式核验。

历史原件按已接收包 `VIOLET-A2-阶段复审-20261005.zip` 引用：70,401,914字节，SHA256 `bec16dc227ecb9b164a568f1e39d8345b8a564ef34917fa589b85e0a05375867`。成员 `阶段结果.md`、`空间占用与待清理清单.md`、`manifest.json` 和 `evidence.tar.xz` 对应其实际旧HEAD；本轮保留成员索引，已删除旧本机ZIP，不递归再嵌入。旧1247/142/88与全套例外仍只属于其真实原命令，不转记当前全套通过。历史源码和各次失败、账本事实还可按交付HEAD `afc8c537150b42b6656e67f0dbc65d9c32a72f67` 的同路径Git对象查阅。
