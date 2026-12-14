---
name: run-task
description: Autonomously execute a refined Vikunja task on a local branch through stage commits, adversarial review, self-healing fixes, and Wait for Review handoff.
compatibility: Requires git, tmux, jq, shasum, Pi, the selected Pi model (for pi-adversarial-review), and the Vikunja MCP server.
---

# Run Task

Execute an already-refined Vikunja task end-to-end without intermediate human prompts—moving from `Doing` on a clean local task branch through verified stage commits, independent adversarial review, self-healing defect fixes, and handoff into `Wait for Review` for final human code inspection.

## Hard Invariants

- **Refined contract prerequisite:** Follow [vikunja](../vikunja/SKILL.md) (`format: "markdown"`) for all board mutations. Only execute tasks with agreed `## DoR` and `## DoD`. If the target task lacks `DoR`/`DoD`, stop and run [refine-task](../refine-task/SKILL.md) first rather than inventing scope.
- **Respect `Doing (WIP = 1)`:** Never move a new task into `Doing` while another task occupies `Doing (1/1)`. Stop, report the active `Doing` task, and ask the user how to disposition it (`Wait for Review`, `Blocked`, `Delivered`, or `Commit to do`).
- **Isolated local task branch & clean baseline:**
  - Never commit directly onto the repository's default branch (`main`/`master`).
  - Before starting fresh work, verify `git status --short` is empty. If unrelated dirty changes exist, stop and report—never stash, reset, clean, or absorb unrelated workspace edits.
  - Create and check out a descriptive local task branch (`feat/<slug>`, `fix/<slug>`, `refactor/<slug>`, etc.) from the default branch. When resuming from `Doing`, `Blocked`, or `Wait for Review` (rework), check out the task's existing branch and verify `git status` and `HEAD` against the latest Vikunja comment (`**Stage Checkpoint**`, `**Handoff**`, or `**Ready for Review**`).
- **Local-only Git mutations by default:** Commit coherent changes locally following [commit](../commit/SKILL.md) (explicit path staging, staged diff inspection, required checks passing, no secrets/generated files, no amend/rebase/history rewrite). **Never `git push` or create/update a PR** unless `## DoR`/`## DoD` or the user's explicit instruction requires PR delivery.
- **Zero intermediate micro-approvals:** Once launched on a valid refined task, proceed autonomously through implementation, validation, stage commits, `**Stage Checkpoint**` comments, [pi-adversarial-review](../pi-adversarial-review/SKILL.md) execution, and in-scope fixes without pausing for stage approvals, commit confirmations, or review-brief previews (overriding `pi-adversarial-review`'s interactive brief-adjustment prompt).
- **Circuit breakers (`Doing` -> `Blocked`):** Stop immediately instead of guessing or looping when:
  1. Codebase reality contradicts `## DoR` / `## 设计方案` or requires material unapproved scope expansion;
  2. Required credentials, external permissions/services, or destructive/external side effects are missing or unauthorized;
  3. A validation failure or blocking adversarial-review defect persists after **2 self-healing attempts**.
  On a circuit breaker: preserve committed work, prepend `## Blocked` to `description`, append a `**Handoff**` comment with exact Git state and root cause, move the card to `Blocked` if `Blocked < 2` (otherwise leave in `Doing` and note `Blocked` is full), report concisely, and stop.

## Workflow

### 1. Claim / Resume Task & Prepare Branch
1. Inspect the `Work` Kanban board (`project_view_buckets_tasks_list`, `format: "markdown"`).
2. Resolve the target task:
   - Explicit card specified by the user; or
   - Active `Doing` card when resuming; or
   - Card in `Wait for Review` when applying user code-review feedback; or
   - The sole card in `Commit to do` (`1/3`) when asked to run the next committed task (if `Commit to do` holds multiple cards and none was specified, ask one focused question to select one).
3. Move the card into `Doing` per [vikunja](../vikunja/SKILL.md) Workflow 2 (removing `refined` if attached, removing `## Blocked` if resuming from `Blocked`), read the 5 most recent comments (`task_comments_list`, `order_by: "desc"`, `per_page: 5`), and create or verify the local task branch.

### 2. Implement, Validate & Checkpoint by Stage
Decompose execution along the natural commit stages in `## 设计方案` and `## DoD` (a single stage for small cohesive tasks; ordered stages for multi-concern changes). For each stage:
1. Implement the smallest complete change adhering to repository `AGENTS.md`, `## DoR`, and `## 设计方案`.
2. Run required validation commands for affected behavior plus `git diff --check`, fixing regressions immediately.
3. Commit the stage locally following [commit](../commit/SKILL.md).
4. **Multi-stage tasks only:** Append a `**Stage Checkpoint**` comment (`format: "markdown"`) to the Vikunja card after each intermediate stage commit (skip intermediate checkpoints when completing a single-stage task in one pass).

### 3. Automated Quality Gate & Self-Healing (Max 2 Rounds)
1. Confirm every deliverable and validation command in `## DoD` passes across the full branch diff (`<base>...HEAD`).
2. **Independent Adversarial Review** (mandatory for code, script, config, and behavioral workflow changes; skip only for trivial typo fixes or narrow one-line user review tweaks):
   - Execute [pi-adversarial-review](../pi-adversarial-review/SKILL.md) (`../pi-adversarial-review/scripts/launch-review.sh` -> `wait-review.sh` -> `finish-review.sh`) against `branch diff against <base>`, passing `DoR`, `设计方案`, `DoD`, and specific risk areas without author rationalizations, and **launching directly without pausing for user brief approval**.
   - Check `Worktree integrity:` and calibrate each finding against actual code and tests:
     - **Accept (real defect, regression, contract/DoD gap, or missing critical boundary test):** Apply the minimal fix on the task branch, rerun affected validation, and create a focused local commit. If the fix changed non-trivial logic or contracts, run **at most one** verification review round (**2 review rounds maximum total**; trigger the circuit breaker if blocking defects remain).
     - **Reject / Trade-off (speculative abstraction, out-of-scope expansion, or pure style preference):** Do not bloat the code; record the concise evidence-backed disposition for the review handoff.
   - Always close every review `tmux` session cleanly via `finish-review.sh`.
3. **Conditional Live Test & Optional PR:**
   - If `## DoD` or `## 设计方案` explicitly specifies isolated live end-to-end verification, run those scenarios in an isolated temp/`HOME` setup (using [pi-real-test](../pi-real-test/SKILL.md) without re-prompting when scenarios are already approved in `DoD`) and fix confirmed defects within the 2-attempt circuit breaker.
   - Only if `## DoD` or the user's explicit request requires a PR, push the task branch and create/update the PR.

### 4. Submit to `Wait for Review` & Stop
1. Verify `git status --short` is empty and `git diff --check <base>...HEAD` exits `0`.
2. Execute [vikunja](../vikunja/SKILL.md) Workflow 3 (`提交待审`):
   - Leave `## DoD` checkboxes unchecked (`- [ ]` sign-off belongs to user-accepted delivery via [finish-task](../finish-task/SKILL.md)).
   - Remove any leftover `## Blocked` section if present.
   - Append a `**Ready for Review**` comment (`format: "markdown"`) containing the repo/branch/`HEAD` and diff command (`git diff <base>...<branch>` and `git log --oneline <base>..<branch>`, or PR URL), executed validation and adversarial-review summary (fixes + notable trade-offs), and suggested human review focus points.
   - Move the card to `Wait for Review` (`limit = 2`) if `< 2`, or leave it in `Doing` and note that `Wait for Review` is full (`2/2`).
3. Report the concise review handoff in chat and **stop**—never merge into the default branch, move to `Delivered`, or start another task automatically.
