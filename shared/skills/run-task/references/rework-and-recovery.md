# Run Task — Rework, Resume & Circuit Breakers

Read this reference when resuming a `Doing` or `Blocked` task, applying `Wait for Review` feedback, or escalating a circuit breaker.

## Resuming an Existing Branch / Worktree (`Doing` / `Blocked` / `Wait for Review` Rework)
1. Locate the task branch and worktree path from the latest Vikunja timeline comments and `git worktree list --porcelain`.
2. Reuse the existing linked worktree after verifying `git status --short` and `HEAD`, or attach `<main-repo>/.agents/worktrees/<slug>` via `git -C <main-repo> worktree add <worktree-path> <branch>`.
3. Stop and report if the branch is checked out in `<main-repo>` (unless explicitly authorized) or if the worktree contains unexpected dirty edits contradicting the latest comment.
4. On rework from `Wait for Review`, inspect any recent `**Review Feedback**` comment and read its referenced `.agents/reviews/<file>.md` report (if present), verifying every finding against `<worktree-path>`'s current `HEAD` before incorporating blocking fixes. Every post-handoff rework round must end on a clean commit.

## Cross-Resume Review Convergence
- Inspect recent Vikunja comments for prior adversarial review rounds before launching a new review.
- When resuming from a review-triggered `Blocked` state, fix the handed-off findings and run **at most 1 scoped verification review** on `<prev-handoff-sha>..HEAD` instead of resetting a fresh 2-round cycle.

## Circuit Breaker Escalation (`Doing` -> `Blocked`)
When any circuit breaker in [SKILL.md](../SKILL.md) trips:
1. Preserve committed work in `<worktree-path>` (do not discard commits or force-clean).
2. Execute [lifecycle.md](../../vikunja/references/lifecycle.md) Workflow 4 (`## Blocked` at top of `description` + `**Handoff**` per [comments.md](../../vikunja/references/comments.md) with exact branch, worktree path, Git state, and root cause).
3. Move to `Blocked` if `count < limit` (default `2`); if `Blocked` is full, leave the card in `Doing` and note capacity explicitly.
4. Report the blocker concisely in chat and stop.
