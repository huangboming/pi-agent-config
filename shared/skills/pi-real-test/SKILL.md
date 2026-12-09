---
name: pi-real-test
description: Run real, live behavioral verification of changes in an isolated Pi (tmux) session. Never edits repository code.
compatibility: Requires git, tmux, jq, shasum, Pi, and the selected Pi model (default openai-codex/gpt-6.1-sol).
---

# Pi Real Test

Launch an independent tester in an interactive Pi `tmux` session to exercise the real build, CLI, service, or workflow end-to-end—verifying observable behavior instead of trusting unit tests or author assumptions. Both the user and orchestrator can watch the live `tmux` pane, interact if needed, and inspect persisted outputs.

## Boundaries

- **No source mutation:** [launch-test.sh](./scripts/launch-test.sh) injects [real-tester.md](./references/real-tester.md) automatically (the orchestrator does not need to read it), disables extensions/skills/prompts, exposes only `read,bash` (no `edit,write`), and defaults to `openai-codex/gpt-6.1-sol` (`xhigh`), overridable via `--model` and `--thinking`.
- **Isolated side effects & clean worktree:** Dirty worktrees, staged changes, and detached `HEAD` are allowed. `launch-test.sh` hashes the worktree so `inspect-test.sh` detects source edits or leftover artifacts; stateful checks use `/tmp`, isolated `HOME`, ephemeral ports, and clean up spawned processes.
- **Trusted repos only:** Pi has no built-in sandbox; run only in trusted repositories and authorize any external, network, or credentialed actions explicitly in the plan.
- **User-driven handoff (no polling):** After launching `tmux`, report `tmux attach-session -t <session>` (and `tmux switch-client -t <session>` if inside `tmux`) and end your turn immediately. Never poll `tmux`, run `inspect-test.sh`, `sleep`, or schedule timers until the user notifies you (or explicitly asks to check).

## Workflow

### 1. Inspect Workspace & Approve Test Plan
Inspect the repository diff, real entry points (build/start commands, binaries, CLI/HTTP/TUI interfaces), local runtime dependencies, and isolation constraints—never guess commands or environment setup.

Present a concise, workspace-grounded test plan using the brief structure below (plus any manual-only or unauthorized blind spots) and wait for user approval or adjustments—unless the user already approved it and explicitly asked to launch immediately. Keep it lean: pointers and concrete scenarios only; omit large file contents, author assumptions, or trial-and-error history.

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

### 2. Launch Test Session
Once approved, write the brief to a temp file outside the repository, launch, immediately delete the temp file, and hand off to the user per **User-driven handoff** above:

```bash
<skill-dir>/scripts/launch-test.sh \
  --repo <repository> \
  --session <unique-tmux-session> \
  [--model <provider/model>] \
  [--thinking <level>] \
  < <temporary-prompt-file>
```

### 3. Inspect & Calibrate Findings
Only after the user notifies you that the tester is done (or explicitly asks you to check):

1. Run `<skill-dir>/scripts/inspect-test.sh --repo <repository> --session <session>`.
2. Check `Worktree integrity:` first. If it prints `WARNING: WORKTREE CHANGED SINCE LAUNCH`, inspect `git status` and `git diff` to distinguish leftover test artifacts from accidental source mutations before proceeding.
3. Read the persisted final response and pane transcript, and confirm the editor is idle.
4. **Calibrate independently with a per-failure disposition:** Reproduce or verify reported failures against the actual code and environment. Do **not** dismiss a real failure as flakiness without evidence, and do **not** treat an environment-setup snag as a product defect without checking. For each failure, report an explicit disposition—**Confirmed** (minimal fix/next step), **Environment / test snag** (with evidence), or **Deferred** (reason and remaining risk).

### 4. Close Session
Once verification and any user follow-up in `tmux` are done, close cleanly without force-killing:

```bash
<skill-dir>/scripts/finish-test.sh --session <session>
```
