---
name: create-pr
description: Prepare, verify, preview, and submit or sync a GitHub pull request following repository conventions and CHANGELOG rules.
---

# Create PR

Prepare and submit a clean, reviewable GitHub pull request—or sync an existing PR with its base branch—while honoring repository-specific gates in `AGENTS.md` and never pushing, creating, or merging without explicit confirmation.

## Hard Invariants

- **Never PR from the default branch:**
  - Confirm the target is a dedicated task branch (not `main`/`master`).
  - If invoked from a main checkout on `main`/`master` for a task branch in a linked worktree (e.g., `<repo>/.agents/worktrees/<slug>`), run all checks, optional `CHANGELOG`/doc commits, and push commands inside that linked worktree without switching the main checkout's branch.
  - Otherwise, if on the default branch or if unrelated dirty files exist in the target worktree, stop and report instead of mutating Git state.
- **Repository instructions first:** Read the target repository's `AGENTS.md`, plus optional `.github/pull_request_template.md` and `.agents/create-pr.md` (if present), and inspect recent PR/commit history before preparing the PR so project-specific gates, target branches, templates, and doc requirements (e.g., `DESIGN.md`) are loaded on demand without bloating `AGENTS.md`.
- **No duplicate PRs:** Check existing open PRs for the current branch (`gh pr list --head <branch>`) before proposing `gh pr create`.
- **Explicit confirmation before remote mutations:** Never run `git push`, force-push, `gh pr create`, `gh pr edit`, or `gh pr merge` until the user approves the preview (unless the user already explicitly authorized immediate submission/merge in the request).
- **Honest validation:** Never skip or hide failing checks. Reuse validation that already passed after the last related modification rather than redundantly re-running identical suites.
- **Verification evidence only:** The PR body `## Verification` section records reproducible commands, results, unavailable gates, and cross-repository prerequisites only. Keep internal workflow artifacts—adversarial review rounds, reviewer model or thinking settings, and session notes—in task timeline comments and chat instead of copying handoff summaries into the PR body.

## Workflow

### 1. Inspect Branch, Conflicts & Repo Gates
1. Verify GitHub CLI auth (`gh auth status`; stop if unauthenticated).
2. Check `git status --short`, current branch, default/base branch, upstream tracking state (plan `git push -u origin <branch>` if no upstream, `git push` if tracking `origin/<branch>` and not behind/diverged; block on other diverged upstream states), and commits ahead (`git log --oneline <base>..HEAD`). Block on empty diff (`git diff --name-only origin/<base>...HEAD`).
3. Refresh remote base metadata (`git fetch origin <base> --quiet`) and check whether merging into `origin/<base>` is clean (`git merge-tree --write-tree --quiet origin/<base> HEAD`). If conflicts exist, report them and ask whether to sync/rebase first.
4. Check for an existing open PR for this branch (`gh pr list --head <branch> --state open --json number,title,url,baseRefName`).
5. Inspect repository `AGENTS.md`, optional `.github/pull_request_template.md`, optional `.agents/create-pr.md`, and changed paths to determine:
   - Whether this branch uses a special PR contract (e.g., `release/<version>` defined in `.agents/create-pr.md`);
   - Whether `CHANGELOG.md` exists and needs an entry for user-facing/notable changes (skip and state why for repos without a changelog, internal-only chores, or experimental draft spikes where the user opts out);
   - Whether repository-specific docs (e.g., `DESIGN.md`, API/README docs) need updates, whether newly introduced runtime/state files are covered by `.gitignore`, and whether major architectural or contract changes merit a concise `## Design Decisions` section in the PR body;
   - Required validation commands for the full branch diff.

### 2. Finalize CHANGELOG, Docs & Validation
1. If `CHANGELOG.md` or required docs need updating, make the minimal accurate update and commit it locally following [commit](../commit/SKILL.md) (explicit path staging, staged diff review, no unrelated edits) before Step 3—do not pause separately to confirm the local CHANGELOG/doc commit.
2. Run any remaining required validation checks for the branch diff plus `git diff --check <base>...HEAD`. Stop and report if a required check fails.

### 3. Preview & Confirm Before Push
- **Always pause at preview by default:** General sign-offs (e.g., "我 review 过没问题，可以继续推进", "可以准备 PR", "可以直接 create pr") authorize preparing up to this preview only—wait for explicit confirmation before pushing or creating the PR.
- **Skip preview only on explicit push/submit authorization:** e.g., "直接 push 提 PR", "直接提交 PR（不用预览）", or "提交完 PR 等 CI 过了合入".

Include in the concise chat preview:
- **Branch & mode:** `<head>` -> `<base>` (`ready` vs `--draft`; default to `--draft` for exploratory/experimental changes)
- **PR title & body:** English unless repository conventions specify otherwise; Conventional Commit title (`<type>(optional-scope): <summary>`, max 72 chars). Follow `.github/pull_request_template.md` or `.agents/create-pr.md` when present; otherwise use `## Summary`, `## Problem`, `## Proposed Solution`, `## Key Changes`, and `## Verification` (exact commands and results).
- **CHANGELOG / docs status:** Updated commit hash or explicit reason skipped
- **Commands to run:** Exact `git push` and `gh pr create` (or `gh pr edit`) commands

### 4. Push & Create / Update PR
Once confirmed:
1. Push the branch safely (never force-push unless explicitly approved in a sync/rebase flow), write the approved body to a temporary file, and create or update the PR via `gh pr create --base <base> --head <branch> --title "<title>" --body-file <file>` (adding `--draft` when requested) or `gh pr edit`. Delete the temporary file on success; keep and report it on failure.
2. Immediately verify live PR mergeability via `gh pr view <pr> --json url,state,headRefOid,mergeable,mergeStateStatus` (surfacing `CONFLICTING` / `DIRTY` right away if `<base>` moved after Step 1). Report the PR URL, head SHA, and mergeability state concisely, then **stop** unless the user explicitly requested post-PR CI merge handoff below.

## Optional Flows (Explicit Request Only)

- **Sync / resolve PR conflicts:** When asked to update a PR against a newer base branch, fetch `origin/<base>`, rebase or merge per repository convention, resolve conflicts minimally, re-run affected validation, and confirm before pushing (`git push --force-with-lease` if history was rewritten, unless explicitly authorized).
- **Wait for CI, merge & close (`merge-pr`):** Only when the user explicitly requests merging once CI passes (e.g., "提交 PR，等 CI 过了就合入，然后 finish task"), hand off to [merge-pr](../merge-pr/SKILL.md) after creating or updating the PR.
