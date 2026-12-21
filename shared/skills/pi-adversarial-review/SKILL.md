---
name: pi-adversarial-review
description: Run a cold-start, read-only adversarial review of diffs or plans in an isolated Pi (tmux) session to avoid author self-grading; use review for contextual in-session PR or architecture reviews.
compatibility: Requires git, tmux, jq, shasum, Pi, and the selected Pi model (default openai-codex/gpt-6.3-astra).
---

# Pi Adversarial Review

Launch an independent reviewer in an interactive Pi `tmux` session to challenge code changes or plans—focusing on functionality, overall architecture, readability/maintainability, unnecessary complexity, test value, and user-facing documentation—without letting the author session grade its own work. Both the user and orchestrator can watch the live `tmux` pane and inspect persisted outputs.

## Boundaries

- **Read-only reviewer:** [launch-review.sh](./scripts/launch-review.sh) injects [adversarial-reviewer.md](./references/adversarial-reviewer.md) automatically (do not read it in the orchestrator), disables extensions/skills/prompts, and exposes only `read,bash` (no `edit,write`).
- **Fail-closed model routing:**
  - Canonical default is `openai-codex/gpt-6.3-astra` (`medium`), overridable via `--model` and `--thinking`.
  - Never carry another model's elevated thinking level (such as `max`) onto `gpt-6.3-astra`.
  - If the reviewer stalls, hits quota, or returns `Wait status: failed`, close and report fail-closed instead of silently substituting an unapproved model.
  - If a local model is explicitly requested for a pre-check, note it as degraded coverage in the handoff.
- **Dirty worktree friendly:** Unlike `pi-stage-execute`, dirty worktrees, staged changes, and detached `HEAD` are allowed. `launch-review.sh` hashes the worktree state at launch so `wait-review.sh` and `inspect-review.sh` detect any unexpected mutation.
- **Trusted repos only:** Pi has no built-in sandbox; run only in a trusted repository.
- **Bounded-wait handoff (no timer or ad-hoc polling):** After launching the review session, report `tmux attach-session -t <session>` (and `tmux switch-client -t <session>` if inside `tmux`) so the user can watch live if desired, then immediately run [wait-review.sh](./scripts/wait-review.sh) (default `--timeout 240`). `wait-review.sh` blocks locally with zero LLM turns, returns immediately with worktree integrity and the persisted final response on completion (`exit 0`), exits non-zero with `Wait status: failed` on error/abort/empty output, or emits a compact 240s progress heartbeat (`Wait status: running`) that refreshes prompt cache warmth. Re-run `wait-review.sh` while progress advances (up to 4 windows / ~16m before pausing to inspect or consult the user; run `inspect-review.sh` immediately and abort/retry rather than waiting more windows if the first window emits `Warning:` with `0 toolResult` or progress stalls). Never schedule cron/timers, run `sleep`, or poll `tmux` / `inspect-review.sh` in a loop.

## Workflow

### 1. Write a Lean Review Brief
Give the reviewer **pointers, intent, and invariants**—never paste large diffs or full files it can read directly via `git diff` and `read`, omit trial-and-error history or author rationalizations, and do not repeat read-only rules already injected by `launch-review.sh` (keep the brief concise, roughly 15–30 lines). For a follow-up verification review, set `Kind` to `verification review of <prev-sha>..HEAD` and list the prior accepted findings to verify so the reviewer checks fix completeness and regressions without reopening an open-ended hunt over unchanged code.

```markdown
# Review target
- Repository: <absolute path>
- Kind: <uncommitted diff | staged diff | branch diff against <base> | commit range <a..b> | verification review of <prev-sha>..HEAD | plan/design>
- Scope: <affected paths, modules, or plan file path>

# Intent and invariants
- <requested outcome, compatibility constraints, and boundaries that must hold>

# Suggested checks
- <optional fast, read-only lint, typecheck, or test commands>

# Specific risks to challenge
- <edge cases, concurrency/state transitions, or assumptions most likely to break>
```

If the user has not already asked to launch immediately, let them adjust focus areas first.

### 2. Launch & Await Review Session
Write the brief to a temp file outside the repository, launch, immediately delete the temp file, report the `tmux` attach command, and await completion per **Bounded-wait handoff** above:

```bash
<skill-dir>/scripts/launch-review.sh \
  --repo <repository> \
  --session <unique-tmux-session> \
  [--model <provider/model>] \
  [--thinking <level>] \
  < <temporary-prompt-file>

<skill-dir>/scripts/wait-review.sh \
  --repo <repository> \
  --session <unique-tmux-session> \
  [--timeout 240]
```

### 3. Inspect & Calibrate Findings
Once `wait-review.sh` returns `Wait status: completed` (or the user explicitly asks you to check):

1. Review the output from `wait-review.sh` (or run `<skill-dir>/scripts/inspect-review.sh --repo <repository> --session <session>` if checking manually or needing deeper `--lines` scrollback).
2. Check `Worktree integrity:` first. If it prints `WARNING: WORKTREE CHANGED SINCE LAUNCH`, inspect `git status` and `git diff` before proceeding.
3. Read the persisted final response and pane tail, confirming the review turn completed cleanly.
4. **Calibrate independently with a per-finding disposition:** Verify every finding against the actual code or plan. Do **not** dismiss a real bug out of optimism, and do **not** blindly adopt speculative or over-defensive suggestions. For each blocking finding, report an explicit disposition—**Accept** (with minimal fix), **Reject** (with direct code or test evidence), or **Trade-off** (concise decision for the user).

### 4. Close Session
Once review and any user follow-up in `tmux` are done, close cleanly without force-killing:

```bash
<skill-dir>/scripts/finish-review.sh --session <session>
```
