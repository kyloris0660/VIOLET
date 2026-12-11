# 当前主线路线

<!-- CURRENT_PHASE: PRODUCTION-PIXIV-A2 -->

当前处于 A2 发布前的候选修复及副本验收阶段。功能分支 `codex/production-pixiv-a2` 对应 PR #153。稳定生产使用 `44db0da`。

本轮修复相册排序、登记字节和 #120 幂等事务。T2 新媒体、来源文件和旧来源变化单独登记。候选 cache-only 已通过，独立来源重放因中断未取得终态。本轮已交阶段结果。新鲜完整副本等待 Lead 复审及下一次完整执行窗口。原生产验收等待 Lead 与 Owner 决定。

实际进度见 `docs/state/current-phase.json` 和 `docs/current-handoff.md`。六小时从 12:38:56 UTC 开始，至少留三十分钟收尾。交付后停止，A2 三个标志均为 false。
