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
  - Never move a new card into `Doing` while another task occupies `Doing (1/1)`; stop and ask the user how to disposition the active card.
- **Isolated local task worktree (never disturb `<main-repo>`):**
  - Resolve `<main-repo>` as the parent of `git rev-parse --path-format=absolute --git-common-dir`. Never commit onto `main`/`master`, and never switch branches, stash, reset, clean, or modify files in `<main-repo>` (which does not need a clean working tree).
  - Ensure `.agents/worktrees` is ignored (`git -C <main-repo> check-ignore -q .agents/worktrees`); if not, append `.agents/worktrees/` to `<git-common-dir>/info/exclude` instead of editing tracked `.gitignore`.
  - **Fresh work:** Name the branch semantically as `<type>/<slug>` without Vikunja task IDs (e.g., `feat/p2p-identity-handshake`, not `feat/68-...`), and create `<main-repo>/.agents/worktrees/<slug>` (flat filesystem-safe slug from the task branch, e.g., `feat-p2p-identity-handshake`) via `git -C <main-repo> worktree add -b <branch> <worktree-path> <default-branch>`.
  - **Resuming (`Doing` / `Blocked` / `Wait for Review` rework):** Locate branch and worktree from the latest Vikunja comment and `git worktree list --porcelain`. Reuse the existing linked worktree after verifying `git status` and `HEAD`, or attach `<main-repo>/.agents/worktrees/<slug>` via `git -C <main-repo> worktree add <worktree-path> <branch>`. Stop and report if the branch is checked out in `<main-repo>` (unless the user explicitly authorized main-worktree continuation for this task) or the worktree has unexpected dirty edits contradicting the latest comment.
- **In-session execution & per-skill model routing:** Execute `run-task` directly in the current session (never spawn a nested tmux worker to run `run-task` itself; only nested `pi-*` steps use tmux). Keep each nested `pi-*` skill on its own model/thinking default (`pi-adversarial-review` -> `openai-codex/gpt-6.3-astra` `medium`; `pi-real-test` -> `local-vllm/deepseek-v4.1-flash` `high`, which supports `off`/`low`/`high`/`max`) unless explicitly overridden per skill, and never carry another model's thinking level (such as `high`/`max`) onto `gpt-6.3-astra`.
- **Local-only Git mutations:** Perform all edits, checks, and local commits inside `<worktree-path>` per [commit](../commit/SKILL.md). **Never `git push` or create/update a PR** inside `run-task`; PR delivery happens post-review via [create-pr](../create-pr/SKILL.md).
- **Zero intermediate micro-approvals:** Once launched on a valid refined task, run autonomously through stages, commits, `**Stage Checkpoint**` comments, [pi-adversarial-review](../pi-adversarial-review/SKILL.md), and in-scope fixes without pausing for approvals or review-brief previews (overriding `pi-adversarial-review`'s brief-adjustment prompt). For large multi-stage tasks started right after a long design session or at elevated thinking (`high`/`xhigh`), note in the opening status that a fresh session at default `medium` thinking is preferred when resuming.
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
1. Run fast targeted checks covering affected modules first, and perform a quick pre-review hygiene pass on `<base>...HEAD` to trim unnecessary complexity and duplicate or implementation-coupled tests (keeping tests focused on observable contracts and failure modes). Defer slow heavyweight gates (cross-platform binary/archive rebuilds, full release checks, container compatibility suites) until review converges rather than repeating them on every intermediate fix round.
2. **Independent Adversarial Review** (mandatory for code, script, config, and behavioral workflow changes; skip only for trivial typo fixes or narrow one-line review tweaks):
   - **Round 1 (initial review):** Run [pi-adversarial-review](../pi-adversarial-review/SKILL.md) (`launch-review.sh` -> `wait-review.sh` -> `finish-review.sh`) with `--repo <worktree-path>` against `branch diff against <base>`, passing concise `DoR`, `设计方案`, `DoD`, and specific risk areas without author rationalizations, launching directly without pausing for brief approval.
   - Check `Worktree integrity:` and calibrate each finding against actual code and tests:
     - **Accept** (concrete reachable defect, regression, contract/DoD gap, or missing critical boundary test): apply the minimal in-scope fix across all affected sibling surfaces/runtimes in one pass (avoiding single-spot patching and self-directed side hunts on untouched code), plus any trivial zero-risk `Non-blocking notes` worth folding in while editing; rerun compile and targeted checks before committing locally (every fix or post-handoff rework round must end on a clean commit).
     - **Reject / Defer** (pre-existing `<base>` defects not worsened by this diff, speculative abstractions, scope creep, style preferences, or low-probability theoretical micro-edge-cases outside the stated threat model): do not bloat code; record concise evidence-backed disposition in the handoff.
   - **Round 2 (scoped verification review only):** Run **at most one** verification round when non-trivial logic/contracts changed (only after local build and targeted tests pass; never launch a verification review solely for `Non-blocking note` tweaks), strictly scoped to `verification review of commit range <prev-reviewed-sha>..HEAD` (verifying prior accepted fixes and regressions introduced by them—never reopening an open-ended hunt over `<base>...HEAD`). Trigger the circuit breaker if blocking defects remain.
   - **Cross-resume convergence:** Inspect recent Vikunja comments for prior review rounds. When resuming a task previously `Blocked` by review rounds, fix the handed-off accepted findings and run **at most 1 scoped verification review** on `<prev-handoff-sha>..HEAD`—never reset a fresh 2-round full-branch cycle on resume.
   - Close every review `tmux` session cleanly via `finish-review.sh`.
3. **Final DoD & Heavyweight Gates:** After review converges, confirm every remaining deliverable and heavyweight validation command in `## DoD` (including derived artifacts/archives if required) passes across `<base>...HEAD` inside `<worktree-path>`.
4. **Conditional Live Test:** If `## DoD` or `## 设计方案` explicitly specifies isolated live end-to-end verification (or real node/service startup beyond component unit tests), run [pi-real-test](../pi-real-test/SKILL.md) with `--repo <worktree-path>` against the final `HEAD` (no re-prompting for already-approved `DoD` scenarios) in an isolated temp/`HOME` setup and fix confirmed defects within the 2-attempt circuit breaker.

### 4. Submit to `Wait for Review` & Stop
1. Verify `git -C <worktree-path> status --short` is empty and `git -C <worktree-path> diff --check <base>...HEAD` exits `0`.
2. Execute [vikunja](../vikunja/SKILL.md) Workflow 3 (`提交待审`): leave `## DoD` unchecked (`- [ ]`), strip any leftover `## Blocked`, append `**Ready for Review**` per [comments.md](../vikunja/references/comments.md) (with `git diff <base>...<branch>`, `git log --oneline <base>..<branch>`, validation & adversarial-review summary, and review focus points), and move to `Wait for Review` (`< 2`) or leave in `Doing` if `2/2`.
3. Report the concise handoff in chat and **stop**—never push, open a PR, merge, move to `Delivered`, or start another task automatically.
