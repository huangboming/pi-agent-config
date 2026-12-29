# Vikunja Lifecycle Transitions (`Work`)

Read this reference when moving cards across columns or enforcing WIP-limit transitions on the `Work` board. Use the lean MCP protocol in [SKILL.md](../SKILL.md).

## 1. 定稿入库 (`-> Inbox [refined]` / `Commit to do`)
*(For codebase-grounded design exploration and Q&A from a raw card or idea, use [refine-task](../../refine-task/SKILL.md).)*
1. Read [card-contract.md](./card-contract.md). Draft `title` + Markdown `description` in chat and wait for explicit user confirmation before any write.
2. Create (`tasks_create`) or update (`tasks_update`) in `Work` (`format: "markdown"`).
3. If in `Inbox`, attach `refined` (`task_labels_create`) and keep in `Inbox` unless the user explicitly asked to commit it. (If already in `Commit to do`, keep in place without `refined`.)
4. On explicit scheduling request only: verify `Commit to do` `< 3`, move via `task_bucket_update`, and detach `refined` via `task_labels_delete`.

## 2. 开工与返工 (`-> Doing`, default WIP=1)
*(Enter only on explicit start/move/resume/rework intent—never on read-only pulls. Use [run-task](../../run-task/SKILL.md) only when explicitly asked to execute end-to-end.)*
1. Scan `Work` buckets and locate the target task. If it lacks `DoR`/`DoD`, run [refine-task](../../refine-task/SKILL.md) (or Workflow 1) first.
2. Check `Doing` against its live `items.limit` (default `1`):
   - **If full (`count >= limit`):**
     - Execute a single-sequence swap **only** if the user already specified both the disposition/blocker for an active card and the next card (verify destination `count < limit`, update `## Blocked` + append `**Handoff**` if substantive progress exists, move the active card out, then move the new card in).
     - Otherwise stop, show the current `Doing` card(s), and ask whether to move one to `Wait for Review`, `Blocked` (with reason), `Delivered`, or `Commit to do`.
   - **Once a slot is open (`count < limit`):** Detach `refined` if attached; remove `## Blocked` if resuming from `Blocked`; move into `Doing` (`task_bucket_update`); read target `description` + latest 5 comments (`task_comments_list`) and verify against local Git state. Adopt the contract (if the user only asked to move the card without coding, summarize and wait).
3. **Explicit resume or in-place review fix:** On explicit resume of an active `Doing` card, read target `description` + latest 5 comments, verify local Git state, and resume without moving the card. For targeted review-fix iterations on a card already in `Wait for Review`, apply fixes and update comments in place without bouncing `Wait for Review -> Doing -> Wait for Review` unless the user asks to move it or triggers a full multi-stage rework.

## 3. 提交待审 (`-> Wait for Review`, default WIP=2)
1. Verify all `## DoD` deliverables, validation checks, and clean task-branch state. Keep `## DoD` unchecked (`- [ ]`).
2. Strip any leftover `## Blocked` section (`tasks_update`, preserving `DoR`/`设计方案`/`DoD`).
3. Append `**Ready for Review**` per [comments.md](./comments.md) (no preview prompt).
4. Move to `Wait for Review` if `count < limit`; if full, leave in `Doing` and note capacity in chat.

## 4. 阻塞挂起 (`-> Blocked`, default WIP=2)
1. Require a concrete blocker reason (ask if unstated) and verify `Blocked` `count < limit` (if full, list current blocked cards and ask how to free a slot).
2. Prepend/update `## Blocked` at the top of `description` (`tasks_update`, preserving other sections) and move to `Blocked`.
3. If substantive code or investigation progress exists, append `**Handoff**` per [comments.md](./comments.md).

## 5. 完成交付 (`-> Delivered`)
1. Locate the accepted card (typically `Wait for Review` or `Doing`). **Never deliver a PR-backed task merely because a PR was opened**—wait until merged or explicitly accepted.
2. Check off satisfied `## DoD` items (`- [x]`) and strip any leftover `## Blocked` (`tasks_update`).
3. Move to `Delivered` (`task_bucket_update`, sets `done = true`) and append `**Delivered**` per [comments.md](./comments.md).
4. For retroactive backfill (`Delivered` / `"done"` or `Doing`), see [card-contract.md](./card-contract.md).
