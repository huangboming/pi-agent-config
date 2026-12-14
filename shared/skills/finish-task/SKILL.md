---
name: finish-task
description: Close the current task, reconcile repository state, update AGENTS.md, and deliver on Vikunja without planning the next task.
---

Close the current task without selecting or starting another task.

Success means:

- Confirm the task's completion state from available evidence; do not claim completion while a material blocker remains.
- If the current task's PR is confirmed merged, detect the repository's default branch, update it with a fast-forward-only pull, and safely remove the merged local task branch. Otherwise, do not switch or delete branches. Never guess merge state or push changes.
- Review the conversation and repository for durable guidance that should travel with the repository, and make the smallest useful update to `AGENTS.md`. Do not record behavior already expressed by code or documentation, temporary implementation details, or easy-to-rediscover facts.
- Deduplicate new knowledge and update or retire stale guidance rather than appending contradictions. Never record credentials, account data, or other sensitive information.
- Preserve the repository's existing `AGENTS.md` tracking policy. Do not change ignore/tracking state, stage, commit, create a PR, or push knowledge updates.
- If the `Doing` bucket on the Vikunja `Work` Kanban board contains the task completed in this session, update its Markdown `description` to check off satisfied `## DoD` items (`- [x]`), remove any leftover `## Blocked` section, move it to `Delivered`, and append a concise `**Delivered**` comment (`format: "markdown"`) with the PR/commit locator, verification evidence, and any notable trade-offs or deferred follow-ups; if `Doing` is empty or holds an unrelated task, leave Vikunja untouched.
- Report the completion status, repository actions, Vikunja delivery status (if applicable), knowledge changes, remaining workspace changes, and blockers concisely.

Do not recommend, prioritize, select, or begin the next task.
