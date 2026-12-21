---
name: finish-task
description: Close the current task, reconcile repository state, update AGENTS.md, and deliver on Vikunja without planning the next task.
---

# Finish Task

Close the current task cleanly without recommending, prioritizing, selecting, or starting another task.

## 1. Identify Task & Verify Completion State
- Resolve `<main-repo>` (parent of `git rev-parse --path-format=absolute --git-common-dir`), detect the default branch, and inspect `git worktree list --porcelain`.
- Scan `Wait for Review` and `Doing` on Vikunja `Work` via [vikunja](../vikunja/SKILL.md) (lean skeleton scan; ask one focused question if multiple cards match ambiguously).
- Determine the task branch and any linked worktree from session context; if missing (e.g., running in a fresh session from `<main-repo>` on the default branch), read the matched card's latest comments (`**Ready for Review**` / `**Stage Checkpoint**` / `**Handoff**`) and cross-check against `git worktree list --porcelain` (matching both attached `<branch>` and known `<main-repo>/.agents/worktrees/<slug>` paths in case a worktree was left detached).
- Confirm completion from directly observed evidence (e.g., PR merge state via `gh pr view <pr-or-branch> --json state,headRefOid,mergeCommit` or `gh pr list --head <branch> --state merged`, local Git history, and validation results); do not claim completion while a material blocker remains. Never guess merge state or push changes.

## 2. Reconcile Repository & Clean Worktree
- **Clean worktree & branch removal rule (shared):**
  1. If a linked worktree exists for the task (attached to `<branch>` or detached at the task's known `<worktree-path>`), verify `git -C <worktree-path> status --short` is empty first (stop and report if dirty—never `--force` remove), then remove it via `git -C <main-repo> worktree remove <worktree-path>` and remove `<main-repo>/.agents/worktrees` via `rmdir` if it is now empty.
  2. If `<branch>` still exists locally, delete it via `git -C <main-repo> branch -d <branch>`. Only if `-d` fails because a confirmed-merged remote PR used squash/rebase merge (or `<main-repo>` could not sync the default branch)—and `git -C <main-repo> rev-parse <branch>` matches the merged PR's `headRefOid` (no unpushed local commits)—delete via `git -C <main-repo> branch -D <branch>`. Never run `branch -D` when unmerged or unpushed local commits exist.
- **Case A — Remote PR confirmed merged (`state == "MERGED"`):**
  1. Sync `<main-repo>` when safe: if `<main-repo>` has the merged task branch checked out, switch cleanly to the default branch first (stop and report if dirty). When `<main-repo>` is cleanly on the default branch, run `git -C <main-repo> pull --ff-only` and check `git -C <main-repo> rev-list --left-right --count <default>...origin/<default>` (report any remaining local ahead/diverged commits as unresolved rather than claiming a clean sync). If `<main-repo>` is on an unrelated branch or has unrelated local edits, leave `<main-repo>` untouched and explicitly report its current branch name and why default-branch sync was skipped.
  2. Clean up the merged task's linked worktree and local branch using the shared removal rule above—do not let an unrelated branch or dirty state in `<main-repo>` block cleaning an independent, clean linked worktree.
- **Case B — No remote PR; local task branch already merged (or user explicitly asked to merge locally now):**
  - Ensure `<main-repo>` is cleanly on the default branch (fast-forward/merge locally only when explicitly requested) and apply the shared removal rule above.
- **Case C — Accepted non-mergeable spike/experiment (`DoD` is an investigation/report):**
  - Do not merge the branch; confirm findings are persisted, and remove any clean linked worktree or temporary branch only if the user explicitly requests it.
- **Case D — All other states:** Do not merge, switch, or delete branches or worktrees; explicitly report why the branch/worktree was retained (e.g., unmerged local task branch awaiting explicit merge or PR).

## 3. Distill Durable Repository Knowledge (`AGENTS.md`)
- Review the session and repository for durable guidance that should travel with the repo, and make the smallest useful update to `<main-repo>/AGENTS.md` (never write into a worktree being removed).
- Omit behavior already clear from code/docs, temporary details, easy-to-rediscover facts, and any secrets/credentials. Deduplicate and update/retire stale guidance rather than appending contradictions.
- Preserve existing `AGENTS.md` tracking policy: do not change ignore/tracking state, stage, commit, open a PR, or push knowledge updates.

## 4. Deliver on Vikunja
- Follow [vikunja](../vikunja/SKILL.md) (Workflow 5) and [comments.md](../vikunja/references/comments.md) (`**Delivered**`).
- Using the matching accepted card resolved in Step 1: check off satisfied `## DoD` (`- [x]`), strip any leftover `## Blocked`, move to `Delivered`, append `**Delivered**`, and report `#<index> (ID <id>)`.
- If neither `Wait for Review` nor `Doing` holds a matching card: leave Vikunja untouched and note that no card was linked (so the user can ask to backfill `Delivered` if desired).

## 5. Final Report & Stop
Report concisely: completion status, repository actions (explicitly listing removed or retained worktree paths/branches and `<main-repo>` sync status), Vikunja delivery status, `AGENTS.md` changes, remaining workspace changes, and any blockers. Do not suggest or start the next task.
