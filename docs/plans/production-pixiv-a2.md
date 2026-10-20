# A2 当前轮次：相册闭合、T1盘点与有条件新鲜副本

唯一机器状态为 `docs/state/current-phase.json`。执行分支 `codex/production-pixiv-a2`、PR [#153](https://github.com/kyloris0660/VIOLET/pull/153)，总体仍是原A2第三步的生产落地与验收准备。

项目所有者已转交《VIOLET-A2-相册闭合与副本验收执行任务-20261020.md》及同日Lead审批，批准下述有限轮次。开工2026-10-20 11:34:12 UTC，截止15:34:12 UTC；不以重启或续跑重置。完成即交付停止，不等待时窗耗尽。

1. 开工集中核对一次远端、工作树和运行身份，保持原生产可用；旧生产未运行时仅以已有safe-start恢复同一44db0da。保护用户导入及原图、人工资产、生产profile/anchor、Git和未合并修改。
2. 读取已接受包及上轮空间收据，对约4.01GB待分类材料、297个命名Temp和17个历史库逐项证明消费者/可重建性，精确清理失效验证派生物。未知唯一原件仅阻塞自身；6个策略拒绝文件保持例外，不重试或绕过。数据库仅核对身份、会话后引用标识符DROP，禁止PG物理文件删除。
3. 只修相册来源文字接线与#119公开脱敏。相册在已限定成员的query上复用普通搜索helper，保留默认来源资格、分级、AND/排除、分页总数及排序；不改语义规则。公开扫描只补当前报告/handoff/状态及本轮PR正文，保留密钥规则并避免HTTPS误匹配。
4. 在一致只读T1快照中与原T0精确比较当前Media集合、旧ID删除/字段变化及新增work/page。冻结DeltaT1，分类真实缓存复用/新绑定/新获取与判断缺口，给出保留旧所有权的增量方案及2–3倍费用余量；本轮不进行增量请求或生产写入。
5. 集中冻结一个业务候选，执行受影响focused和真实隔离PG/API，绑定HEAD、argv、退出码和原始失败。必要时至多一次本范围正式修正；第二次失败或新类型问题只交反例。保留#118必要回归，不重跑历史1247/142/88或完整non-E2E。
6. 核验未变metadata、角色/判断原答、费用/尝试及语义核心，按现有契约实际进行当前原生准入。允许更新非生产candidate profile与精确登记；保存旧profile/hash与拒绝事实，不改原生产profile/anchor，不扩大差量或历史例外。
7. 只有当前正式测试、原生准入、T0/T1与生产身份均通过，且剩余时间和总临时峰值满足，才以新鲜只读生产备份启动一次隔离完整副本。最多一个copy加一个确需oracle，媒体只读引用。适用的plan/apply/replay/rollback/repeated rollback/reapply、保护/恢复、80例及独立精度、真实Edge/240等逐门执行；新问题停在准确门禁。预计本轮不能完成或超过20GB时不启动，交确切命令与估算。
8. 提交验收证据寿命最小方案：首次完整门禁、Lead/Owner接受记录和历史接受复核分开；仅提案，不将derive_result改成信任passed或单文件hash。临时库、Redis、输出和本次备份用后释放。
9. 交付集中核对一次远端；第120条之后只登记。正常推送同一feature/PR，一个最终业务冻结和至多一必要文档投影，一个不超过100,000,000字节标准ZIP并一次流式核验，随后停止等待Lead。

新临时材料总峰值上限20,000,000,000字节，包括数据库、dump、图/表输出、解包、测试媒体及归档；每个大动作前估算，禁止转盘规避。禁止原生产apply/切换/索引迁移、新metadata HTTP/LLM、改变scope/质量预期/身份资格/费用或attempt寿命、merge/main/force/reviewer/resolve/A3/移动端。

三个A2总标志始终false。分别报告cleanup、album_search、public_redaction、native_admission、copy_acceptance和new_media_inventory；子项通过不等于A2或生产通过。

已接受基线：交付27befb2d，业务8a717bd；15,825角色及1,929 validated raw资格保持。上一包SHA256 `dfdc422eb9c65dbdaa6e20bb36d9e610aaefc35a6b75d03b753057bdcbd5d8ad`，1,012,385字节；精确成员 `evidence/formal-real-pg-api.xml`、`evidence/remaining-assets-final-classification.json` 等保留原命令/HEAD。旧f202d3d部分apply/replay已废弃；旧全套及原始例外按原事实引用，不转记当前通过，不递归打包历史。


本轮实际停止（2026-10-20）：业务候选4c936e10；focused首轮12通过/4环境错误、唯一TEMP修正后原4项通过；PG/API 57通过/2分页排序失败。依据第二次正式失败规则冻结。T1新增0、保护表20/20不变。旧遗留删除、完整native与副本验收未执行完；详见当前结果报告，交付后等待Lead下一轮裁决。
