---
name: pi-real-test
description: Run real, live behavioral verification of changes in an isolated Pi (tmux) session. Never edits repository code.
compatibility: Requires git, tmux, jq, shasum, Pi, and the selected Pi model (default openai-codex/gpt-6.1-sol).
---

# Pi Real Test

Launch an independent tester in an interactive Pi `tmux` session to exercise the real build, CLI, service, or workflow end-to-end—verifying observable behavior instead of trusting unit tests or author assumptions. Both the user and orchestrator can watch the live `tmux` pane, interact if needed, and inspect persisted outputs.

## Boundaries

- **No source mutation:** [launch-test.sh](./scripts/launch-test.sh) injects [real-tester.md](./references/real-tester.md), disables extensions/skills/prompts, exposes only `read,bash` (no `edit,write`), and defaults to `openai-codex/gpt-6.1-sol` (`xhigh`), overridable via `--model` and `--thinking`.
- **Isolated side effects & clean worktree:** Dirty worktrees, staged changes, and detached `HEAD` are allowed at launch. `launch-test.sh` hashes the worktree state at launch so `inspect-test.sh` detects accidental source edits or leftover untracked artifacts. Stateful checks should use temp directories, isolated `HOME`, ephemeral ports, and clean up spawned processes.
- **Trusted repos only:** Pi has no built-in sandbox; run only in a trusted repository and state explicitly in the brief if any external/network/credentialed action is authorized.
- **User-driven handoff (no polling):** After launching the test session, report the `tmux attach-session` command (and `tmux switch-client` if inside `tmux`) and end your turn immediately. Never poll `tmux`, run `inspect-test.sh`, `sleep`, or schedule timers to check progress—wait for the user to notify you (unless the user explicitly asks you to check).

## Workflow

### 1. Write a Lean Test Brief
Give the tester **entry points, scenarios, isolation rules, and risks**—do not paste large files it can inspect directly via `read` or `git diff`, and omit author assumptions or trial-and-error history so the tester verifies behavior independently.

```markdown
# Test target
- Repository: <absolute path>
- Change summary: <what changed and which entry points / binaries / services / UIs to exercise>

# Scenarios to verify
1. <primary happy-path workflow through the real interface>
2. <edge case, invalid input, error message, or exit code>
3. <state persistence, idempotence, or failure recovery if applicable>

# Environment and isolation rules
- <how to build/start the target, isolated HOME / temp dir / ephemeral port constraints>
- <allowed vs forbidden side effects, external services, or credentials>

# Specific risks to probe
- <regressions, startup/shutdown behavior, or assumptions most likely to fail in real execution>
```

If the user has not already asked to launch immediately, let them adjust scenarios or environment boundaries first.

### 2. Launch Test Session
Write the brief to a temp file outside the repository, launch, and immediately delete the temp file:

```bash
<skill-dir>/scripts/launch-test.sh \
  --repo <repository> \
  --session <unique-tmux-session> \
  [--model <provider/model>] \
  [--thinking <level>] \
  < <temporary-prompt-file>
```

Report the exact `tmux attach-session -t <session>` command (and `tmux switch-client -t <session>` if already inside `tmux`) so the user can watch live execution or intervene directly, then end your turn immediately. Do not poll `tmux`, set timers, or run `inspect-test.sh` until the user notifies you.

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
