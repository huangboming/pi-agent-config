---
name: pi-adversarial-review
description: Run a read-only adversarial review of diffs or plans via Pi (tmux). Never edits code.
compatibility: Requires git, tmux, jq, shasum, Pi, and the selected Pi model (default openai-codex/gpt-6.1-sol).
---

# Pi Adversarial Review

Launch an independent reviewer in an interactive Pi `tmux` session to challenge code changes or plans—focusing on functionality, overall architecture, readability/maintainability, unnecessary complexity, test value, and user-facing documentation—without letting the author session grade its own work. Both the user and orchestrator can watch the live `tmux` pane and inspect persisted outputs.

## Boundaries

- **Read-only reviewer:** [launch-review.sh](./scripts/launch-review.sh) injects [adversarial-reviewer.md](./references/adversarial-reviewer.md), disables extensions/skills/prompts, exposes only `read,bash` (no `edit,write`), and defaults to `openai-codex/gpt-6.1-sol` (`xhigh`), overridable via `--model` and `--thinking`.
- **Dirty worktree friendly:** Unlike `pi-stage-execute`, dirty worktrees, staged changes, and detached `HEAD` are allowed. `launch-review.sh` hashes the worktree state at launch so `inspect-review.sh` detects any unexpected mutation.
- **Trusted repos only:** Pi has no built-in sandbox; run only in a trusted repository.
- **User-driven handoff (no polling):** After launching the review session, report the `tmux attach-session` command and end your turn immediately. Never poll `tmux`, run `inspect-review.sh`, `sleep`, or schedule timers to check progress—wait for the user to notify you (unless the user explicitly asks you to check).

## Workflow

### 1. Write a Lean Review Brief
Give the reviewer **pointers, intent, and invariants**—never paste large diffs or full files it can read directly via `git diff` and `read`, and omit your trial-and-error history or author rationalizations so you do not anchor the reviewer to your own blind spots.

```markdown
# Review target
- Repository: <absolute path>
- Kind: <uncommitted diff | staged diff | branch diff against <base> | commit range <a..b> | plan/design>
- Scope: <affected paths, modules, or plan file path>

# Intent and invariants
- <requested outcome, compatibility constraints, and boundaries that must hold>

# Suggested checks
- <optional fast, read-only lint, typecheck, or test commands>

# Specific risks to challenge
- <edge cases, concurrency/state transitions, or assumptions most likely to break>
```

If the user has not already asked to launch immediately, let them adjust focus areas first.

### 2. Launch Review Session
Write the brief to a temp file outside the repository, launch, and immediately delete the temp file:

```bash
<skill-dir>/scripts/launch-review.sh \
  --repo <repository> \
  --session <unique-tmux-session> \
  [--model <provider/model>] \
  [--thinking <level>] \
  < <temporary-prompt-file>
```

Report the exact `tmux attach-session -t <session>` command (and `tmux switch-client -t <session>` if already inside `tmux`) so the user can watch or ask follow-up questions directly, then end your turn immediately. Do not poll `tmux`, set timers, or run `inspect-review.sh` until the user notifies you.

### 3. Inspect & Calibrate Findings
Only after the user notifies you that the reviewer is done (or explicitly asks you to check):

1. Run `<skill-dir>/scripts/inspect-review.sh --repo <repository> --session <session>`.
2. Check `Worktree integrity:` first. If it prints `WARNING: WORKTREE CHANGED SINCE LAUNCH`, inspect `git status` and `git diff` before proceeding.
3. Read the persisted final response and pane transcript, and confirm the editor is idle.
4. **Calibrate independently with a per-finding disposition:** Verify every finding against the actual code or plan. Do **not** dismiss a real bug out of optimism, and do **not** blindly adopt speculative or over-defensive suggestions. For each blocking finding, report an explicit disposition—**Accept** (with minimal fix), **Reject** (with direct code or test evidence), or **Trade-off** (concise decision for the user).

### 4. Close Session
Once review and any user follow-up in `tmux` are done, close cleanly without force-killing:

```bash
<skill-dir>/scripts/finish-review.sh --session <session>
```
