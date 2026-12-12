# AGENTS.md

## Entry point

- 面向用户的计划、进度、PR 和报告使用简体中文，保留代码标识与日志原文。
- 正式材料按职责称谓：项目所有者为 kyloris0660（资产与操作授权），项目负责人
  为本次 VIOLET 路线规划的 ChatGPT 会话（路线与交付复审），当前 Codex 为
  执行代理（实现、测试和已授权操作）；审查者注明实际主体，使用体验称产品用户。
  自动操作记录为“执行代理依据项目所有者授权完成”，不得冒称人工验收。
- 按当前任务的明确授权连续推进；已授权的普通实现、恢复排练和验收不重复
  请求确认。历史阶段授权只适用于当时范围，不能自动延伸或否定新的明确授权。
- 工具是手段：已知 Computer Use URL 识别故障不反复重试；使用当前规则明确
  允许的独立路径完成真实验收，明确的安全或访问拒绝不得绕过。单项阻塞不
  搁置其他可做的检查、报告和 PR。

V.I.O.L.E.T. is a local anime/illustration library built with FastAPI,
PostgreSQL, Jinja2/Tailwind, and vanilla JavaScript. Before acting, read and
validate `docs/state/current-phase.json`, then load only the durable links named
there. The detailed operating runbook lives at
`docs/development/agent-runbook.md`; historical roadmap material lives under
`docs/roadmap/archive/`.

## Current-state protocol

- `docs/state/current-phase.json` is the only machine-readable current-route
  truth. The handoff and active roadmaps are projections, not competing facts.
- Apply `REMOTE_SYNC_PREFLIGHT_POLICY` before comparing a protected local base
  with its trusted remote: fetch the verified remote first. If the worktree is
  safe, the local base has no local-only commit, and it is only behind the
  remote, fast-forward it with `--ff-only`, record the event as a preflight
  self-heal, and continue the same task. Initial local/remote inequality is a
  classification input, not an automatic blocker.
- Fail closed when the base diverged, has unsafely preserved local-only commits,
  fast-forward-only fails, tracked/staged/unstaged/deleted/renamed drift exists,
  behavior-affecting untracked executable/package/module/config/symlink drift
  exists, remote identity or authentication cannot be verified, or syncing
  would require reset, rebase, force, overwrite, or deletion. Preserve unrelated
  untracked and ignored non-executable user artifacts; never clean them merely
  to make preflight pass.
- After a durable checkpoint or state change, update current-phase immediately,
  regenerate `docs/current-handoff.md`, and run
  `scripts/check_documentation_state.py --check`.
- Run the same check before commit, push, stop, handoff, and final response.
- Do not load or rewrite historical reports merely because current state moved.

## Hard authorization boundaries

- Every substantial phase requires an implementation plan and explicit owner
  approval before implementation or execution. Plan-only work does not grant
  execution authority.
- Never merge a PR, push `main`, force-push, start a next phase, or promote a
  Draft PR without explicit current-task authorization.
- Never access or mutate production, source/iCloud roots, app-managed storage,
  databases, provider routes, LLMs, media, thumbnails, Entity/truth paths, or
  provider-derived `media_tags` unless the exact phase authorization includes
  that operation.
- Database schema changes require a reviewed migration plan. Destructive DB or
  filesystem operations require exact-target proof, backup/recovery planning,
  and explicit authorization.
- Preserve unrelated tracked, untracked, and ignored user artifacts. Do not
  clean, stash, reset, move, delete, or overwrite them automatically.
- Use only repo-local ignored or local temporary test outputs; never use NAS or
  network-share paths for agent test artifacts.

## Evidence and phase contracts

- Claims such as `target_met`, `safe_to_merge`, `route_approved`, or reusable
  pipeline completion require a registered executable phase contract.
- Bind reports, ledgers, review packs, PR bodies, and acceptance results to the
  exact live HEAD and protected evidence. Prior evidence is historical unless a
  tested behavior-neutral carry-forward contract applies.
- Keep owner/manual acceptance distinct from automated tests and browser
  prevalidation. Stop at the named owner checkpoint.
- Prefer executable guards, schema constraints, transaction boundaries, and
  focused tests over long prompt-only procedures.

## Development and validation

- Use the repository venv and mandatory Python identity preflight before Python
  execution. Load the standardized test environment when runtime tests require
  it; strict test database and storage identity rules remain mandatory.
- For UI/runtime changes, start a controlled test server and perform real
  browser validation with system Edge/Playwright. Do not substitute a mocked DOM
  for the user flow.
- Deterministic browser and launcher validation defaults to CDP: connect to an
  agent-owned system Edge or Electron window on loopback only, using Playwright
  as the call layer when useful. Use direct Playwright if CDP is unavailable;
  record the concrete fallback. Close owned debug listeners after validation,
  reopen the normal launcher without debug arguments, and preserve user browsers.
- Report exact commands, passed/failed/skipped counts, warnings, and unavailable
  gates truthfully. Local validation is not GitHub CI.
- For non-trivial bug fixes, identify the root cause, audit the bounded
  same-pattern class, add regression coverage, and state what was intentionally
  deferred.

## GitHub delivery

- Work on the named feature branch and PR. A local commit is not a PR.
- Verify branch, worktree, `origin/main`, PR state, and review threads before
  handoff. Use GraphQL review threads for unresolved inline feedback.
- Do not trigger reviewers unless the current owner instruction authorizes it.
- Final reports are primarily zh-CN and include PR/branch/HEAD, changed files,
  exact validation, artifacts, safety non-actions, current status, next owner
  decision, and engineering judgment.

## Bounded rounds and evidence lifecycle

- Owner and Lead set each round's permitted and forbidden actions, completion
  and failure stops, and production advancement. New remote comments go to
  the decision list; they do not expand the current execution authority.
- Check the trusted remote once at opening and once at delivery. Do not poll
  without a concrete change event. Stop at the round's named checkpoint.
- Remove current temporary evidence after decisive contents have been captured.
  At the next opening, remove the prior round's local evidence already uploaded
  and accepted for review. Preserve concise facts and failure/decision records.
- The steady state is documentation and one pending review ZIP no larger than
  100,000,000 bytes. Keep unique, actually consumed runtime/maintenance inputs
  separately as assets with paths, consumers, sizes and retirement conditions;
  regenerated projections and verification copies are not maintenance inputs.
- Default temporary verification peak is 20,000,000,000 bytes, including test
  media, dumps, archives, extraction and temporary databases. Before exceeding
  it, stop with an exact peak estimate and alternatives for Owner/Lead.
  Historical stock is a cleanup target, not grounds to refuse authorized cleanup.
- Future full acceptance may hold at most one full copy and one necessary
  oracle, then delete them after use. They require that round's authorization.
- Use standard compression and one streaming verification. Do not repeatedly
  trial compression or develop transport algorithms for review packaging.
  If extraction is necessary, use at most one copy and remove it after use.
- Reference reviewed baselines by archive SHA256 and exact member paths; do
  not recursively package history. Large table/graph/text projections are
  temporary evidence, regardless of their filename extension.
- The 2026-12-12 A2 owner instruction selects conditional P1. The December 10
  grant is expired. Use the exact engineering_round in current-phase. Freeze
  one candidate after focused regression, then require the registered suites,
  full native replay and independent source proof before one fresh complete
  copy. All 13 copy gates, a separate old-version restoration rehearsal and
  fresh safety, time and ownership checks precede any production action.
  Only one controlled fixed-T0 owned projection switch, normal entry checks
  and one necessary rehearsed recovery are in scope. Keep general apply off.
  No new calls, full non-E2E, media intake, main push, merge or A3. Reserve
  the last two hours of 24 for safety and delivery. Do not retry blocked
  cleanup. One package, at most one documentation child, then stop for Lead.

## Detailed references

- Runtime, architecture, testing tiers, server lifecycle, cloud ingestion,
  provider/entity trust policy, PR body format, and full delivery template:
  `docs/development/agent-runbook.md`
- Active route: `docs/state/current-phase.json`
- Generated handoff: `docs/current-handoff.md`
- Active roadmap: `docs/roadmap/current-mainline-roadmap.md`
- Phase contracts: `docs/phase-contracts.md`
