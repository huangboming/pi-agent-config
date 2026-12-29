---
name: create-pr
description: Prepare, verify, preview, and submit or sync a GitHub pull request following repository conventions and CHANGELOG rules.
---

# Create PR

Prepare and submit a clean, reviewable GitHub pull request—or sync an existing PR with its base branch—honoring repository gates in `AGENTS.md` and never pushing, creating, or merging without explicit confirmation.

## Hard Invariants

- **Never PR from the default branch:** Target a dedicated task branch (not `main`/`master`). If invoked from `<main-repo>` on `main`/`master` for a branch in a linked worktree (`<repo>/.agents/worktrees/<slug>`), run all checks, optional `CHANGELOG`/doc commits, and push commands inside that linked worktree without switching `<main-repo>`. Otherwise, stop on default branch or unrelated dirty files.
- **Repository instructions first:** Read `<target-repo>/AGENTS.md`, plus optional `.github/pull_request_template.md` and `.agents/create-pr.md`, and inspect recent PR/commit history so project-specific gates, target branches, templates, and doc requirements are loaded on demand.
- **No duplicate PRs:** Check open PRs (`gh pr list --head <branch>`) before proposing `gh pr create`.
- **Explicit confirmation before remote mutations:** Never run `git push`, force-push, `gh pr create`, `gh pr edit`, or `gh pr merge` before user approval of the preview (unless explicitly authorized for immediate submission).
- **Honest validation & clean PR body:** Reuse validation that already passed after the last related edit; never hide failures. Keep `## Verification` strictly to reproducible commands, results, unavailable gates, and cross-repo prerequisites—keep internal workflow artifacts (adversarial review rounds, reviewer model/thinking, session notes) in task comments and chat rather than the PR body.

## Workflow

### 1. Inspect Branch, Conflicts & Repo Gates
1. Verify GitHub CLI auth (`gh auth status`; stop if unauthenticated).
2. Inspect `git status --short`, current branch, base branch, upstream tracking state (plan `git push -u origin <branch>` if untracked, `git push` if tracking and not behind/diverged; block on other diverged states), `git log --oneline <base>..HEAD`, and `git diff --stat origin/<base>...HEAD` (block if empty; inspect targeted file diffs rather than dumping large diffs raw).
3. Refresh remote base (`git fetch origin <base> --quiet`) and verify clean mergeability (`git merge-tree --write-tree --quiet origin/<base> HEAD`); if conflicting, report and ask whether to sync/rebase first.
4. Check existing open PRs (`gh pr list --head <branch> --state open --json number,title,url,baseRefName`).
5. Check `AGENTS.md`, `.github/pull_request_template.md`, `.agents/create-pr.md`, and changed paths for:
   - Special branch PR contracts (e.g., `release/<version>`);
   - Whether `CHANGELOG.md` needs an entry for notable/user-facing changes (skip with reason for repos without one, internal chores, or draft spikes);
   - Required doc updates (e.g., `DESIGN.md`, API/README), `.gitignore` coverage for new state files, or a `## Design Decisions` section for major contract changes;
   - Required full-branch validation commands.

### 2. Finalize CHANGELOG, Docs & Validation
1. If `CHANGELOG.md` or required docs need updating, make the minimal update and commit locally per [commit](../commit/SKILL.md) before Step 3 (no separate pause for this local commit).
2. Run remaining required branch checks plus `git diff --check <base>...HEAD`; stop if any required check fails.

### 3. Preview & Confirm Before Push
- **Pause at preview by default:** General sign-offs ("我 review 过没问题，可以继续推进", "可以准备 PR", "可以直接 create pr") authorize up to preview only.
- **Skip preview only on explicit submit authorization:** e.g., "直接 push 提 PR", "直接提交 PR（不用预览）", or "提交完 PR 等 CI 过了合入".

Include in the concise chat preview:
- **Branch & mode:** `<head>` -> `<base>` (`ready` vs `--draft`; default `--draft` for exploratory spikes)
- **PR title & body:** English unless repo conventions differ; Conventional Commit title (`<type>(optional-scope): <summary>`, max 72 chars). Follow repo PR template if present; else `## Summary`, `## Problem`, `## Proposed Solution`, `## Key Changes`, and `## Verification`.
- **CHANGELOG / docs status:** Commit hash or explicit reason skipped
- **Commands to run:** Exact `git push` and `gh pr create` / `gh pr edit` commands

### 4. Push & Create / Update PR
Once confirmed:
1. Push safely (no force-push unless approved in sync/rebase), write the approved body to a temp file, and run `gh pr create --base <base> --head <branch> --title "<title>" --body-file <file>` (with `--draft` if requested) or `gh pr edit`. Delete the temp file on success; keep and report it on failure.
2. Verify live mergeability immediately (`gh pr view <pr> --json url,state,headRefOid,mergeable,mergeStateStatus`), report URL, head SHA, and mergeability concisely, and **stop** unless post-PR CI merge was explicitly requested.

## Optional Flows (Explicit Request Only)

- **Sync / resolve PR conflicts:** Fetch `origin/<base>`, rebase/merge per repo convention, resolve minimally, re-run affected validation, and confirm before pushing (`--force-with-lease` if history was rewritten, unless explicitly authorized).
- **Wait for CI, merge & close (`merge-pr`):** Only when explicitly requested (e.g., "提交 PR，等 CI 过了就合入，然后 finish task"), hand off to [merge-pr](../merge-pr/SKILL.md) after creating/updating the PR.
