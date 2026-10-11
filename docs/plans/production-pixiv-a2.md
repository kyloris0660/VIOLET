# A2 当前轮次：清理与 #117/#118 有界修复

本轮分支为 `codex/production-pixiv-a2`，PR [#153](https://github.com/kyloris0660/VIOLET/pull/153)。唯一当前机器状态为 `docs/state/current-phase.json`。2026-10-11 Owner任务与Lead裁决取代无限续修、旧副本续跑和全历史长期保留；总体A2目标不降低，target_met / safe_to_merge / route_approved均为false。

本轮开始按2026-10-11 13:00 UTC保守计时，17:00 UTC硬停止，不通过续跑或子任务重置。目标是实际清理、现有规则、两项修复、affected focused和真实隔离PG/API、一次feature交付及一个<=100,000,000字节ZIP，随后等待Lead。允许一次限额内集中正式修正；第二次失败、新范围问题或不能确认的生产安全边界即停止修复并交付。

允许精确证明后的项目纯验证路径和历史临时库删除、已确认旧44db0da必要安全恢复、只读生产健康/身份/保护表对比，以及本轮新建小型fixture。禁止完整语义/角色/配对/图重算、完整副本、完整non-E2E、生产apply/候选切换、provider、schema扩展、merge/main/force/reviewer/resolve/A3/移动端。新评论只记录给Lead。

清理先核对真实用途、消费者、当前存在、进程/会话、硬链接和重解析点。使用逐路径/DB允许清单；不按模糊关键词删除、不跟随junction/symlink、不截断硬链接、不删除PG base/WAL物理路径。正式原图/缩略图、人工标签/相册/Entity、生产配置/anchor/稳定目录、源码/Git/环境/凭据以及唯一真实原始输入保留。旧f202d3d部分apply/replay断点明确放弃，下轮只能按最终候选使用新鲜原生产只读备份重新绑定。

每轮开工、交付各一次远端集中核对，无具体变化不得轮询。临时峰值默认20,000,000,000字节，含测试媒体、dump、归档、解包、临时DB；超过前须带峰值与替代方案停止。历史存量可先清理，新材料不得扩张。未来全量验收同时最多一完整副本和一必要oracle，用后删除；本轮不创建。用标准压缩、一次流式核验；确需解包最多一份并用后删除。当轮必要证据入包后删除临时库/输出；下一轮启动清掉已上传并接收的前轮本机材料。稳态只留简明文档、一个待审小ZIP及逐路径列明真实消费者的唯一资产。

#117仅把album_contents纳入既有DB来源epoch与两条失效路径，保留其他缓存合同；不用手工清Redis/短TTL替代修复。真实相册URL覆盖缓存命中、来源更新、正式来源rollback、失效故障与无Redis。#118使公开apply、production replacement和独立rollback在guard读写前共用74125152事务锁，并populate_existing/行锁刷新run；锁留到调用者commit/rollback，不增加schema。两个真实PG连接受控交错，保存旧guard误用反例及等待后拒绝证据，并复核幂等、事务失败、外部支持和ownership控制。

独立来源复审已接受15825角色、1929份validated raw；不得重新描述为9543来源待授权。原语义资格、cannot-link、阈值、固定分母、两条身份资格暂停、原失败/费用与logical attempt寿命不变；新增provider为零。未改变的原始来源可按既有可执行合同引用，当前完整副本/质量/恢复/Edge/240与正常EXE/18门仍需下一轮实际执行。

业务候选冻结于8a717bd86ae9ffea199e95e3c2d78dc576bb3e2c。正式focused 16通过，真实PG/API 37通过、1失败，无skip/error/warning。相册apply_search_criteria仍为旧标签过滤，普通搜索使用来源检索；无Redis时MoonGarden相册为空而普通搜索返回{1,2}。严格一致性断言保留为待Lead裁决反例，没有扩展搜索实现、降低或跳过预期；正式修正额度使用0次。机制通过与完整接口未通过分别记账。完成一次必要文档投影、feature交付、单ZIP及用后清理后停止。

历史原件按已接收包 `VIOLET-A2-阶段复审-20261005.zip` 引用：70,401,914字节，SHA256 `bec16dc227ecb9b164a568f1e39d8345b8a564ef34917fa589b85e0a05375867`。成员 `阶段结果.md`、`空间占用与待清理清单.md`、`manifest.json` 和 `evidence.tar.xz` 对应其实际旧HEAD；本轮保留成员索引，已删除旧本机ZIP，不递归再嵌入。旧1247/142/88与全套例外仍只属于其真实原命令，不转记当前全套通过。历史源码和各次失败、账本事实还可按交付HEAD `afc8c537150b42b6656e67f0dbc65d9c32a72f67` 的同路径Git对象查阅。
