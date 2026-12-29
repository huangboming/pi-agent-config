---
name: run-task
description: Autonomously execute a refined Vikunja task in an isolated local git worktree through stage commits, adversarial review, self-healing fixes, and Wait for Review handoff. Use only when explicitly asked to execute/run a task end-to-end, never on read-only pull/load requests.
compatibility: Requires git, tmux, jq, shasum, Pi, the selected Pi model (for pi-adversarial-review), and the Vikunja MCP server.
---

# Run Task

Execute an already-refined Vikunja task end-to-end without intermediate human prompts—moving from `Doing` in an isolated local git worktree through verified stage commits, independent adversarial review, self-healing fixes, and handoff into `Wait for Review` for human code inspection.

## Hard Invariants

- **Refined contract & WIP prerequisites:** Follow [vikunja](../vikunja/SKILL.md) (lean MCP protocol & Workflows 2–4) and [comments.md](../vikunja/references/comments.md) (skip `card-contract.md`).
  - Only execute tasks with agreed `## DoR` and `## DoD`; otherwise stop and run [refine-task](../refine-task/SKILL.md) first.
  - Never move a new card into `Doing` when `Doing` is already at its live Vikunja `items.limit` (default `1`); stop and ask the user how to disposition an active card.
- **Isolated local task worktree (never disturb `<main-repo>`):**
  - Resolve `<main-repo>` as the parent of `git rev-parse --path-format=absolute --git-common-dir`. Never commit onto `main`/`master`, and never switch branches, stash, reset, clean, or modify files in `<main-repo>` (which does not need a clean working tree).
  - Ensure `.agents/worktrees` is ignored (`git -C <main-repo> check-ignore -q .agents/worktrees`); if not, append `.agents/worktrees/` to `<git-common-dir>/info/exclude` instead of editing tracked `.gitignore`.
  - **Fresh work:** Resolve `<base-branch>` explicitly from the card's target base branch or the repository's default branch (`origin/HEAD` / `main` / `master`)—never branch from `<main-repo>`'s current detached `HEAD`. Name the branch semantically as `<type>/<slug>` without Vikunja task IDs (e.g., `feat/p2p-identity-handshake`, not `feat/68-...`), and create `<main-repo>/.agents/worktrees/<slug>` (flat filesystem-safe slug from the task branch, e.g., `feat-p2p-identity-handshake`) via `git -C <main-repo> worktree add -b <branch> <worktree-path> <base-branch>`.
  - **Resuming (`Doing` / `Blocked` / `Wait for Review` rework):**
    - Locate branch and worktree from the latest Vikunja comment and `git worktree list --porcelain`.
    - Reuse the existing linked worktree after verifying `git status` and `HEAD`, or attach `<main-repo>/.agents/worktrees/<slug>` via `git -C <main-repo> worktree add <worktree-path> <branch>`.
    - Stop and report if the branch is checked out in `<main-repo>` (unless explicitly authorized) or the worktree has unexpected dirty edits contradicting the latest comment.
- **In-session execution & per-skill model routing:**
  - Execute `run-task` directly in the current session; never spawn a nested tmux worker to run `run-task` itself (only nested `pi-*` steps use tmux).
  - Keep each nested `pi-*` skill on its own default model and thinking level unless explicitly overridden per skill, and never carry another model's elevated thinking level (such as `high`/`max`) onto `gpt-6.3-astra`.
- **Local-only Git mutations:** Perform all edits, checks, and local commits inside `<worktree-path>` per [commit](../commit/SKILL.md). **Never `git push` or create/update a PR** inside `run-task`; PR delivery happens post-review via [create-pr](../create-pr/SKILL.md).
- **Zero intermediate micro-approvals:**
  - Run autonomously through stages, commits, `**Stage Checkpoint**` comments, [pi-adversarial-review](../pi-adversarial-review/SKILL.md), and in-scope fixes without pausing for approvals or review-brief previews (overriding `pi-adversarial-review`'s brief-adjustment prompt).
  - If a large multi-stage task starts right after a long design session or at elevated thinking, note once in the opening status that resuming in a fresh session at default thinking is preferred.
- **Circuit breakers (`Doing` -> `Blocked`):** Stop immediately instead of guessing or looping when:
  1. Codebase reality contradicts `## DoR` / `## 设计方案` or requires material unapproved scope expansion;
  2. Required credentials, untracked local secrets/config (e.g., `.env` absent in a fresh worktree), external services, or destructive/external side effects are missing or unauthorized (never blindly copy secret files into a worktree);
  3. A validation failure or blocking adversarial-review defect persists after **2 self-healing attempts**.
  - On a circuit breaker: preserve committed work in `<worktree-path>`, execute [vikunja](../vikunja/SKILL.md) Workflow 4 (`## Blocked` + `**Handoff**` comment with exact branch, worktree path, Git state, and root cause; move to `Blocked` if `< 2`, else leave in `Doing` and note `Blocked` is full), report concisely, and stop.

## Workflow

### 1. Claim / Resume Task & Prepare Worktree
1. Scan `Work` via [vikunja](../vikunja/SKILL.md) (skeleton `fields`) and resolve the target card:
   - Explicit card specified by user; or
   - Active `Doing` card when resuming; or
   - `Wait for Review` card when applying review feedback; or
   - Sole card in `Commit to do` (`1/3`) when asked to run the next committed task (if multiple cards exist and none was named, ask one focused question).
2. Execute [vikunja](../vikunja/SKILL.md) Workflow 2 (move into `Doing`, read target `description` + latest 5 comments) and prepare `<worktree-path>`:
   - On rework from `Wait for Review`, inspect any recent `**Review Feedback**` comment and read its referenced `.agents/reviews/<file>.md` report (if present), verifying every finding against `<worktree-path>`'s current `HEAD` before incorporating blocking fixes.

### 2. Implement, Validate & Checkpoint by Stage
Decompose work along the natural commit stages in `## 设计方案` and `## DoD` (single stage for small cohesive tasks; ordered stages for multi-concern changes), working exclusively in `<worktree-path>`:
1. Implement the smallest complete change adhering to `AGENTS.md`, `## DoR`, and `## 设计方案`.
2. Run required validation commands plus `git -C <worktree-path> diff --check`, fixing regressions immediately.
3. Commit the stage locally inside `<worktree-path>` per [commit](../commit/SKILL.md).
4. **Multi-stage tasks only:** Append `**Stage Checkpoint**` per [comments.md](../vikunja/references/comments.md) (including worktree path) after each intermediate stage commit; skip intermediate checkpoints for single-stage tasks.

### 3. Automated Quality Gate & Self-Healing (Max 2 Rounds)
1. **Pre-review hygiene & fast checks:**
   - Run fast targeted checks covering affected modules first.
   - Review `<base>...HEAD` to verify changes are wired into the real runtime entry point, trim unnecessary complexity and unused wrappers/utils, and remove tautological assertions, private-method tests, or duplicate/implementation-coupled tests (keep tests focused on observable contracts and failure modes).
   - Defer slow heavyweight gates (cross-platform binary/archive rebuilds, full release checks, container compatibility suites) until review converges.
2. **Independent Adversarial Review** (mandatory for code, script, config, and behavioral workflow changes; skip only for trivial typo fixes or narrow one-line review tweaks):
   - **Round 1 (initial review):** Launch [pi-adversarial-review](../pi-adversarial-review/SKILL.md) (`launch-review.sh` -> `wait-review.sh` -> `finish-review.sh`) with `--repo <worktree-path>` against `branch diff against <base>`, passing concise `DoR`, `设计方案`, `DoD`, and specific risk areas without author rationalizations or brief-approval pause.
   - **Calibrate findings** (check `Worktree integrity:` first):
     - **Accept** (reachable defect, regression, contract/DoD gap, or missing critical boundary test): fix across all affected sibling surfaces/runtimes in one pass (avoid single-spot patching or side hunts on untouched code), fold in any trivial zero-risk `Non-blocking notes` while editing, rerun compile and targeted checks, and commit cleanly (every fix or post-handoff rework round must end on a clean commit).
     - **Reject / Defer** (pre-existing `<base>` defects not worsened here, speculative abstractions, scope creep, style preferences, or out-of-threat-model micro-edge-cases): do not bloat code; record concise evidence-backed disposition in the handoff.
   - **Round 2 (verification review, max 1):**
     - Run only when Round 1 changed non-trivial logic or contracts—never launch solely for `Non-blocking note` tweaks.
     - Confirm local build and targeted tests pass before launching.
     - Scope strictly to `verification review of commit range <prev-reviewed-sha>..HEAD` (verify prior fixes and regressions only; never reopen `<base>...HEAD`).
     - Trigger the circuit breaker if blocking defects remain.
   - **Cross-resume convergence:** Check recent Vikunja comments for prior review rounds. When resuming from a review-triggered `Blocked` state, fix handed-off findings and run **at most 1 scoped verification review** on `<prev-handoff-sha>..HEAD` instead of resetting a 2-round cycle.
   - Close every review `tmux` session cleanly via `finish-review.sh`.
3. **Final DoD & Heavyweight Gates:** After review converges, confirm every remaining deliverable and heavyweight validation command in `## DoD` (including derived artifacts/archives if required) passes across `<base>...HEAD` inside `<worktree-path>`.
4. **Conditional Live Test:** When `## DoD` or `## 设计方案` specifies isolated live E2E verification (or real node/service startup beyond unit tests), run [pi-real-test](../pi-real-test/SKILL.md) with `--repo <worktree-path>` against the final `HEAD` (no re-prompting for approved `DoD` scenarios) in an isolated temp/`HOME` setup and fix confirmed defects within the 2-attempt circuit breaker.

### 4. Submit to `Wait for Review` & Stop
1. Verify `git -C <worktree-path> status --short` is empty and `git -C <worktree-path> diff --check <base>...HEAD` exits `0`.
2. Execute [vikunja](../vikunja/SKILL.md) Workflow 3 (`提交待审`):
   - Keep `## DoD` unchecked (`- [ ]`) and strip any leftover `## Blocked`.
   - Append `**Ready for Review**` per [comments.md](../vikunja/references/comments.md) (include `git diff <base>...<branch>`, `git log --oneline <base>..<branch>`, validation & adversarial-review summary with reviewer model/thinking level, and review focus points).
   - Move to `Wait for Review` if `count < limit` (default `2`), or leave in `Doing` if full.
3. Report the concise handoff in chat and **stop**—never push, open a PR, merge, move to `Delivered`, or start another task automatically.
