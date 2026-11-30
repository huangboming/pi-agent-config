---
name: vikunja
description: Manage Vikunja Work Kanban tasks (DoR/DoD, commit, start, block, deliver).
---

Manage tasks on the user's Vikunja `Work` Kanban board across the full lifecycle: defining and committing tasks, starting work, handling blockers, and delivering completed work.

## Board Model & Invariants (`Work`)

Unless the user explicitly specifies another Vikunja project (`Inbox`, `Blog`, `Home`), all Kanban workflows target the **`Work`** project and its **`Kanban`** view:

| Bucket (Column) | Entry Invariant | WIP Limit | Semantics |
| :--- | :--- | :---: | :--- |
| **Inbox** | Unlabeled (`title` only) = raw idea; labeled **`refined`** = refined with `DoR`/`DoD`, awaiting selection into `Commit to do` | None | Raw capture and refined backlog |
| **Commit to do** | Actionable `title` + Markdown `description` with `## DoR` and `## DoD` (no `refined` label); selected by the user | **3** | User-selected and committed to execute |
| **Doing** | Has `DoR` and `DoD`; only one active task allowed | **1** | Actively in progress |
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
- <仅在处于 Blocked 列时存在：写明具体阻塞原因与解除条件；移回 Doing 或 Delivered 时移除此段>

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

## Lifecycle Workflows

### 1. 定稿入库 (Create or Refine -> `Inbox` [`refined`])
1. **Preview first**: Draft the proposed `title` and Markdown `description` (`## DoR`, optional `## 设计方案`, and `## DoD`) in the chat and ask the user to confirm. **Never write the task to Vikunja before user confirmation.**
2. **Write & label in `Inbox`**: After confirmation:
   - Create a new task in `Work` (`tasks_create` with `format: "markdown"`, which places it in `Inbox`), or update the existing `Inbox` task (`tasks_update` with `format: "markdown"`).
   - Attach the **`refined`** label via `task_labels_create` (resolving or creating the `refined` label via `labels_list`/`labels_create`) if not already present.
   - Keep the task in `Inbox`; do **not** move it into `Commit to do` unless the user explicitly asks to commit it.
   - When the user explicitly asks to move a task into `Commit to do`, verify `Commit to do` has fewer than 3 tasks (`< 3`), move it via `task_bucket_update`, and remove its `refined` label via `task_labels_delete`.

### 2. 拉取开工 (Start -> `Doing`)
1. Inspect the `Work` Kanban buckets (`project_view_buckets_tasks_list` with `format: "markdown"`).
2. Locate the target task (from `Commit to do`, `Blocked`, or user selection). If the task lacks `DoR`/`DoD`, run Workflow 1 to draft and confirm its `description` first.
3. Check the `Doing` bucket (`limit = 1`):
   - **If `Doing` already has a task (`1/1`)**: Do not move the new task yet. Show the current `Doing` task and ask the user whether to move the existing task to:
     1. `Blocked` (and ask for the blocker reason),
     2. `Delivered`, or
     3. `Commit to do`.
   - **Once `Doing` is empty (`0/1`)**:
     - If the target task still has the `refined` label, remove it via `task_labels_delete`.
     - If the target task is coming from `Blocked`, remove the `## Blocked` section from its `description` via `tasks_update` (`format: "markdown"`).
     - Move the target task into `Doing` via `task_bucket_update`.
     - Adopt its `DoR`, `设计方案` (if present), and `DoD` as the active session task contract.

### 3. 阻塞挂起 (Block -> `Blocked`)
1. Require a concrete blocker reason (ask the user if not yet stated).
2. Check the `Blocked` bucket (`limit = 2`). If it already holds 2 tasks, list them and ask how to free a slot before proceeding.
3. Prepend or update the `## Blocked` section at the top of `description` via `tasks_update` (`format: "markdown"`, preserving `## DoR`, any `## 设计方案`, and `## DoD`), then move the task into `Blocked` via `task_bucket_update`.

### 4. 完成交付 (Deliver -> `Delivered`)
1. Update the task's `description` via `tasks_update` (`format: "markdown"`) to mark completed `## DoD` items as `- [x]` and remove any leftover `## Blocked` section (preserving `## DoR` and any `## 设计方案`).
2. Move the task into `Delivered` via `task_bucket_update` (which automatically marks `done = true` on the server).

## MCP Access

Use the connected Vikunja MCP server through the current harness's tool interface. This skill requires Vikunja capabilities, not a particular client, scripting language, or tool-name prefix.

1. Discover the available Vikunja tools and inspect their input schemas. Match the operations below to the exposed tools; use their actual names rather than guessing a namespaced name.
2. Use directly exposed operations such as `tasks_create` and `tasks_update` when available. For operations not directly exposed, call `find_action` with the exact `action` name to obtain its full input schema, then invoke `do_action` with that `action` and an `arguments` object matching the returned schema.
3. Resolve project, view, bucket, task, and label IDs from current server data. Do not assume names are IDs or reuse IDs from a different server. Inspect the current board before moving tasks and respect the WIP limits above.
4. If the server, a required discovery tool or operation, or authorization is unavailable, report what is missing and ask the user to enable or authorize it. Do not bypass MCP by extracting credentials or inventing a REST fallback.

### Operation Reference

These are service operation names, not client-specific tool names. The exposed input schemas remain authoritative.

| Purpose | Operation | Workflow fields |
| :--- | :--- | :--- |
| Inspect board buckets and tasks | `project_view_buckets_tasks_list` | `project`, `view`, `format: "markdown"` |
| Create a task | `tasks_create` | `project`, `title`, `description`, `format: "markdown"` |
| Update a task | `tasks_update` | `task`, changed `title` and/or `description`, `format: "markdown"` |
| Move a task | `task_bucket_update` | `project`, `view`, `bucket` (destination ID), `task_id` |
| Find or create the `refined` label | `labels_list` / `labels_create` | Use the discovered schema; resolve the label by name before creating it |
| Attach the label | `task_labels_create` | `task`, `label_id` |
| Remove the label | `task_labels_delete` | `task`, `label` (not `label_id`) |

Check tool results for errors even when the call itself completes. After a failed or uncertain mutation, reread the affected task and board before retrying; do not blindly replay writes or claim a transition succeeded. Report any partial change that still needs reconciliation.
