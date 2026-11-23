---
name: pi-stage-execute
description: >-
  Execute an approved, bounded implementation stage in an interactive Pi tmux
  session using openai-codex/gpt-6.1-sol at xhigh reasoning by default. Use only
  when the user explicitly asks to delegate a closed implementation contract to
  Pi; do not use for investigation, open-ended design, trivial edits, or
  read-only review (use pi-adversarial-review instead).
compatibility: Requires git, tmux, jq, Pi, and the selected Pi model (default openai-codex/gpt-6.1-sol).
---

# Pi Stage Execute

Orchestrate bounded implementation through an interactive Pi executor while keeping design, review, and Git history under orchestrator and user control.

## Ownership State Machine

| State | Who owns worktree | Orchestrator allowed | Exit transition |
| :--- | :--- | :--- | :--- |
| **Executing** | Pi + user | Wait only (never inspect or edit) | Pi reports `ready_for_review` or `blocked` and is idle |
| **Frozen for review** | Orchestrator (read-only) | Inspect diff, run validation, report findings | Approved → next checkpoint or Stage approved; issues → Fixing |
| **Fixing** | Pi + user | Wait only (all prior review/validation is invalidated) | Pi reports `ready_for_review` or `blocked` and is idle |
| **Stage approved** | Orchestrator | Close Pi session, then commit via `commit` skill | Clean commit becomes next stage baseline |

## Hard Invariants

- **Explicit approval gates:** Obtain user approval before launching a stage, sending a follow-up/correction contract, advancing a checkpoint, closing Pi, or committing.
- **Clean commit boundaries:** Every new commit stage starts on a non-detached branch with a clean worktree (`git status --short` empty, empty index, `HEAD == baseline`) and a fresh Pi session. Never stash, reset, or absorb unrelated changes to force cleanliness.
- **Executor isolation:** [launch-stage.sh](./scripts/launch-stage.sh) injects [staged-executor.md](./references/staged-executor.md), disables extensions/skills/prompts, exposes only `read,bash,edit,write`, and defaults to `openai-codex/gpt-6.1-sol` (`xhigh`), overridable via `--model` and `--thinking`. Pi is not sandboxed—run only in a trusted repository.
- **Zero Git mutation by Pi:** The executor never commits, pushes, switches branches, or rewrites history.
- **Evidence over reports:** Pi's report and user "done" messages trigger review; they never substitute for inspecting the diff and rerunning required validation independently.

## Workflow

### 1. Plan & Write Stage Contract
Agree on the solution, invariants, and commit-stage boundaries before coding (rolling-wave: detail only the current stage; keep later stages provisional). Inspect relevant code, call sites, and tests, then draft a closed contract specifying observable outcomes rather than pre-writing the patch:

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

Show the exact contract to the user and wait for explicit approval.

### 2. Launch Stage
Verify `git status --short` (empty), `git branch --show-current` (non-detached), and `git rev-parse HEAD` (matches baseline). Write the approved contract to a temp file outside the repository, launch, and immediately delete the temp file:

```bash
<skill-dir>/scripts/launch-stage.sh new \
  --repo <repository> \
  --session <unique-tmux-session> \
  --baseline <full-commit-sha> \
  [--model <provider/model>] \
  [--thinking <level>] \
  < <temporary-prompt-file>
```

Record the printed Pi session ID (for crash recovery only), report `tmux attach-session -t <session>`, and wait without touching the worktree.

### 3. Freeze & Review
When Pi has returned `ready_for_review` or `blocked` and is idle:

1. Run `<skill-dir>/scripts/inspect-stage.sh --repo <repository> --session <session> --baseline <original-full-commit-sha>`. Confirm structural checks pass, read the persisted final response and pane transcript, and manually confirm the editor is idle (`stopReason` alone does not prove idleness).
2. Inspect all tracked, staged, and untracked changes against the contract. Reject scope creep, speculative abstractions, redundant defensive code, and parallel legacy paths.
3. Trace acceptance criteria through production paths, callers, and tests; independently rerun every required validation command (plus targeted checks for risks spotted in review).
4. Report either concrete findings or `accepted_for_user_review`, then wait for the user.

### 4. Follow-up / Correction Loop
If review finds in-scope issues, show the exact correction contract to the user for approval, write it to a uniquely named temp file, confirm the pane is idle, and send a one-line file pointer (never paste multiline prompts into `tmux`):

```bash
<skill-dir>/scripts/send-followup.sh --session <session> --prompt-file <absolute-path>
```

Keep the temp file until Pi returns `ready_for_review` or `blocked`, then delete it.

### 5. Finish & Commit
After explicit user approval of the stage:

1. Close Pi gracefully: `<skill-dir>/scripts/finish-stage.sh --session <session>` (never kill the session automatically if graceful exit times out).
2. Reconfirm branch, `HEAD`, and worktree, then create one coherent commit with the `commit` skill.
3. Confirm the worktree is clean before starting any next stage in a fresh Pi session.

## Rare Paths & Blockers

- For multi-checkpoint waves within a single commit stage or abnormal-exit crash recovery (`resume`), read [checkpoints-and-recovery.md](./references/checkpoints-and-recovery.md).
- On `blocked`: inspect the evidence without discarding partial work or broadening scope automatically, then decide with the user whether to refine instructions, revise the contract, authorize an action, switch models, or stop.
