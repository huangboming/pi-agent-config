---
name: pi-stage-execute
description: Delegate an approved implementation stage to Pi (tmux). Use only on explicit request; not for review.
compatibility: Requires git, tmux, jq, shasum, Pi, and the selected Pi model (default openai-codex/gpt-6.3-astra).
---

# Pi Stage Execute

Orchestrate bounded implementation through an interactive Pi executor while keeping design, review, and Git history under orchestrator and user control.

## Ownership State Machine

| State | Who owns worktree | Orchestrator allowed | Exit transition |
| :--- | :--- | :--- | :--- |
| **Executing** | Pi + user | Await turn completion via `wait-stage.sh` only (never schedule timers, poll `tmux`, run `inspect-stage.sh`, or edit) | `wait-stage.sh` reports `completed` (`ready_for_review` or `blocked`) or user signals completion |
| **Frozen for review** | Orchestrator (read-only) | Inspect diff, run validation, report findings | Approved → next checkpoint or Stage approved; issues → Fixing |
| **Fixing** | Pi + user | Await turn completion via `wait-stage.sh` only (never schedule timers, poll `tmux`, run `inspect-stage.sh`, or edit; prior review/validation is invalidated) | `wait-stage.sh` reports `completed` (`ready_for_review` or `blocked`) or user signals completion |
| **Stage approved** | Orchestrator | Close Pi session, then commit via `commit` skill | Clean commit becomes next stage baseline |

## Hard Invariants

- **Explicit approval gates:** Obtain user approval before launching a stage, sending a follow-up/correction contract, advancing a checkpoint, closing Pi, or committing.
- **Clean commit boundaries:** Every new commit stage starts on a non-detached branch with a clean worktree (`git status --short` empty, empty index, `HEAD == baseline`) and a fresh Pi session. Never stash, reset, or absorb unrelated changes to force cleanliness.
- **Executor isolation:** [launch-stage.sh](./scripts/launch-stage.sh) injects [staged-executor.md](./references/staged-executor.md) automatically (the orchestrator does not need to read it), disables extensions/skills/prompts, exposes only `read,bash,edit,write`, and defaults to `openai-codex/gpt-6.3-astra` (`medium`), overridable via `--model` and `--thinking`. Pi is not sandboxed—run only in a trusted repository.
- **Zero Git mutation by Pi:** The executor never commits, pushes, switches branches, or rewrites history.
- **Bounded-wait handoff (no timer or ad-hoc polling):** After launching Pi or sending a follow-up, report `tmux attach-session -t <session>` (and `tmux switch-client -t <session>` if inside `tmux`) so the user can watch live if desired, then immediately run [wait-stage.sh](./scripts/wait-stage.sh) (default `--timeout 240`). `wait-stage.sh` blocks locally with zero LLM turns, returns immediately with repository checks and the persisted final response on completion (`exit 0`), exits non-zero with `Wait status: failed` on error/abort/empty output, or emits a compact 240s progress heartbeat (`Wait status: running`) that refreshes prompt cache warmth. Re-run `wait-stage.sh` while progress advances (up to 4 windows / ~16m before pausing to inspect or consult the user; run `inspect-stage.sh` immediately and abort/retry rather than waiting more windows if the first window emits `Warning:` with `0 toolResult` or progress stalls). Never schedule cron/timers, run `sleep`, or poll `tmux` / `inspect-stage.sh` in a loop.
- **Evidence over reports:** `wait-stage.sh` completion (or a user "done" message) triggers review; Pi's report never substitutes for inspecting the diff and rerunning required validation independently.

## Workflow

### 1. Plan & Approve Stage Brief
Agree on the solution, invariants, and commit-stage boundaries before coding (rolling-wave: detail only the current stage; keep later stages provisional). Inspect relevant code, call sites, and tests.

Present a concise stage brief in chat (outcome, scope/exclusions, key acceptance criteria, and required validation) and wait for explicit user approval—unless the user has already approved these stage boundaries and explicitly asked to launch immediately. Do **not** paste the full executor contract into chat unless the user asks to inspect it verbatim.

### 2. Write Contract & Launch Stage
Once approved, verify `git status --short` (empty), `git branch --show-current` (non-detached), and `git rev-parse HEAD` (matches baseline). Write the closed stage contract (observable outcomes and file/doc pointers rather than pre-written patches or repeated prose) directly to a temp file outside the repository, launch, and immediately delete the temp file:

```markdown
# Context
## Repository baseline
- Repository: <absolute path>
- Branch: <branch>
- HEAD: <full commit SHA>
- Worktree: clean

## Relevant sources
- <applicable AGENTS.md and design or implementation paths>

## Approved decisions and invariants
- <facts the executor must preserve>

## Scope
- <component, package, or directory boundary; not a brittle file allowlist>

## Expected touch points
- <likely files>

## Out of scope
- <explicit exclusions and later-stage work>

# Task
## Outcome
<observable result for this stage>

## Acceptance criteria
1. <verifiable behavior or failure mode>

## Required validation
Run after the final code change:
1. `<exact command>`

# Final instruction
Based on the repository state and approved contract above, implement only this stage. If the contract cannot be satisfied within its boundaries, report `blocked` rather than changing the plan.
```

```bash
<skill-dir>/scripts/launch-stage.sh new \
  --repo <repository> \
  --session <unique-tmux-session> \
  --baseline <full-commit-sha> \
  [--model <provider/model>] \
  [--thinking <level>] \
  < <temporary-prompt-file>
```

Record the printed Pi session ID (for crash recovery only), report the `tmux` attach command, and await completion per **Bounded-wait handoff** above without touching the worktree:

```bash
<skill-dir>/scripts/wait-stage.sh \
  --repo <repository> \
  --session <session> \
  --baseline <full-commit-sha> \
  [--timeout 240]
```

### 3. Freeze & Review
Once `wait-stage.sh` returns `Wait status: completed` (or the user explicitly asks you to check):

1. Review the structural checks, persisted final response (`ready_for_review` or `blocked`), and pane tail printed by `wait-stage.sh` (run `<skill-dir>/scripts/inspect-stage.sh --repo <repository> --session <session> --baseline <original-full-commit-sha>` if checking manually or needing deeper `--lines` scrollback).
2. Inspect all tracked, staged, and untracked changes against the contract. Reject scope creep, speculative abstractions, redundant defensive code, and parallel legacy paths.
3. Trace acceptance criteria through production paths, callers, and tests; independently rerun every required validation command (plus targeted checks for risks spotted in review).
4. Report either concrete findings or `accepted_for_user_review`, then wait for the user.

### 4. Follow-up / Correction Loop
If review finds in-scope issues, align on the concise correction items and required re-validation with the user (already covered if the user approves the Step 3 findings directly). Do **not** paste the full correction prompt into chat unless requested. Once approved, write the correction contract directly to a uniquely named temp file, confirm the pane is idle, and send a one-line file pointer (never paste multiline prompts into `tmux`):

```bash
<skill-dir>/scripts/send-followup.sh --session <session> --prompt-file <absolute-path>
```

Keep the temp file while awaiting completion via `wait-stage.sh` per **Bounded-wait handoff** above until Pi returns `ready_for_review` or `blocked`, then delete it when starting Step 3.

### 5. Finish & Commit
After explicit user approval of the stage:

1. Close Pi gracefully: `<skill-dir>/scripts/finish-stage.sh --session <session>` (never kill the session automatically if graceful exit times out).
2. Reconfirm branch, `HEAD`, and worktree, then create one coherent commit with the `commit` skill.
3. Confirm the worktree is clean before starting any next stage in a fresh Pi session.

## Rare Paths & Blockers

- For multi-checkpoint waves within a single commit stage or abnormal-exit crash recovery (`resume`), read [checkpoints-and-recovery.md](./references/checkpoints-and-recovery.md).
- On `blocked`: inspect the evidence without discarding partial work or broadening scope automatically, then decide with the user whether to refine instructions, revise the contract, authorize an action, switch models, or stop.
