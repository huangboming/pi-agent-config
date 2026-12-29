---
name: review
description: Perform an in-session read-only code, PR, or plan review using current conversation context, persisting the full report to .agents/reviews/ with a concise chat summary; use pi-adversarial-review for cold-start independent checks.
---

# Review

Run a rigorous, adversarial, read-only review directly in the current session (no `tmux` child agent) for a GitHub PR, local/branch diff, another agent's changes, or a technical plan. Persist the complete review report to `<target-repo>/.agents/reviews/` for clean handoff to another person or agent, and keep the chat reply to a tight executive summary.

## Boundaries

- **Read-only on repository code and Git state:** Never modify, create, or delete any repository file **except** writing the review report under `<target-repo>/.agents/reviews/`. Never run mutating Git commands (`add`, `commit`, `checkout`, `reset`, `stash`, `clean`), auto-fixing linters, or commands with external side effects.
- **Target repository resolution:**
  - Resolve `<target-repo>` to the reviewed repository's main checkout (parent of `git rev-parse --path-format=absolute --git-common-dir`, or CWD outside Git).
  - Reviews against a linked worktree (`<main-repo>/.agents/worktrees/<slug>`) persist under `<main-repo>/.agents/reviews/` without dirtying the worktree; multi-repo parent invocations write into the reviewed child repo's `.agents/reviews/`.
- **Worktree hygiene notice:** Check `git check-ignore -q .agents/reviews` in `<target-repo>`. If `.agents/reviews/` is not git-ignored, note in the chat summary that the saved report is untracked and should not be committed.

## Workflow

### 1. Resolve Target & Load Project Context
1. Identify the review target:
   - **Vikunja card (`#N`):** Pull the card read-only via [vikunja](../vikunja/SKILL.md) (no board mutation) to load its `DoR`/`设计方案`/`DoD` contract and locate the linked branch, worktree, or PR.
   - **GitHub PR (`PR #N` / URL):** Inspect metadata, commits, and diff via `gh pr view` and `gh pr diff` (plus local files/context as needed without switching branches or mutating the worktree).
   - **Local / branch diff:** Inspect via `git status`, `git diff`, and `git log` (e.g., uncommitted changes, staged diff, `<base>...HEAD`, or commit range).
   - **Plan / design doc:** Read the plan file or provided spec together with the referenced codebase modules.
2. Read `<target-repo>/AGENTS.md`, optional `<target-repo>/.agents/review.md` (if present), and directly relevant architecture/design docs first so project-specific review focus and invariants layer onto the universal criteria below.

### 2. Inspect Deeply Against Review Criteria
Inspect changed code alongside surrounding callers, contracts, tests, and docs. Prioritize findings in this order:
1. **Functionality & invariants:** logic bugs, boundary errors, silent data loss, broken state transitions, concurrency/lifecycle races, wrong error propagation, or divergence from stated intent.
2. **Architecture, readability & maintainability:** evaluate as a first-time reader/maintainer—flag poor module boundaries, hidden coupling, unnecessary complexity or premature abstractions, unused wrappers/utils, redundant defensive layers, per-class boilerplate, or control flow that obscures core behavior.
3. **Propagation & compatibility:** missed callers, sibling exposure surfaces, stale manifests/declarations/references, or unintended compatibility breaks.
4. **Test value & verification integrity:** low-value, tautological, or implementation-coupled tests (such as tests calling private methods instead of observable contracts), duplicate tests not covering distinct failure modes, mock-only scaffolding tests, missing coverage for critical failure modes, or failing checks.
5. **User-facing docs & UX clarity:** missing prerequisites, broken/mismatched examples, unrecoverable error messages, unsolicited migration noise, or raw internal mechanics leaked to users.
6. **Security & operational safety:** injection, path traversal, symlink following, unsafe permissions, leaked secrets in logs/state/errors, or destructive failure defaults.
7. **Plan flaws (when reviewing a plan):** unverified codebase assumptions, conflated existing vs. proposed symbols, inverted rollout/migration order, or ambiguous ownership boundaries.

**Anti-patterns (strict):**
- Ground every blocking finding in directly inspected code, tests, docs, plan text, or command output. Do not invent hypothetical failures between trusted internal callers or demand redundant defensive guards.
- Route pre-existing `<base>` defects not worsened by the diff (and outside stated scope) and diminishing-returns theoretical micro-edge-cases outside the stated threat model to `Non-blocking notes` rather than `Blocking findings`.
- Do not nitpick formatting or personal taste unless it violates an explicit repository rule or causes real ambiguity.
- Do not demand speculative abstractions or future-proofing.
- Run the smallest fast, strictly read-only lint, typecheck, or test command if safe and non-mutating; never infer a check passes without running it, and skip with reason if it would mutate the worktree.

### 3. Persist Full Report to `.agents/reviews/`
1. Ensure `<target-repo>/.agents/reviews/` exists.
2. Choose a chronological, collision-safe filename: `<YYYYMMDD-HHMM>-<target-slug>.md` (e.g., `20261214-1558-pr-339.md`, `20261214-1558-branch-feat-rpc.md`, `20261214-1558-plan-auth.md`).
   - Never overwrite an existing report—append `-r2`, `-r3`, etc. on collision.
   - When superseding an earlier report for the same target, add `- **Supersedes:** <prior-filename>` at the top so handoff readers know which report is authoritative.
3. Write the complete report in the user's language using this exact structure:

```markdown
# Review Report

- **Target:** <PR #N | branch diff <base>...HEAD | uncommitted diff | plan path>
- **Repository:** <repo name or absolute path>
- **Ref / HEAD:** <branch / commit SHA / PR URL>
- **Reviewed at:** <YYYY-MM-DD HH:MM>

## Verdict
`approved` | `changes_requested` | `blocked`

## Blocking findings
<Numbered list, or `None.` if `approved`. Each item must include:>
1. **<concise title>**
   - **Location:** `<file>:<line-range>` (or plan section)
   - **Impact / failure path:** <concrete trigger and breakage, or material maintainability/complexity/test/doc cost>
   - **Evidence:** <directly observed code, diff, doc, or command output>
   - **Minimal fix:** <smallest concrete correction>

## Non-blocking notes
<At most 3 genuinely high-signal observations, or `None.`.>

## Verification run
<Exact read-only commands and observed exit codes/outcomes, or `None run (<reason>)`.>

## Remaining blind spots
<Out-of-scope areas or unverified external dependencies.>
```

### 4. Return Concise Summary in Chat
Do **not** paste the entire report into chat. Reply concisely in the user's language with only:
1. **Verdict & counts:** `approved` / `changes_requested` / `blocked` (`N` blocking, `M` non-blocking).
2. **Report file:** Exact path to `<target-repo>/.agents/reviews/<filename>.md` (plus a short reminder if `.agents/reviews/` is untracked/not git-ignored).
3. **Blocking summary:** One concise bullet per blocking finding (`<file>:<line>` — core issue), or `No blocking findings.`
4. **Verification & blind spots:** One-line summary of checks run (or why skipped) and any major blind spot.

**Optional Vikunja handoff (explicit request only):**
- Never query or mutate Vikunja during routine reviews.
- Only when explicitly asked to link a card (e.g., `review #N`), append a concise `**Review Feedback**` comment per [vikunja](../vikunja/SKILL.md) and [comments.md](../vikunja/references/comments.md) (`format: "markdown"`, recording verdict, report path, and blocking summary) without moving the card's bucket.
