---
name: review
description: Perform an in-session read-only code, PR, or plan review using current conversation context, persisting the full report to .agents/reviews/ with a concise chat summary; use pi-adversarial-review for cold-start independent checks.
---

# Review

Run a rigorous, adversarial, read-only review directly in the current session (no `tmux` child agent) for a GitHub PR, local/branch diff, another agent's changes, or a technical plan. Persist the full report to `<target-repo>/.agents/reviews/` and keep the chat reply to a tight summary.

## Boundaries

- **Read-only on repository code and Git state:** Never create, modify, or delete repository files **except** the report under `<target-repo>/.agents/reviews/`. Never run mutating Git commands (`add`, `commit`, `checkout`, `reset`, `stash`, `clean`), auto-fixing linters, or external side effects.
- **Target repository resolution:** Resolve `<target-repo>` to the reviewed repo's main checkout (parent of `git rev-parse --path-format=absolute --git-common-dir`, or CWD outside Git). Reviews against a linked worktree (`<main-repo>/.agents/worktrees/<slug>`) persist under `<main-repo>/.agents/reviews/` without dirtying the worktree; multi-repo parent invocations write into the reviewed child repo's `.agents/reviews/`.
- **Worktree hygiene notice:** Check `git check-ignore -q .agents/reviews` in `<target-repo>`; if untracked/not ignored, note in chat not to commit the report.

## Workflow

### 1. Resolve Target & Load Project Context
1. Identify the review target:
   - **Vikunja card (`#N`):** Pull read-only via [vikunja](../vikunja/SKILL.md) (no board mutation) to load its contract and locate the linked branch, worktree, or PR.
   - **GitHub PR (`PR #N` / URL):** Inspect metadata and changed files via `gh pr view` (`--json files,...`) before reading diffs via `gh pr diff` (for large PRs, scope by file rather than dumping the entire diff raw into context).
   - **Local / branch diff:** Inspect `git status`, `git log`, and `git diff --stat` first, then read targeted file diffs (uncommitted, staged, `<base>...HEAD`, or commit range).
   - **Plan / design doc:** Read the plan together with referenced codebase modules.
2. Read `<target-repo>/AGENTS.md`, optional `<target-repo>/.agents/review.md`, and directly relevant design docs first so project-specific invariants layer onto the universal criteria below.

### 2. Inspect Deeply Against Review Criteria
Inspect changed code alongside surrounding callers, contracts, tests, and docs. Prioritize findings in this order:
1. **Functionality & invariants:** logic bugs, boundary errors, silent data loss, broken state transitions, concurrency/lifecycle races, wrong error propagation, or divergence from stated intent.
2. **Architecture, readability & maintainability:** evaluate as a first-time maintainer—flag poor module boundaries, hidden coupling, unnecessary complexity or premature abstractions, unused wrappers/utils, redundant defensive layers, per-class boilerplate, or control flow that obscures core behavior.
3. **Propagation & compatibility:** missed callers, sibling exposure surfaces, stale manifests/declarations/references, or unintended compatibility breaks.
4. **Test value & verification integrity:** low-value, tautological, or implementation-coupled tests (such as calling private methods instead of observable contracts), duplicate tests not covering distinct failure modes, mock-only scaffolding tests, missing coverage for critical failure modes, or failing checks.
5. **User-facing docs & UX clarity:** missing prerequisites, broken/mismatched examples, unrecoverable error messages, stale/misleading CLI help, unsolicited migration noise, or raw internal mechanics leaked to users.
6. **Security & operational safety:** injection, path traversal, symlink following, unsafe permissions, leaked secrets in logs/state/errors, or destructive failure defaults.
7. **Plan flaws (when reviewing a plan):** unverified codebase assumptions, conflated existing vs. proposed symbols, inverted rollout/migration order, or ambiguous ownership boundaries.
8. **Verification reviews (`<prev-sha>..HEAD`):** verify whether prior blocking findings are completely resolved and check for fix-delta regressions without reopening an open-ended hunt over unchanged code.

**Anti-patterns (strict):**
- Ground every blocking finding in directly inspected code, tests, docs, plan text, or command output; do not invent failures between trusted internal callers or demand redundant defensive guards.
- Route pre-existing `<base>` defects not worsened here (outside stated scope) and theoretical micro-edge-cases outside the stated threat model to `Non-blocking notes`.
- Do not nitpick formatting/taste unless violating an explicit repo rule, and do not demand speculative abstractions.
- Run the smallest fast, strictly read-only lint, typecheck, or test command if safe and non-mutating; never infer a check passes, and note any skipped check with reason.

### 3. Persist Full Report to `.agents/reviews/`
1. Read [report-template.md](./references/report-template.md) and ensure `<target-repo>/.agents/reviews/` exists.
2. Write the report in the user's language to `<YYYYMMDD-HHMM>-<target-slug>.md` (e.g., `20261214-1558-pr-339.md`). Never overwrite an existing report—append `-r2`, `-r3` on collision, and add `- **Supersedes:** <prior-filename>` when replacing an earlier report for the same target.

### 4. Return Concise Summary in Chat
Do **not** paste the full report into chat. Reply concisely in the user's language with:
1. **Verdict & counts:** `approved` / `changes_requested` / `blocked` (`N` blocking, `M` non-blocking).
2. **Report file:** Exact path to `<target-repo>/.agents/reviews/<filename>.md` (plus untracked notice if not git-ignored).
3. **Blocking summary:** One concise bullet per blocking finding (`<file>:<line>` — core issue), or `No blocking findings.`
4. **Verification & blind spots:** One-line summary of checks run (or skipped) and major blind spots.

**Optional Vikunja handoff (explicit request only):** Never query or mutate Vikunja during routine reviews. Only when explicitly asked to link a card (e.g., `review #N`), append a concise `**Review Feedback**` comment per [vikunja](../vikunja/SKILL.md) and [comments.md](../vikunja/references/comments.md) (`format: "markdown"`) without moving the card's bucket.
