---
name: run-task
description: Autonomously execute a refined Vikunja task in an isolated local git worktree through stage commits, adversarial review, self-healing fixes, and Wait for Review handoff. Use only when explicitly asked to execute/run a task end-to-end, never on read-only pull/load requests.
compatibility: Requires git, tmux, jq, shasum, Pi, the selected Pi model (for pi-adversarial-review), and the Vikunja MCP server.
---

# Run Task

Execute an already-refined Vikunja task end-to-end without intermediate human prompts—moving from `Doing` in an isolated local git worktree through verified stage commits, independent adversarial review, self-healing fixes, and handoff into `Wait for Review`.

## References (Read On Demand)
- Resuming an existing task (`Doing` / `Blocked` / `Wait for Review` rework), cross-resume review convergence, or hitting a circuit breaker -> read [rework-and-recovery.md](./references/rework-and-recovery.md).
- Board transitions and `Doing` WIP swaps -> follow [vikunja](../vikunja/SKILL.md), [lifecycle.md](../vikunja/references/lifecycle.md) (Workflows 2–4), and [comments.md](../vikunja/references/comments.md) (skip `card-contract.md`).

## Hard Invariants

- **Refined contract & WIP prerequisites:** Execute only tasks with agreed `## DoR` and `## DoD` (otherwise stop and run [refine-task](../refine-task/SKILL.md) first), and respect `Doing`'s live Vikunja `items.limit` (default `1`).
- **Isolated local task worktree (never disturb `<main-repo>`):**
  - Resolve `<main-repo>` as the parent of `git rev-parse --path-format=absolute --git-common-dir`. Never commit onto `main`/`master`, and never switch branches, stash, reset, clean, or modify files in `<main-repo>` (which need not be clean).
  - Ensure `.agents/worktrees` is ignored (`git -C <main-repo> check-ignore -q .agents/worktrees`); if not, append `.agents/worktrees/` to `<git-common-dir>/info/exclude` instead of editing tracked `.gitignore`.
  - **Fresh work:** Resolve `<base-branch>` from the card's target base or default branch (`origin/HEAD` / `main` / `master`)—never branch from detached `HEAD`. Name the branch semantically (`<type>/<slug>` without Vikunja IDs) and create `<main-repo>/.agents/worktrees/<slug>` (flat filesystem-safe slug) via `git -C <main-repo> worktree add -b <branch> <worktree-path> <base-branch>`.
  - **Resuming / rework:** Follow [rework-and-recovery.md](./references/rework-and-recovery.md).
- **In-session orchestration & model routing:** Execute `run-task` directly in the current session (never wrap `run-task` itself in a tmux worker; only nested `pi-*` steps use tmux), keeping each nested `pi-*` skill on its own default model and thinking level unless explicitly overridden.
- **Local-only Git mutations:** Perform all edits, checks, and commits inside `<worktree-path>` per [commit](../commit/SKILL.md). **Never `git push` or create/update a PR** inside `run-task` (PR delivery happens post-review via [create-pr](../create-pr/SKILL.md)).
- **Zero intermediate micro-approvals:** Run autonomously through stages, commits, `**Stage Checkpoint**`, [pi-adversarial-review](../pi-adversarial-review/SKILL.md) (overriding its brief-approval pause), and in-scope fixes. If a large multi-stage task starts right after a long design session or at elevated thinking, note once at the start that resuming in a fresh session at default thinking is preferred.
- **Circuit breakers (`Doing` -> `Blocked`):** Stop immediately instead of guessing or looping when:
  1. Codebase reality contradicts `## DoR` / `## 设计方案` or requires unapproved scope expansion;
  2. Required credentials, untracked local secrets (e.g., `.env` absent in a fresh worktree—never copy secrets blindly), external services, or destructive/external side effects are missing or unauthorized;
  3. A validation failure or blocking adversarial-review defect persists after **2 self-healing attempts**.
  - On any trigger, follow **Circuit Breaker Escalation** in [rework-and-recovery.md](./references/rework-and-recovery.md).

## Workflow

### 1. Claim / Resume Task & Prepare Worktree
1. Scan `Work` via [vikunja](../vikunja/SKILL.md) (skeleton `fields`) and resolve the target card: explicit user target, active `Doing` card on resume, `Wait for Review` card on rework, or sole `Commit to do` (`1/3`) card when asked to run the next task (ask one focused question if ambiguous).
2. Execute [lifecycle.md](../vikunja/references/lifecycle.md) Workflow 2 (move into `Doing`, read `description` + latest 5 comments) and prepare `<worktree-path>` (read [rework-and-recovery.md](./references/rework-and-recovery.md) if resuming or reworking).

### 2. Implement, Validate & Checkpoint by Stage
Decompose along the natural commit stages in `## 设计方案` and `## DoD` (single stage for cohesive small tasks), working exclusively in `<worktree-path>`:
1. Implement the smallest complete change adhering to `AGENTS.md`, `## DoR`, and `## 设计方案`.
2. Run required checks plus `git -C <worktree-path> diff --check`, fixing regressions immediately.
3. Commit the stage locally inside `<worktree-path>` per [commit](../commit/SKILL.md).
4. **Multi-stage tasks only:** Append `**Stage Checkpoint**` per [comments.md](../vikunja/references/comments.md) (including worktree path) after each intermediate stage commit; skip intermediate checkpoints for single-stage tasks. When context grows heavy across stages, use `ctx_reduce` (Pi) or keep subsequent reads targeted rather than re-dumping finished stage logs.

### 3. Automated Quality Gate & Self-Healing (Max 2 Rounds)
1. **Pre-review hygiene & fast checks:** Run fast checks for affected modules and review `<base>...HEAD` to verify real entry-point wiring, trim unnecessary complexity/wrappers, and remove low-value or implementation-coupled tests. Defer slow heavyweight gates (cross-platform archives, full release/container suites) until review converges.
2. **Independent Adversarial Review** (mandatory for code, script, config, and behavioral workflow changes; skip only for trivial typos or one-line review tweaks):
   - **Round 1:** Launch [pi-adversarial-review](../pi-adversarial-review/SKILL.md) with `--repo <worktree-path>` against `branch diff against <base>`, passing concise `DoR`, `设计方案`, `DoD`, and risk areas (no brief-approval pause).
   - **Calibrate & fix:** Check `Worktree integrity:` first. Fix accepted blocking defects across all affected sibling surfaces in one pass (folding trivial zero-risk non-blocking notes while editing), rerun compile and targeted tests, and end every fix round on a clean commit. Reject pre-existing `<base>` issues, scope creep, and speculative abstractions with evidence in the handoff.
   - **Round 2 (verification review, max 1):** Run only when Round 1 changed non-trivial logic or contracts (never for non-blocking tweaks), after local build/tests pass. Scope strictly to `verification review of commit range <prev-reviewed-sha>..HEAD` (never reopen `<base>...HEAD`). Trigger the circuit breaker if blocking defects remain. (For resumed `Blocked` tasks, see cross-resume convergence in [rework-and-recovery.md](./references/rework-and-recovery.md).)
   - Close every review `tmux` session cleanly via `finish-review.sh`.
3. **Final DoD & Heavyweight Gates:** After review converges, confirm every remaining deliverable and heavyweight check in `## DoD` passes across `<base>...HEAD` in `<worktree-path>`.
4. **Conditional Live Test:** When `## DoD` or `## 设计方案` requires isolated live E2E verification beyond unit tests, run [pi-real-test](../pi-real-test/SKILL.md) with `--repo <worktree-path>` against final `HEAD` (no re-prompting for approved `DoD` scenarios) and fix confirmed defects within the 2-attempt circuit breaker.

### 4. Submit to `Wait for Review` & Stop
1. Verify `git -C <worktree-path> status --short` is empty and `git -C <worktree-path> diff --check <base>...HEAD` exits `0`.
2. Execute [lifecycle.md](../vikunja/references/lifecycle.md) Workflow 3 (`提交待审`) and append `**Ready for Review**` per [comments.md](../vikunja/references/comments.md) (include diff/log commands, validation + adversarial-review model/thinking summary, and review focus points).
3. Report the concise handoff in chat and **stop**—never push, open a PR, merge, deliver, or start another task automatically.
