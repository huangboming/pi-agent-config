---
name: finish-task
description: Close the current task, reconcile repository state, update AGENTS.md, and deliver on Vikunja without planning the next task.
---

Close the current task without selecting or starting another task.

Success means:

- Confirm the task's completion state from available evidence; do not claim completion while a material blocker remains.
- If the current task's PR is confirmed merged on the remote, detect the repository's default branch, update it with a fast-forward-only pull, check `git rev-list --left-right --count <default>...origin/<default>` (explicitly reporting any remaining local ahead/diverged commits as unresolved rather than claiming a clean sync), and safely remove the merged local task branch. If no remote PR was used and the local task branch is already merged into the local default branch (or the user explicitly requested merging it locally now), check out the default branch cleanly (fast-forward/merge locally only when explicitly requested) and safely remove the merged local task branch (`git branch -d`). For accepted non-mergeable spike/experiment tasks (where `DoD` is an investigation or report rather than a merged branch), do not merge the branch—confirm findings are persisted and remove any temporary branch only if the user explicitly requests it. Otherwise, do not merge, switch, or delete branches. Never guess merge state or push changes.
- Review the conversation and repository for durable guidance that should travel with the repository, and make the smallest useful update to `AGENTS.md`. Do not record behavior already expressed by code or documentation, temporary implementation details, or easy-to-rediscover facts.
- Deduplicate new knowledge and update or retire stale guidance rather than appending contradictions. Never record credentials, account data, or other sensitive information.
- Preserve the repository's existing `AGENTS.md` tracking policy. Do not change ignore/tracking state, stage, commit, create a PR, or push knowledge updates.
- Inspect the `Wait for Review` and `Doing` buckets on the Vikunja `Work` Kanban board (`format: "markdown"`). If either bucket contains the task completed and accepted in this session (ask one focused question if multiple cards could match ambiguously), update its Markdown `description` to check off satisfied `## DoD` items (`- [x]`), remove any leftover `## Blocked` section, move it to `Delivered`, append a concise `**Delivered**` comment (`format: "markdown"`) with the PR/commit locator, verification evidence, and any notable trade-offs or deferred follow-ups, and report it as `#<index> (ID <id>)`; if neither bucket holds a matching task, leave Vikunja untouched and briefly note that no card was linked (so the user can ask to backfill `Delivered` if desired).
- Report the completion status, repository actions, Vikunja delivery status (if applicable), knowledge changes, remaining workspace changes, and blockers concisely.

Do not recommend, prioritize, select, or begin the next task.
