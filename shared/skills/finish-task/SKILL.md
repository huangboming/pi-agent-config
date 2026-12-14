---
name: finish-task
description: Close the current task, reconcile repository state, update AGENTS.md, and deliver on Vikunja without planning the next task.
---

# Finish Task

Close the current task cleanly without recommending, prioritizing, selecting, or starting another task.

## 1. Verify Completion State
- Confirm completion from directly observed evidence; do not claim completion while a material blocker remains. Never guess merge state or push changes.

## 2. Reconcile Repository & Clean Worktree
Resolve `<main-repo>` (parent of `git rev-parse --path-format=absolute --git-common-dir`), detect the default branch, and inspect `git worktree list --porcelain` for any linked worktree attached to the task branch (e.g., `<main-repo>/.agents/worktrees/<slug>`).

- **Clean branch/worktree removal rule (shared):** If the task branch is checked out in a linked worktree, verify `git -C <worktree-path> status --short` is empty first (stop and report if dirty—never `--force` remove), run `git -C <main-repo> worktree remove <worktree-path>`, then `git -C <main-repo> branch -d <branch>`. Otherwise delete directly via `git -C <main-repo> branch -d <branch>`.
- **Case A — Remote PR confirmed merged:**
  1. Ensure `<main-repo>` is cleanly on the default branch (switch from the merged task branch if checked out there; stop and report if `<main-repo>` is on an unrelated branch).
  2. Run a fast-forward-only pull on the default branch and check `git rev-list --left-right --count <default>...origin/<default>` (report any remaining local ahead/diverged commits as unresolved rather than claiming a clean sync).
  3. Clean up the merged task branch/worktree using the shared removal rule above.
- **Case B — No remote PR; local task branch already merged (or user explicitly asked to merge locally now):**
  - Ensure `<main-repo>` is cleanly on the default branch (fast-forward/merge locally only when explicitly requested) and apply the shared removal rule above.
- **Case C — Accepted non-mergeable spike/experiment (`DoD` is an investigation/report):**
  - Do not merge the branch; confirm findings are persisted, and remove any clean linked worktree or temporary branch only if the user explicitly requests it.
- **Case D — All other states:** Do not merge, switch, or delete branches or worktrees.

## 3. Distill Durable Repository Knowledge (`AGENTS.md`)
- Review the session and repository for durable guidance that should travel with the repo, and make the smallest useful update to `<main-repo>/AGENTS.md` (never write into a worktree being removed).
- Omit behavior already clear from code/docs, temporary details, easy-to-rediscover facts, and any secrets/credentials. Deduplicate and update/retire stale guidance rather than appending contradictions.
- Preserve existing `AGENTS.md` tracking policy: do not change ignore/tracking state, stage, commit, open a PR, or push knowledge updates.

## 4. Deliver on Vikunja
- Follow [vikunja](../vikunja/SKILL.md) (lean board scan & Workflow 5) and [comments.md](../vikunja/references/comments.md) (`**Delivered**`).
- Check `Wait for Review` and `Doing` on `Work` (ask one focused question if multiple cards match ambiguously).
- If a matching accepted card exists: check off satisfied `## DoD` (`- [x]`), strip any leftover `## Blocked`, move to `Delivered`, append `**Delivered**`, and report `#<index> (ID <id>)`.
- If neither bucket holds a matching card: leave Vikunja untouched and note that no card was linked (so the user can ask to backfill `Delivered` if desired).

## 5. Final Report & Stop
Report concisely: completion status, repository actions, Vikunja delivery status, `AGENTS.md` changes, remaining workspace changes, and any blockers. Do not suggest or start the next task.
