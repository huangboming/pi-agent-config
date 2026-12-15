#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage:
  send-followup.sh --session NAME --prompt-file ABSOLUTE_PATH [--retry-unsubmitted]

Sends a follow-up exploitation/deepening instruction to an idle Pi red-team tmux
pane telling it to read the approved follow-up brief from a temporary file,
advancing @red_team_turn_cursor so wait-redteam.sh tracks the new turn cleanly.
Keep the temporary file until wait-redteam.sh completes, then delete it.
EOF
}

fail() {
  printf 'send-followup: %s\n' "$*" >&2
  exit 1
}

session=
prompt_file=
retry_unsubmitted=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --session)
      [[ $# -ge 2 ]] || fail "--session requires a name"
      session=$2
      shift 2
      ;;
    --prompt-file)
      [[ $# -ge 2 ]] || fail "--prompt-file requires a path"
      prompt_file=$2
      shift 2
      ;;
    --retry-unsubmitted)
      retry_unsubmitted=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      fail "unknown argument: $1"
      ;;
  esac
done

[[ -n "$session" ]] || fail "--session is required"
[[ "$session" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$ ]] || fail "session must match [A-Za-z0-9][A-Za-z0-9_-]{0,79}"
[[ -n "$prompt_file" ]] || fail "--prompt-file is required"
[[ "$prompt_file" == /* ]] || fail "--prompt-file must be an absolute path"
[[ -f "$prompt_file" && -r "$prompt_file" ]] || fail "prompt file does not exist or is not readable: $prompt_file"
[[ -s "$prompt_file" ]] || fail "prompt file is empty: $prompt_file"
LC_ALL=C grep -q '[^[:space:]]' "$prompt_file" || fail "prompt file contains only whitespace: $prompt_file"
for command_name in tmux jq ps awk wc tail find; do
  command -v "$command_name" >/dev/null 2>&1 || fail "required command not found: $command_name"
done
tmux has-session -t "=$session" 2>/dev/null || fail "tmux session does not exist: $session"

pane_count=$(tmux list-panes -t "=$session" -F '#{pane_id}' | wc -l | tr -d '[:space:]')
[[ "$pane_count" == "1" ]] || fail "tmux session must contain exactly one pane: $session"
pane=$(tmux list-panes -t "=$session" -F '#{pane_id}')
pane_dead=$(tmux display-message -p -t "$pane" '#{pane_dead}')
[[ "$pane_dead" == "0" ]] || fail "tmux pane is not live: $session"
pane_command=$(tmux display-message -p -t "$pane" '#{pane_current_command}')
pane_pid=$(tmux display-message -p -t "$pane" '#{pane_pid}')
pane_process=$(ps -p "$pane_pid" -o comm= 2>/dev/null | awk '{$1=$1; print}')
[[ "$pane_process" == "pi" ]] || fail "tmux pane is not running Pi: $session (tmux command: $pane_command, process: ${pane_process:-unknown})"
executor=$(tmux show-options -v -t "$session" @red_team_executor 2>/dev/null || true)
[[ "$executor" == "pi" ]] || fail "tmux session is not marked as a Pi red-team session: $session"
pi_session_id=$(tmux show-options -v -t "$session" @red_team_pi_session_id 2>/dev/null || true)
[[ -n "$pi_session_id" ]] || fail "tmux session lacks the Pi session ID"
prev_cursor=$(tmux show-options -v -t "$session" @red_team_turn_cursor 2>/dev/null || printf '0')
[[ "$prev_cursor" =~ ^[0-9]+$ ]] || prev_cursor=0

session_root=${PI_CODING_AGENT_SESSION_DIR:-$HOME/.pi/agent/sessions}
session_file=
if [[ -d "$session_root" ]]; then
  while IFS= read -r candidate; do
    [[ -z "$session_file" ]] || fail "multiple Pi session files found for ID $pi_session_id"
    session_file=$candidate
  done < <(find "$session_root" -type f -name "*${pi_session_id}*.jsonl" -print 2>/dev/null)
fi
[[ -n "$session_file" && -f "$session_file" ]] || fail "no persisted Pi session file found yet for ID $pi_session_id"

total_lines=$(wc -l < "$session_file" | tr -d '[:space:]')
if (( total_lines <= prev_cursor )) && [[ "$retry_unsubmitted" != true ]]; then
  fail "previous turn has not produced new session entries yet; wait for completion or pass --retry-unsubmitted after clearing unsubmitted TUI input"
fi

is_idle=$(jq -r -s '
  [ .[] | select(.type == "message" and (.message | type == "object")) ] as $msgs |
  ($msgs | last) as $last |
  if ($msgs | length) > 0
    and ($last.message.role == "assistant")
    and (($last.message.stopReason // "") != "")
    and (($last.message.stopReason // "") != "toolUse") then
    "yes"
  else
    "no"
  end
' "$session_file" 2>/dev/null || printf 'no')
[[ "$is_idle" == "yes" ]] || fail "Pi session is still mid-turn according to persisted session state: $session"

tmux set-option -t "$session" @red_team_turn_cursor "$total_lines"
tmux set-option -t "$session" @red_team_turn_started_at "$(date +%s)"

instruction="Read $prompt_file completely and execute this follow-up red-team probe round under the same read-only, /tmp-isolated, clean-teardown boundaries. Return the updated structured output sections and remain idle."
tmux send-keys -t "$pane" -l "$instruction"
tmux send-keys -t "$pane" Enter

printf 'Sent follow-up instruction to Pi red-team session %q.\n' "$session"
printf 'Keep the prompt file until wait-redteam.sh completes: %s\n' "$prompt_file"
