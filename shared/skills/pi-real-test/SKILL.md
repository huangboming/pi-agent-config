---
name: pi-real-test
description: Run real, live behavioral verification of changes in an isolated Pi (tmux) session. Never edits repository code.
compatibility: Requires git, tmux, jq, shasum, python3, Pi, and an available Pi model (prefers local-vllm/deepseek-v4.1-flash with automatic fallback to openai-codex/gpt-6.3-astra).
---

# Pi Real Test

Launch an independent tester in an interactive Pi `tmux` session to exercise the real build, CLI, service, or workflow end-to-end—verifying observable behavior instead of trusting unit tests or author assumptions. Both the user and orchestrator can watch the live `tmux` pane, interact if needed, and inspect persisted outputs.

## Boundaries

- **No source mutation & local-first model routing:** [launch-test.sh](./scripts/launch-test.sh) injects [real-tester.md](./references/real-tester.md) automatically (the orchestrator does not need to read it), disables extensions/skills/prompts, and exposes only `read,bash` (no `edit,write`). By default, it probes `local-vllm/deepseek-v4.1-flash` via Pi's local `models.json` and automatically falls back to `openai-codex/gpt-6.3-astra` with an explicit `Model fallback:` notice when the local endpoint or model is unavailable. When `--thinking` is omitted, it defaults to `high` for `local-vllm/deepseek-v4.1-flash` (which supports `off`/`low`/`high`/`max`, no `medium`; use `low` for simple smoke scripts and avoid `max` overhead) and `medium` for fallback `openai-codex/gpt-6.3-astra`—never carry another model's elevated thinking level onto `gpt-6.3-astra`. Passing `--model` explicitly uses that model directly (add `--fallback` to keep automatic fallback). If the local model drops mid-run (`wait-test.sh` exits non-zero with `Wait status: failed` or stalls), close the session, confirm worktree cleanliness, and re-run with `--model openai-codex/gpt-6.3-astra --thinking medium`.
- **Isolated side effects & clean worktree:** Dirty worktrees, staged changes, and detached `HEAD` are allowed. `launch-test.sh` hashes the worktree so `wait-test.sh` and `inspect-test.sh` detect source edits or leftover artifacts; stateful checks use `/tmp`, isolated `HOME`, ephemeral ports, and clean up spawned processes.
- **Trusted repos only:** Pi has no built-in sandbox; run only in trusted repositories and authorize any external, network, or credentialed actions explicitly in the plan.
- **Bounded-wait handoff (no timer or ad-hoc polling):** After launching `tmux`, report `tmux attach-session -t <session>` (and `tmux switch-client -t <session>` if inside `tmux`) so the user can watch live if desired, then immediately run [wait-test.sh](./scripts/wait-test.sh) (default `--timeout 240`). `wait-test.sh` blocks locally with zero LLM turns, returns immediately with worktree integrity and the persisted final response on completion (`exit 0`), exits non-zero with `Wait status: failed` on error/abort/empty output, or emits a compact 240s progress heartbeat (`Wait status: running`) that refreshes prompt cache warmth. Re-run `wait-test.sh` while progress advances (up to 4 windows / ~16m before pausing to inspect or consult the user; run `inspect-test.sh` immediately and abort/retry rather than waiting more windows if the first window emits `Warning:` with `0 toolResult` or progress stalls). Never schedule cron/timers, run `sleep`, or poll `tmux` / `inspect-test.sh` in a loop.

## Workflow

### 1. Inspect Workspace & Approve Test Plan
Inspect the repository diff, real entry points (build/start commands, binaries, CLI/HTTP/TUI interfaces), local runtime dependencies, and isolation constraints—never guess commands or environment setup.

Present a concise, workspace-grounded test plan using the brief structure below (plus any manual-only or unauthorized blind spots) and wait for user approval or adjustments—unless the user already approved it and explicitly asked to launch immediately. Keep it lean: pointers and concrete scenarios only; omit large file contents, author assumptions, trial-and-error history, and read-only/isolation rules already injected by `launch-test.sh`.

```markdown
# Test target
- Repository: <absolute path>
- Change summary: <what changed and exact entry points / binaries / services / UIs to exercise>

# Approved scenarios (required baseline)
1. <primary happy-path workflow and expected observable outcome>
2. <edge case, invalid input, error message, or exit code>
3. <state persistence, idempotence, or failure recovery if applicable>

# Environment and isolation rules
- <verified build/start commands, isolated HOME / temp dir / ephemeral port constraints, teardown rules>
- <allowed vs forbidden side effects, external services, or credentials>

# Specific risks to probe
- <regressions, startup/shutdown behavior, or assumptions most likely to fail in real execution>
```

### 2. Launch & Await Test Session
Once approved, write the brief to a temp file outside the repository, launch, immediately delete the temp file, report the `tmux` attach command, and await completion per **Bounded-wait handoff** above:

```bash
<skill-dir>/scripts/launch-test.sh \
  --repo <repository> \
  --session <unique-tmux-session> \
  [--model <provider/model>] \
  [--fallback <provider/model>] \
  [--thinking <level>] \
  < <temporary-prompt-file>

<skill-dir>/scripts/wait-test.sh \
  --repo <repository> \
  --session <unique-tmux-session> \
  [--timeout 240]
```

### 3. Inspect & Calibrate Findings
Once `wait-test.sh` returns `Wait status: completed` (or the user explicitly asks you to check):

1. Review the output from `wait-test.sh` (or run `<skill-dir>/scripts/inspect-test.sh --repo <repository> --session <session>` if checking manually or needing deeper `--lines` scrollback).
2. Check `Worktree integrity:` first. If it prints `WARNING: WORKTREE CHANGED SINCE LAUNCH`, inspect `git status` and `git diff` to distinguish leftover test artifacts from accidental source mutations before proceeding.
3. Read the persisted final response and pane tail, confirming the test turn completed cleanly.
4. **Calibrate independently with a per-failure disposition:** Reproduce or verify reported failures against the actual code and environment. Do **not** dismiss a real failure as flakiness without evidence, and do **not** treat an environment-setup snag as a product defect without checking. For each failure, report an explicit disposition—**Confirmed** (minimal fix/next step), **Environment / test snag** (with evidence), or **Deferred** (reason and remaining risk).

### 4. Close Session
Once verification and any user follow-up in `tmux` are done, close cleanly without force-killing:

```bash
<skill-dir>/scripts/finish-test.sh --session <session>
```
