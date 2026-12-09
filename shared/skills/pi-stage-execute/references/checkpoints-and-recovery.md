# Checkpoints and Crash Recovery

Read this reference only when a single commit stage needs intermediate review checkpoints or when a Pi stage process exits unexpectedly before stage approval.

## Multi-Checkpoint Stages

Use review checkpoints only when an uncommitted implementation wave materially reduces rework inside the same commit boundary. Never add checkpoints for trivial sequencing or status updates.

- Agree on the complete stage outcome, checkpoint order, temporary integration limits, and final gates in the initial contract before launch.
- Keep one Pi conversation and the original Git baseline across all checkpoints and correction loops; do not commit intermediate checkpoints.
- Deliver each subsequent checkpoint contract through `scripts/send-followup.sh` only after the prior checkpoint passes both orchestrator and user review.
- Every later wave invalidates prior stage-level review (and invalidates an earlier checkpoint's review if its assumptions or code change). The final checkpoint must close the stage and pass all final gates.
- If the user decides to commit at a checkpoint boundary, treat it as a completed commit stage: close Pi via `scripts/finish-stage.sh`, commit, and start a fresh session for remaining work.

## Crash Recovery (`resume`)

`resume` is strictly for recovering an abnormal Pi/tmux exit before stage approval—never across a commit boundary.

Before running `resume`, independently verify all four preconditions (stop if any fails):

1. Branch and `HEAD` still match the original stage baseline.
2. The Git index is empty (`git diff --cached --quiet`).
3. Every uncommitted change in the worktree belongs to this stage.
4. No other Pi conversation has been started in this repository.

Launch recovery with the original Pi session ID printed by `launch-stage.sh new`:

```bash
<skill-dir>/scripts/launch-stage.sh resume \
  --repo <repository> \
  --session <unique-tmux-session> \
  --baseline <original-full-commit-sha> \
  --pi-session-id <original-pi-session-id> \
  [--model <provider/model>] \
  [--thinking <level>] \
  < <temporary-correction-prompt-file>
```

Delete the temporary prompt file immediately after the launcher returns.

## TUI Input Recovery

If a follow-up instruction was partially submitted or garbled in the Pi TUI, do not layer another message on top of ambiguous state. Have the user clear the unsubmitted input or rewind Pi to the last frozen checkpoint, reconfirm pane and worktree state, then invoke `scripts/send-followup.sh` once (passing `--retry-unsubmitted` only when the prior prompt was cleared before ever reaching Pi).
