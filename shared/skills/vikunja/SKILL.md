---
name: vikunja
description: Manage Vikunja Work Kanban tasks (read/load context, DoR/DoD, commit, start, checkpoints, review, block, deliver).
---

Manage tasks on the user's Vikunja `Work` Kanban board across the full lifecycle: defining and committing tasks, starting work, recording checkpoints, submitting for code review, handling blockers, and delivering completed work.

## Board Model & Invariants (`Work`)

Unless the user explicitly specifies another Vikunja project (`Inbox`, `Blog`, `Home`), all Kanban workflows target the **`Work`** project and its **`Kanban`** view:

| Bucket (Column) | Entry Invariant | WIP Limit | Semantics |
| :--- | :--- | :---: | :--- |
| **Inbox** | Unlabeled (`title` only) = raw idea; labeled **`refined`** = refined with `DoR`/`DoD`, awaiting selection into `Commit to do` | None | Raw capture and refined backlog |
| **Commit to do** | Actionable `title` + Markdown `description` with `## DoR` and `## DoD` (no `refined` label); selected by the user | **3** | User-selected and committed to execute |
| **Doing** | Has `DoR` and `DoD`; only one active task allowed | **1** | Actively in progress (implementation or review rework) |
| **Wait for Review** | Implemented and verified by the Agent (no `## Blocked` section), with a `**Ready for Review**` comment | **2** | Agent execution complete; awaiting user code review |
| **Blocked** | Top-level `## Blocked` section in `description` stating the blocker | **2** | Paused on a concrete dependency or issue |
| **Delivered** | Completed `## DoD` items checked (`- [x]`); moving here sets `done = true` | None | Delivered and verified |

Moving a task into a bucket at its WIP limit is rejected by Vikunja with HTTP `412`. Always inspect the current board state before moving tasks.

## Task Title & `description` Contract

### Title
- Prefix every title with the target project name: `<项目>：<动作> + <对象/范围> + <目标或结果>`.
- Resolve `<项目>` from the explicitly discussed project, or default to the current repository name (ask first if neither is clear).
- Avoid vague titles such as "优化性能", "修复问题", or "跟进逻辑".

### Markdown `description` (`format: "markdown"`)
Always pass `format: "markdown"` when reading, creating, or updating task descriptions:

```markdown
## Blocked
- <仅在处于 Blocked 列时存在：写明具体阻塞原因与解除条件；移回 Doing、Wait for Review 或 Delivered 时移除此段>

## DoR
- **背景与目标**：<为什么要做 / 解决什么问题>
- **范围与非目标**：<本次做什么、明确不做什么>
- **关键决策与上下文**：<前置依赖、关键约束、核心结论或参考资料>

## 设计方案
<可选，简单任务省略：当讨论已产出具象设计或规格（接口、数据模型、状态流转、边界条件、实施步骤等）时，以自由结构记录已确认的细节；若仓库中已有对应设计文档，只写核心摘要与文件路径>

## DoD
- [ ] <具体交付物或可观察行为变更 1>
- [ ] <具体交付物或可观察行为变更 2>
- [ ] 验证：<具体测试命令、检查项或验收方式>
```

### Grounding Rules
- Base `DoR`, `设计方案`, and `DoD` strictly on confirmed facts from the conversation or inspected code. Do not invent unagreed technical choices, file paths, or metrics.
- If a material ambiguity blocks defining scope or acceptance criteria, ask one focused question before drafting.
- Keep `DoR` as concise structured readiness bullets (already satisfied by the discussion) and `DoD` as `- [ ]` checkboxes to verify during execution.
- Include `## 设计方案` only when the discussion converged on concrete design details or a spec worth preserving across sessions; use free-form Markdown suited to the content rather than compressing it into a single `DoR` bullet.
- Keep a single source of truth: if the full spec already lives in a versioned repository document, summarize key points and reference the file path in `## 设计方案` instead of duplicating it verbatim.
- Once in `Doing`, code and tests are authoritative; update `## 设计方案` only when a material contract or scope decision changes, or when blocking/handing off to another session.

### Comments Contract (`format: "markdown"`, Append-Only)
- **Role boundary**: `description` holds the current task contract (`## Blocked`, `## DoR`, optional `## 设计方案`, `## DoD`); `comments` hold the append-only execution timeline (stage checkpoints, session handoffs, review handoffs, review feedback, and delivery receipts). Code and Git remain authoritative—always verify comment context against local `git status` and `HEAD` before acting on it.
- **Append-only**: Only read (`task_comments_list` or `tasks_read` with `expand: ["comments"]`) and append (`task_comments_create` with `format: "markdown"`). Never edit or delete existing comments.
- **Stage Checkpoint / Handoff** (`**Stage Checkpoint**` or `**Handoff**`):
  ```markdown
  **Stage Checkpoint**
  - **现场**：`<repo>` · branch `<branch>` · HEAD `<short-sha>`（worktree: `<path>`, clean / <未提交改动摘要>；无独立 worktree 时省略路径）
  - **已完成**：<本阶段落地内容或已满足的 DoD，附关键验证结果>
  - **下一步 / 未决**：<下一阶段起点或待确认项；无则省略>
  ```
  - **Proactive trigger**: Append automatically after completing a substantive, verified stage in `Doing` (e.g., an approved/committed stage or clear milestone), when pausing/handing off across sessions, or when moving to `Blocked` with meaningful code or investigation progress worth preserving.
  - **Anti-noise rule**: Never post per tool call, per minor edit, or during trial-and-error. For a single-stage task completed and delivered in one pass, skip intermediate checkpoints and write only the delivery comment.
  - Post directly at these lifecycle boundaries without a separate preview confirmation, and briefly note the posted comment in chat.
- **Review Handoff** (`**Ready for Review**`):
  ```markdown
  **Ready for Review**
  - **代码定位**：`<repo>` · branch `<branch>` · HEAD `<short-sha>`（worktree: `<path>`；审阅：`git diff <base>...<branch>` 或 PR 链接）
  - **验证与自检**：`<已执行的验证命令与结果摘要>`；对抗审查：`<无阻塞问题 / 已修复 N 项 / 关键取舍>`
  - **审阅关注点**：<可选：核心改动路径、关键取舍或需人工确认的细节；无则省略>
  ```
  - Append directly (without preview confirmation) when handing off a completed, verified task from `Doing` into `Wait for Review` (or keeping it in `Doing` solely because `Wait for Review` is at `2/2`).
- **Review Feedback** (`**Review Feedback**`):
  ```markdown
  **Review Feedback**
  - **结论**：`changes_requested` / `blocked`（报告：`<repo>/.agents/reviews/<file>.md`，可选）
  - **阻塞项**：<核心需修改问题摘要；无独立报告时写明具体改动点>
  ```
  - Appended only on explicit user request (e.g., when linking a [review](../review/SKILL.md) report or manual review feedback to a `Wait for Review` card). Keep the card in its current bucket until rework is explicitly pulled back into `Doing`.
- **Delivery Receipt** (`**Delivered**`):
  ```markdown
  **Delivered**
  - **交付定位**：<PR 编号/链接或 commit `<short-sha>`（`<branch>` → `<default-branch>`）>
  - **验证证据**：`<实际执行的验证命令与结果摘要>`
  - **关键取舍 / 遗留**：<可选：重要 review 结论或刻意延后的范围；无则省略>
  ```
  - Append during delivery alongside checking off `## DoD` and moving the task to `Delivered`. Do not duplicate durable repository guidance that belongs in `AGENTS.md`.

## Lifecycle Workflows

### Read-Only Context Load vs. Execution Boundary (`拉取 / 查看 / 同步上下文`)
- **Pulling/loading a card is strictly read-only by default.** When the user asks to pull, fetch, load, or view a task (e.g., `"从 vikunja 拉取 #N"`, `"拉取 #N"`, `"看看 #N"`, `"加载 #N 上下文"`) without an explicit instruction to move it or start coding, **do not move the card, mutate Vikunja, edit repository files, or start executing**—even if the card is already in `Doing` with a complete `## DoR`, `## 设计方案`, and `## DoD`:
  1. Read the card's current bucket, `description`, and recent comments (`task_comments_list` with `format: "markdown"`, `order_by: "desc"`, `per_page: 5`, or `tasks_read` with `expand: ["comments"]`).
  2. If comments reference a branch, commit, or worktree, run read-only Git inspection (`git status`, `HEAD`, `git worktree list`) to verify the local state.
  3. Summarize the card's status, contract, latest checkpoint/handoff/review feedback, and local Git state in chat, then **stop and wait for the user's explicit next instruction** (e.g., discuss, refine, move to `Doing`, implement interactively, or run `run-task`).
- Only mutate board state (Workflow 2) or begin editing code when the user explicitly asks to start, claim, continue execution, or rework the task (e.g., `"开始做 #N"`, `"继续执行 #N"`, `"移入 Doing"`, or invoking `run-task`).

### 1. 定稿入库 (Create or Refine -> `Inbox` [`refined`])
*(For codebase-grounded design exploration and interactive decision alignment from a raw card or idea, use `refine-task`.)*
1. **Preview first**: Draft the proposed `title` and Markdown `description` (`## DoR`, optional `## 设计方案`, and `## DoD`) in the chat and ask the user to confirm. **Never write the task to Vikunja before user confirmation.**
2. **Write & label**: After confirmation:
   - Create a new task in `Work` (`tasks_create` with `format: "markdown"`, which places it in `Inbox`), or update the existing task (`tasks_update` with `format: "markdown"`).
   - If the task is in `Inbox`, attach the **`refined`** label via `task_labels_create` (resolving or creating `refined` via `labels_list`/`labels_create`) if not already present, and keep it in `Inbox`; do **not** move it into `Commit to do` unless the user explicitly asks to commit it. (If updating a task already in `Commit to do`, keep it in `Commit to do` without attaching `refined`.)
   - When the user explicitly asks to move a task into `Commit to do`, verify `Commit to do` has fewer than 3 tasks (`< 3`), move it via `task_bucket_update`, and remove its `refined` label via `task_labels_delete`.

### 2. 开工与返工 (Start or Rework -> `Doing`)
*(Enter this workflow only on an explicit user request to move a card into `Doing`, start/continue execution, or start rework—not on read-only `"拉取/查看 #N"` requests. For end-to-end autonomous execution through `Wait for Review`, use `run-task` only when explicitly requested.)*
1. Inspect the `Work` Kanban buckets (`project_view_buckets_tasks_list` with `format: "markdown"`).
2. Locate the target task (from `Commit to do`, `Wait for Review` for review rework, `Blocked`, or user selection). If the task lacks `DoR`/`DoD`, run `refine-task` (or Workflow 1) to draft and confirm its `description` first.
3. Check the `Doing` bucket (`limit = 1`):
   - **If `Doing` already has a task (`1/1`)**: If the user already specified both the disposition/blocker for the active `Doing` task and the next task to start (e.g., move current `Doing` to `Blocked` with a stated reason, then start `#N`), execute that swap in one sequence (verify destination WIP `< limit`, update `## Blocked` + append `**Handoff**` if substantive progress exists, move the active task out, then proceed to move the new task into `Doing`). Otherwise, do not move the new task yet—show the current `Doing` task and ask the user whether to move the existing task to:
     1. `Wait for Review` (if complete and verified),
     2. `Blocked` (and ask for the blocker reason),
     3. `Delivered`, or
     4. `Commit to do`.
   - **Once `Doing` is empty (`0/1`)**:
     - If the target task still has the `refined` label, remove it via `task_labels_delete`.
     - If the target task is coming from `Blocked`, remove the `## Blocked` section from its `description` via `tasks_update` (`format: "markdown"`).
     - Move the target task into `Doing` via `task_bucket_update`.
     - Read recent comments via `task_comments_list` (`format: "markdown"`, `order_by: "desc"`, `per_page: 5`) or `tasks_read` (`format: "markdown"`, `expand: ["comments"]`). If a prior `**Stage Checkpoint**`, `**Handoff**`, `**Ready for Review**`, or `**Review Feedback**` comment exists, use it as the resume/rework starting point after verifying against local Git state.
     - Adopt its `DoR`, `设计方案` (if present), and `DoD` as the active session task contract. If the user only asked to move the card into `Doing` (without asking to begin implementation), summarize the starting state and wait before modifying code.
4. **Resuming an active `Doing` task in a new session (explicit resume/continue request only)**: Read the `Doing` task's `description` and recent comments (`task_comments_list` with `format: "markdown"`, `order_by: "desc"`, `per_page: 5`), verify the latest checkpoint/handoff against local `git status` and `HEAD`, and resume execution from there without moving the card. If the user only asked to pull or inspect the card, follow the Read-Only Context Load rule above and stop.

### 3. 提交待审 (Submit for Review -> `Wait for Review`)
1. Confirm all `## DoD` deliverables, required validation commands, and quality checks have passed and the worktree is clean on the task branch. Do **not** check off `## DoD` items yet (`## DoD` sign-off happens upon user-accepted delivery).
2. Remove any leftover `## Blocked` section from `description` via `tasks_update` (`format: "markdown"`, preserving `## DoR`, any `## 设计方案`, and `## DoD`).
3. Append a concise `**Ready for Review**` comment via `task_comments_create` (`format: "markdown"`) recording the branch/`HEAD`/worktree diff locator, validation & review evidence, and optional review focus points.
4. Check the `Wait for Review` bucket (`limit = 2`). If it holds fewer than 2 tasks (`< 2`), move the task into `Wait for Review` via `task_bucket_update`; if it is already full (`2/2`), keep the task in `Doing` and note in chat that `Wait for Review` is at capacity.

### 4. 阻塞挂起 (Block -> `Blocked`)
1. Require a concrete blocker reason (ask the user if not yet stated).
2. Check the `Blocked` bucket (`limit = 2`). If it already holds 2 tasks, list them and ask how to free a slot before proceeding.
3. Prepend or update the `## Blocked` section at the top of `description` via `tasks_update` (`format: "markdown"`, preserving `## DoR`, any `## 设计方案`, and `## DoD`), then move the task into `Blocked` via `task_bucket_update`.
4. If substantive code or investigation progress exists, append a concise `**Handoff**` comment via `task_comments_create` (`format: "markdown"`) capturing the current Git state, completed work, and resume step.

### 5. 完成交付 (Deliver -> `Delivered`)
1. Locate the accepted task (typically in `Wait for Review` after user code review, or in `Doing`). **Never move a PR-backed task to `Delivered` merely because a PR was opened**—wait until the PR is merged or delivery is explicitly accepted (use `Wait for Review` or `Blocked` while awaiting merge).
2. Update the task's `description` via `tasks_update` (`format: "markdown"`) to mark completed `## DoD` items as `- [x]` and remove any leftover `## Blocked` section (preserving `## DoR` and any `## 设计方案`).
3. Move the task into `Delivered` via `task_bucket_update` (which automatically marks `done = true` on the server).
4. Append a concise `**Delivered**` comment via `task_comments_create` (`format: "markdown"`) with the PR/commit locator, executed verification evidence, and any key trade-offs or deferred follow-ups.
5. **Retroactive backfill (`Delivered` / `"done"` or `Doing`)**: When the user asks to record an unlinked completed task directly in `Delivered` (including shorthand `"done"`) or an already-underway task directly in `Doing`, preview the concise `title` and `description` (`## DoR`, checked `## DoD` if already delivered) for confirmation first, then create it, move it to the target bucket (respecting `Doing` WIP=1), and append a `**Delivered**` comment if delivered.

## MCP Access

Use the connected Vikunja MCP server through the current harness's tool interface. This skill requires Vikunja capabilities, not a particular client, scripting language, or tool-name prefix.

1. Discover the available Vikunja tools and inspect their input schemas. Match the operations below to the exposed tools; use their actual names rather than guessing a namespaced name.
2. Use directly exposed operations such as `tasks_create` and `tasks_update` when available. For operations not directly exposed, call `find_action` with the exact `action` name to obtain its full input schema, then invoke `do_action` with that `action` and an `arguments` object matching the returned schema.
3. Resolve project, view, bucket, task, and label IDs from current server data. Do not assume names are IDs or reuse IDs from a different server. When the user references `#N` or `任务 N` on `Work`, resolve `N` against the task's project-scoped `index`/`identifier` from `project_view_buckets_tasks_list` rather than passing `N` directly as the global `task` `id` (fall back to global `id` only if no `Work` `index` matches, and confirm if ambiguous). Always report tasks as `#<index> (ID <id>)` in chat and comments. Inspect the current board before moving tasks and respect the WIP limits above.
4. If the server, a required discovery tool or operation, or authorization is unavailable, report what is missing and ask the user to enable or authorize it. Do not bypass MCP by extracting credentials or inventing a REST fallback.

### Operation Reference

These are service operation names, not client-specific tool names. The exposed input schemas remain authoritative.

| Purpose | Operation | Workflow fields |
| :--- | :--- | :--- |
| Inspect board buckets and tasks | `project_view_buckets_tasks_list` | `project`, `view`, `format: "markdown"` |
| Create a task | `tasks_create` | `project`, `title`, `description`, `format: "markdown"` |
| Update a task | `tasks_update` | `task`, changed `title` and/or `description`, `format: "markdown"` |
| Move a task | `task_bucket_update` | `project`, `view`, `bucket` (destination ID), `task_id` |
| List task comments | `task_comments_list` | `task`, `format: "markdown"`, optional `order_by: "desc"`, `per_page` |
| Append a task comment | `task_comments_create` | `task`, `comment`, `format: "markdown"` |
| Find or create the `refined` label | `labels_list` / `labels_create` | Use the discovered schema; resolve the label by name before creating it |
| Attach the label | `task_labels_create` | `task`, `label_id` |
| Remove the label | `task_labels_delete` | `task`, `label` (not `label_id`) |

Check tool results for errors even when the call itself completes. After a failed or uncertain mutation, reread the affected task and board before retrying; do not blindly replay writes or claim a transition succeeded. Report any partial change that still needs reconciliation.
