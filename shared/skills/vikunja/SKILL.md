---
name: vikunja
description: Manage Vikunja Work Kanban board (read-only context load, board queries, WIP transitions, checkpoints, and MCP protocol). Use refine-task, run-task, or finish-task for end-to-end flows.
---

Manage tasks on the user's Vikunja `Work` Kanban board (`Kanban` view unless another project such as `Inbox`, `Blog`, or `Home` is specified).

## References (Read On Demand)
- Creating, refining, updating `description`, or retroactive backfill -> read [card-contract.md](./references/card-contract.md).
- Posting or verifying structured timeline comments (`Stage Checkpoint`, `Handoff`, `Ready for Review`, `Review Feedback`, `Delivered`) -> read [comments.md](./references/comments.md).

## Board Model & Invariants (`Work`)

| Bucket (Column) | Entry Invariant | WIP Limit | Semantics |
| :--- | :--- | :---: | :--- |
| **Inbox** | Unlabeled (`title` only) = raw idea; labeled **`refined`** = refined with `DoR`/`DoD`, awaiting selection | None | Raw capture & refined backlog |
| **Commit to do** | Actionable `title` + Markdown `description` (`## DoR`, `## DoD`), no `refined` label; user-selected | **3** | User-committed execution queue |
| **Doing** | Has `DoR` and `DoD`; single active task lock | **1** | Actively in progress (new work or review rework) |
| **Wait for Review** | Verified by Agent (no `## Blocked`), `## DoD` still unchecked (`- [ ]`), with `**Ready for Review**` comment | **2** | Execution complete; awaiting human review/merge |
| **Blocked** | Top-level `## Blocked` section in `description` stating concrete blocker & unblock condition | **2** | Paused on dependency, conflict, or circuit breaker |
| **Delivered** | Completed `## DoD` checked (`- [x]`); moving here sets `done = true` on server | None | Delivered and verified |

Moving into a full bucket fails with HTTP `412`. Always scan the board before moving cards and respect each bucket's live `items.limit` returned by the scan (defaults above: `Doing` 1, `Wait for Review` 2, `Blocked` 2).

## Read-Only Context Load vs. Execution Boundary (`拉取 / 查看 / 同步上下文`)
- **Pulling/loading a card is strictly read-only by default.** On requests like `"从 vikunja 拉取 #N"`, `"拉取 #N"`, `"看看 #N"`, or `"加载 #N 上下文"` without explicit start/move instructions, **never mutate Vikunja, edit repository files, or start coding**—even if the card is already in `Doing`:
  1. Scan the board with skeleton `fields` (see MCP Access), then read only the target card's `description` (`tasks_read`) and latest 5 comments (`task_comments_list`).
  2. If comments cite a branch, commit, or worktree, run read-only Git checks (`git status`, `HEAD`, `git worktree list`) to verify local state.
  3. Summarize status, contract, latest timeline comment, and local Git state, then **stop and wait** for explicit next instructions.
- Mutate board state (Workflow 2) or edit code only on an explicit start, claim, continue, rework, or `run-task` instruction.

## Lifecycle Transitions

### 1. 定稿入库 (`-> Inbox [refined]` / `Commit to do`)
*(For codebase-grounded design exploration and Q&A from a raw card or idea, use [refine-task](../refine-task/SKILL.md).)*
1. Read [card-contract.md](./references/card-contract.md). Draft `title` + Markdown `description` in chat and wait for explicit user confirmation before any write.
2. Create (`tasks_create`) or update (`tasks_update`) in `Work` (`format: "markdown"`).
3. If in `Inbox`, attach `refined` (`task_labels_create`) and keep in `Inbox` unless the user explicitly asked to commit it. (If already in `Commit to do`, keep in place without `refined`.)
4. On explicit scheduling request only: verify `Commit to do` `< 3`, move via `task_bucket_update`, and detach `refined` via `task_labels_delete`.

### 2. 开工与返工 (`-> Doing`, default WIP=1)
*(Enter only on explicit start/move/resume/rework intent—never on read-only pulls. Use [run-task](../run-task/SKILL.md) only when explicitly asked to execute end-to-end.)*
1. Scan `Work` buckets and locate the target task. If it lacks `DoR`/`DoD`, run [refine-task](../refine-task/SKILL.md) (or Workflow 1) first.
2. Check `Doing` against its live `items.limit` (default `1`):
   - **If full (`count >= limit`):**
     - Execute a single-sequence swap **only** if the user already specified both the disposition/blocker for an active card and the next card (verify destination `count < limit`, update `## Blocked` + append `**Handoff**` if substantive progress exists, move the active card out, then move the new card in).
     - Otherwise stop, show the current `Doing` card(s), and ask whether to move one to `Wait for Review`, `Blocked` (with reason), `Delivered`, or `Commit to do`.
   - **Once a slot is open (`count < limit`):** Detach `refined` if attached; remove `## Blocked` if resuming from `Blocked`; move into `Doing` (`task_bucket_update`); read target `description` + latest 5 comments (`task_comments_list`) and verify against local Git state. Adopt the contract (if the user only asked to move the card without coding, summarize and wait).
3. **Explicit resume or in-place review fix:** On explicit resume of an active `Doing` card, read target `description` + latest 5 comments, verify local Git state, and resume without moving the card. For targeted review-fix iterations on a card already in `Wait for Review`, apply fixes and update comments in place without bouncing `Wait for Review -> Doing -> Wait for Review` unless the user asks to move it or triggers a full multi-stage rework.

### 3. 提交待审 (`-> Wait for Review`, default WIP=2)
1. Verify all `## DoD` deliverables, validation checks, and clean task-branch state. Keep `## DoD` unchecked (`- [ ]`).
2. Strip any leftover `## Blocked` section (`tasks_update`, preserving `DoR`/`设计方案`/`DoD`).
3. Append `**Ready for Review**` per [comments.md](./references/comments.md) (no preview prompt).
4. Move to `Wait for Review` if `count < limit`; if full, leave in `Doing` and note capacity in chat.

### 4. 阻塞挂起 (`-> Blocked`, default WIP=2)
1. Require a concrete blocker reason (ask if unstated) and verify `Blocked` `count < limit` (if full, list current blocked cards and ask how to free a slot).
2. Prepend/update `## Blocked` at the top of `description` (`tasks_update`, preserving other sections) and move to `Blocked`.
3. If substantive code or investigation progress exists, append `**Handoff**` per [comments.md](./references/comments.md).

### 5. 完成交付 (`-> Delivered`)
1. Locate the accepted card (typically `Wait for Review` or `Doing`). **Never deliver a PR-backed task merely because a PR was opened**—wait until merged or explicitly accepted.
2. Check off satisfied `## DoD` items (`- [x]`) and strip any leftover `## Blocked` (`tasks_update`).
3. Move to `Delivered` (`task_bucket_update`, sets `done = true`) and append `**Delivered**` per [comments.md](./references/comments.md).
4. For retroactive backfill (`Delivered` / `"done"` or `Doing`), see [card-contract.md](./references/card-contract.md).

## MCP Access & Lean Payload Contract

Use the connected Vikunja MCP server through the current harness's tool interface. Never bypass MCP by reading credentials or calling REST directly; report missing server, tool, or authorization instead.

### ID Resolution & Two-Step Lean Fetch
1. **Resolve IDs dynamically:** Never hardcode project, view, bucket, task, or label IDs across servers. Resolve `#N` / `任务 N` on `Work` against project-scoped `index` first (fall back to global `id` only if no `index` matches; confirm if ambiguous). Always report tasks as `#<index> (ID <id>)`—never substitute the raw global `id` as `#<id>` in follow-up replies.
2. **Step 1 — Skeleton board scan (mandatory):**
   - Always pass `fields` on list/read calls and never fetch `tasks.description` during a board scan.
   - On `project_view_buckets_tasks_list`, default to `filter: "done = false"` (omit only when explicitly searching archived `Delivered` cards) and **always prefix paths with `items.`** (omitting `items.` silently returns `{}`).
   - Reuse `refined`'s `labels.id` from the scan when already present instead of calling `labels_list`.
3. **Step 2 — Single-card detail read:** Fetch full `description` only for the target `task` via `tasks_read` with `fields`, and fetch comments via `task_comments_list` (`order_by: "desc"`, `per_page: 5`, `fields`). **Never use `expand: ["comments"]`** (unbounded).
4. **Exact call envelopes (`do_action`, `find_action`, single-task tools):**
   - `do_action` requires `{ action: "<op>", arguments: { ... } }` (`additionalProperties: false`—put every operation key including `fields` inside `arguments`, never at top level or under `args`/`params`).
   - `find_action` takes `{ action: "<op>" }` or `{ resource: "<prefix>" }` (never `query`/`name`); call it only if the server rejects arguments or for unlisted actions.
   - Single-task tools (`tasks_read`, `tasks_update`, `task_comments_list`, `task_comments_create`) take `task` (int), never `id` or `task_id`.

### Verified Operation Reference

*(For `do_action` rows below, pass the listed keys inside `arguments: { ... }` alongside `action: "<op>"`.)*

| Purpose | Call | Exact Arguments & Recommended `fields` |
| :--- | :--- | :--- |
| Find `Work` project & `Kanban` view IDs | `projects_list` | `fields: ["id", "title", "views.id", "views.title", "views.view_kind"]` |
| Scan board buckets & active tasks | `do_action` `project_view_buckets_tasks_list` | `project` (int), `view` (int), `filter: "done = false"` (omit only for `Delivered` lookup), `fields: ["items.id", "items.title", "items.limit", "items.count", "items.tasks.id", "items.tasks.index", "items.tasks.title", "items.tasks.done", "items.tasks.labels.id", "items.tasks.labels.title"]` *(must use `items.` prefix)* |
| Read single task contract | `tasks_read` | `task` (int), `format: "markdown"`, `fields: ["id", "index", "title", "description", "done", "bucket_id", "labels.id", "labels.title"]` |
| List recent comments | `task_comments_list` | `task` (int), `format: "markdown"`, `order_by: "desc"`, `per_page: 5`, `fields: ["id", "comment", "created"]` |
| Create / update task | `tasks_create` / `tasks_update` | Create: `project`, `title`, `description`, `format: "markdown"`; Update: `task`, changed `title`/`description`, `format: "markdown"` |
| Append timeline comment | `task_comments_create` | `task` (int), `comment`, `format: "markdown"` |
| Move task across buckets | `do_action` `task_bucket_update` | `project` (int), `view` (int), `bucket` (int), `task_id` (int) |
| Resolve / create `refined` label | `labels_list` / `labels_create` | `labels_list` with `fields: ["id", "title"]` (skip if `refined` ID already seen in scan); create only if absent |
| Attach / detach label | `do_action` `task_labels_create` / `task_labels_delete` | Attach: `task` (int), `label_id` (int) *(fails if already attached)*; Detach: `task` (int), `label` (int) *(not `label_id`)* |

Check tool results for errors even when the call completes. On a transient MCP connection or authentication error, retry the read-only call once before reporting an outage. After a failed or uncertain mutation, reread the affected task and board before retrying; never blindly replay writes or claim a partial transition succeeded.
