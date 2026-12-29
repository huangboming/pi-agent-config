---
name: merge-pr
description: Wait for CI checks on an open GitHub pull request, merge it once green (defaulting to squash), and hand off to finish-task. Use only when the user explicitly asks to merge a PR—never run automatically.
---

# Merge PR

Monitor CI checks on an open GitHub pull request, merge it once all checks and merge gates pass, and immediately hand off to [finish-task](../finish-task/SKILL.md) for repository cleanup and Vikunja delivery.

## Hard Invariants

- **Human-gated only:** Execute only when the user explicitly requests merging a PR (e.g., `merge-pr`, "等 CI 过了合入并 finish task"). Never trigger automatically after [create-pr](../create-pr/SKILL.md) without explicit merge authorization, and never merge when only asked to check PR or CI status.
- **Fail-closed on CI or review blockers:** If any CI check fails, cancels, or times out—or if the PR is a draft, has merge conflicts, has `CHANGES_REQUESTED`, lacks required approvals, or is behind a required up-to-date base—**stop and report**. Never edit code, commit, push, mark a draft PR ready (`gh pr ready`), bypass protections (`--admin`), or proceed to `finish-task` without explicit user direction.
- **No `--auto` and no `--delete-branch`:** Never pass `--auto` (this workflow must observe an actual `MERGED` state before closing). Never pass `--delete-branch` to `gh pr merge`—it attempts local checkout/branch deletion that breaks linked worktrees (`<main-repo>/.agents/worktrees/<slug>`); leave all local worktree and branch cleanup to [finish-task](../finish-task/SKILL.md) and rely on repository settings for remote branch cleanup.
- **Head SHA integrity:** Verify that any local task branch matches the PR's `headRefOid` before waiting, and re-verify `headRefOid` is unchanged after CI finishes before merging.

## Workflow

### 1. Resolve Target PR & Pre-Merge Gate
1. Verify GitHub CLI auth (`gh auth status`; stop if unauthenticated).
2. Resolve the target PR from:
   - An explicit PR number or URL in the user's request; or
   - The current branch or linked task worktree (`gh pr list --head <branch> --state all --json number,url,state,isDraft,headRefName,headRefOid,baseRefName`); or
   - When invoked from `<main-repo>` on the default branch without branch context, match the active linked worktree or Vikunja `Wait for Review` / `Doing` card via [vikunja](../vikunja/SKILL.md). Ask one focused question if multiple open PRs match ambiguously.
3. Inspect the PR (`gh pr view <pr> --json number,url,state,isDraft,headRefName,headRefOid,baseRefName,mergeable,mergeStateStatus,reviewDecision,mergeCommit`):
   - If `state == "MERGED"`: skip waiting and merging; proceed directly to Step 4.
   - If `state != "OPEN"` (e.g., `CLOSED`): report state and stop.
   - Stop and report without waiting if `isDraft == true`, `mergeable == "CONFLICTING"`, `mergeStateStatus == "DIRTY"`, `reviewDecision` is `"CHANGES_REQUESTED"` or `"REVIEW_REQUIRED"`, or `mergeStateStatus == "BEHIND"` when base-branch up-to-date checks block merging.
4. If a local branch or linked worktree exists for `headRefName`, verify `git status --short` has no dirty tracked edits and `git rev-parse <headRefName>` matches `headRefOid`. Stop and report if unpushed commits or uncommitted changes exist.

### 2. Wait for CI Checks
1. Inspect checks (`gh pr checks <pr>`). If no checks appear right after a push, wait briefly (a few seconds, up to ~30s) and re-check to distinguish queued CI registration from repositories with no configured checks.
2. Monitor checks until completion with `gh pr checks <pr> --watch --fail-fast`, using a bounded wait (e.g., 15–20 minutes).
3. Handle outcomes:
   - **Failure or cancellation (any check):** Fetch bounded failure context (`gh run view <run-id> --log-failed | tail -n 120`, or filter to the failing job first so large CI logs do not flood context), report the failing check name, URL, and key error lines, and **stop** (do not merge, edit code, push, or run `finish-task`, even for a non-required check unless the user explicitly authorized ignoring it).
   - **Timeout while pending:** Report the pending check names and URLs and **stop**.
   - **All green (or no checks configured, noted explicitly):** Proceed to Step 3.

### 3. Re-Verify & Merge PR
1. Re-fetch `gh pr view <pr> --json state,isDraft,headRefOid,mergeable,mergeStateStatus,reviewDecision`. Confirm `state == "OPEN"`, `isDraft == false`, no new blockers, and `headRefOid` still matches Step 1 (stop and report if new commits landed during CI wait).
2. Choose the merge strategy in strict order:
   1. Strategy explicitly requested by the user (`--squash`, `--merge`, `--rebase`);
   2. Target repository rule in `AGENTS.md` or `.agents/create-pr.md` (if present);
   3. Query `gh repo view --json mergeCommitAllowed,squashMergeAllowed,rebaseMergeAllowed`: default to `--squash` when `squashMergeAllowed` is `true`; otherwise use the sole allowed method (or ask one focused question if `--squash` is disallowed and both merge and rebase are allowed without repository guidance).
3. Merge via `gh pr merge <pr> <strategy>` (without `--delete-branch`, `--auto`, or `--admin`).
4. Confirm actual merge completion via `gh pr view <pr> --json state,mergeCommit,headRefOid`:
   - If `state != "MERGED"` (e.g., queued in a GitHub Merge Queue), monitor briefly until `MERGED`; if still queued after timeout, report the queued state and **stop without running `finish-task`**.

### 4. Hand Off to `finish-task`
Once `state == "MERGED"` is confirmed, execute [finish-task](../finish-task/SKILL.md) to sync `<main-repo>`, clean up the linked worktree and local branch, distill any durable `AGENTS.md` guidance, deliver the Vikunja card, and report the final summary.
