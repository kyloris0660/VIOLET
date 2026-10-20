# A2 本轮结果：排序门禁未通过，冻结待 Lead 复审

业务候选 `4c936e10bbaa62f5456bd5a69b38a2ace7db7217`，分支 `codex/production-pixiv-a2`，PR #153。本轮自 2026-10-20 11:34:12Z 开始，截止 15:34:12Z；实际于 12:04:14Z 触发第二次正式失败停止，后续仅整理证据、只读安全核对和关闭自建资源。交付文档子提交与最终ZIP身份见交付收据。`target_met`、`safe_to_merge`、`route_approved` 均为 false。

| 项目 | 实际结果 |
|---|---|
| album_search | 原 MoonGarden 与来源集合更新/回滚/重应用通过；2条分页排序控制失败，未验收 |
| public_redaction | #119报告路径已移除；有限公开文档扫描及8条正反斜线/HTTPS/相对路径/占位符/原密钥控制通过 |
| cleanup | 完成同范围空间测量、17库只读来源摘要及三份package核对；leaf清单未完成，旧文件/库删除均0 |
| native_admission | candidate profile精确pin；交付源码登记原字节绑定拒绝、carry-forward=false；完整原生输入/运行准入未启动 |
| copy_acceptance | 未启动，正式PG/API前置门禁失败；无副本、无backup/restore/apply/replay/rollback/reapply/Edge或240工作量新验收 |
| new_media_inventory | T1已冻结，当前38114=T0交集38114+新增0；T0删除0、Media字段变化0、原来源变化581 |

## 业务修改与验证

`get_album_contents()`在已经限定相册成员的SQL query上调用既有`apply_endpoint_equivalent_text_search()`，原parsed参数、来源资格、分级/排序/分页/子相册代码保留。未修改helper、模型、身份、别名、费用或尝试规则。公开检查仅新增当前结果、handoff、current-state和既有A2状态JSON有限范围，原密钥规则未放宽。

正式focused首轮12 passed / 4 setup errors：测试目录未设为该子进程TEMP。用本轮唯一集中修正额度补齐进程级TEMP/TMP/TMPDIR，原4项受影响重验4 passed，源码HEAD不变，12项未机械重跑。合计16项通过；原失败和退出码保留。

真实隔离PostgreSQL + loopback Redis/API：**57 passed / 2 failed / 0 errors / 0 skipped**。已通过原无缓存MoonGarden反例、相册外同词隔离、来源URL在Redis开启/删除失效/关闭三模式下更新与rollback/reapply的真实集合变化、AND/排除/建议默认不可见/未命中、独立消费者及两连接advisory-lock回归。

两条失败是`Literal*`和`LiteralAlbum + rating=questionable`，`sort=uploaded_at,order=asc,limit=1`。成员集合与total一致，但按页实际收集`[3,1]`，要求`[1,3]`。源码显示`apply_search_criteria`默认先加`id_desc`，相册升序随后追加。没有修改预期、隐藏失败或追加第二轮修复。完整Junit、日志、argv、依赖/源码身份与退出码在私有小包中；不是GitHub CI。

开发阶段另有临时目录父级缺失的setup错误和新增测试误写`total_pages`的错误，均保留原日志；冻结前已按现有`pages`字段修正。未将开发结果登记为正式通过。

## T1与固定增量计划

数据库真实OID/system identifier已核对。T1为2026-10-20 19:52:42.901635+08:00，REPEATABLE READ、transaction_read_only=on，快照`496872:496872:`。原T0指纹和固定scope重新按既有函数验证一致。38114个原Media仍存在，0删除，0新增，0 Media字段变化；581条原来源记录发生binding_revision/provenance/raw/status等字段变化，另有artist/title字段变化，具体ID及字段清单已冻结。

ΔT1的Media、work/page、distinct work均为0；可复用但待新Media绑定、已有metadata未处理、需新获取、冲突/远端不可得/已处理的新增对象均为0。因此本批metadata请求、新判断和新增费用估算均为0，2–3倍margin后仍为0。没有按名称假定缓存兼容。T1之后新增属于下一批，未追尾或暂停用户使用。

未来非空批次需先由Lead批准固定T2名单和独立scope版本；沿用既有获取队列/问题键/累计账本，在原绑定所有权保留条件下评审有界增量转换。`production_pixiv_other_fixed_scope_active`保持不变。用工作/页和原始输入、版本、完整question identity验证复用；新请求和费用缺口按2–3倍margin重新预估。原scope分母不得扩大。下一轮须测试幂等、独立所有权、rollback/reapply及新旧媒体保护后再申请写入。

## 空间与剩余存量

本轮开工同范围逻辑量 **115,830,241,986字节**，NTFS实际分配 **116,579,883,248字节**；C盘可用 **1,569,654,661,120字节**。此范围包括主工作区、VIOLET/Codex worktree与项目命名Temp，硬链接去重、1个重解析点未跟随。主工作区实际112,436,298,504；VIOLET worktree 3,042,620,608；Codex worktree 953,010,872；命名Temp 147,953,264。共享PG集群另计8,993,926,656，不把它整体算作本项目；库逻辑量不能与集群实际空间相加冒充释放量。

路径清单、用途、真实消费者/未闭合依赖见私有空间收据。旧待分类4,012,267,446字节是上一精确清单的历史口径，不冒充本轮新测叶子总量；297个旧命名Temp路径也未依据名称批量删除。17个历史库均已核对OID、只读连接、无其他会话和原始payload/任务表摘要，仍需逐库补齐退休与唯一性证明，未DROP。三份旧package的原始元数据hash已比对；两份v5/v5-r2文件本轮实际字节相同，第三份布局不同，尚未执行叶子最小化/删除。

正式失败时旧遗留删除尚未开始，故本轮旧文件与旧库释放量均0。6个先前政策拦截文件共1,319,635字节保持原样，没有重试、拆命令或换路径删除。它们不记为业务阻断。未完成的清理明确交回Lead，不称作永久维护资产或清理完成。

本轮只有新建小型fixture和独立Redis，未创建完整副本或105GB媒体副本。足够证据及唯一ZIP流式校验后，按新建身份关闭/删除这些自有临时资源。最终同范围空间和确切释放结果见包外收尾收据；文件测量是非原子现场观察。

## 停止点、下一命令与工程判断

先由Lead裁决相册查询排序合同及未完成清理，不直接启动新鲜副本。下一轮在批准修复和新候选冻结后，先重验：

```text
<repo-python> -m pytest tests/test_production_pixiv_reviews117_118.py -q --tb=short
```

必须加载标准测试环境，使用任务新建隔离PG、独立16379 Redis及repo内TEMP，精确argv和环境变量见私有续跑说明；不得指向共享库。此命令是下一轮计划，本轮不会自动执行。

只有正式focused/PG全部通过、当前native输入与profile/controller准入、原T0与新鲜只读备份身份闭合，才估计完整副本。现有生产库约4.77GB；压缩备份历史量约0.46GB不能保证今天大小。建议临时预算逐项预留：副本及索引最多8GB、dump 1GB、native/graph/查询输出最多6GB、fixture/ZIP/余量3GB，总18GB，在20GB内逐段检查；没有本轮完整graph峰值/全生命周期耗时证据，**不能把此上限预算当成已证明可完成的估计**。下一次专门窗口应至少预留完整四小时并先测native/plan阶段耗时；若无法证明剩余时窗可覆盖apply/replay/rollback/reapply/质量/Edge/240与收尾，则仍不得启动。原部分副本不再恢复。

当前工程判断：来源检索的决定性漏查已修复，独立缓存/事务保护仍有效；排序控制未通过，候选尚不具备完整副本准入条件。没有以来源资格、样例结果或单个子任务替代A2验收。

## 证据寿命提案（未实施）

保留唯一T0、真实metadata/model原答、预算/逻辑尝试账本、当前运行profile/anchor和正式资产；本轮数据库、恢复副本、graph/查询投影、pytest/Redis与重复运输目录是验证输出，用后清理。

当前`production_pixiv_a2_state.validate(target_met=true)`仍真实调用`derive_result()`读取dump/restore/质量文件；本轮未改动这条门禁。建议下次生产任务由Lead精确批准一个小型接受记录：绑定业务候选/文档交付HEAD、fixed scope、原生输入身份、逐门实际结果及已接收小ZIP SHA/成员索引、Lead接受对象和时刻。发布前依旧执行完整derive_result；已接受历史状态只核对其固定接受记录与已收包；新候选/新数据必须重新验证。不能信任裸`passed=true`或单文件hash，不能让新候选继承旧通过，也不永久保留验证副本。本轮只提交方案，未新增证明平台或改变验收事实。

旧生产44db0da按既有safe-start控制器恢复，read ON/apply OFF，未切换候选；最终只读健康、20张保护表及profile/anchor/账本核对见交付收据。未运行provider、metadata HTTP、LLM、原生产apply/索引迁移/覆盖恢复、完整non-E2E、merge/main/force/reviewer/resolve或A3。交付后停止。

交付集中远端核对：PR153 OPEN/非Draft，119条未resolve、无新增第120条，main仍2b742ca3，CI没有结果。交付20张保护表与T1全部相等；profile/anchor/账本和既有debug.log哈希与开工或上轮已核验记录一致，T0独立锚点核验通过，旧生产8012健康运行。最终ZIP核验后的临时资源删除由包外收尾收据绑定，避免为补写收据重复打包。


交付追加阻断：实际`verify_registered_delta`返回`a2_post_full_registry_live_binding`，`candidate_behavior_carry_forward`为false。登记文件工作区14034字节、Git对象13786字节，248处CRLF与LF差异，归一化后内容一致；这是本轮登记写入的字节格式问题，严格检查仍拒绝。未改门禁或再次修正/重验。candidate profile pin只证明完成精确字段更新，不能替代原生准入。下一轮应先按冻结Git对象校正本轮登记字节、核对完整当前源码/忽略输入，再处理排序反例和正式门禁。本轮新增信息只作为待Lead裁决反例。
