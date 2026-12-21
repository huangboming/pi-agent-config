#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage:
  inspect-test.sh --repo PATH --session NAME [--lines COUNT]

Validates the real-test tmux session, checks whether the repository worktree was
mutated since launch, and prints the persisted Pi final response and recent
pane transcript.
EOF
}

fail() {
  printf 'inspect-test: %s\n' "$*" >&2
  exit 1
}

worktree_fingerprint() {
  local target_repo=$1
  {
    git -C "$target_repo" rev-parse HEAD 2>/dev/null || printf 'UNBORN\n'
    printf '\0'
    git -C "$target_repo" status --porcelain=v1 --untracked-files=normal
    printf '\0'
    git -C "$target_repo" diff --no-ext-diff
    printf '\0'
    git -C "$target_repo" diff --cached --no-ext-diff
  } | shasum -a 256 | awk '{print $1}'
}

repo=
session=
lines=100

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo)
      [[ $# -ge 2 ]] || fail "--repo requires a path"
      repo=$2
      shift 2
      ;;
    --session)
      [[ $# -ge 2 ]] || fail "--session requires a name"
      session=$2
      shift 2
      ;;
    --lines)
      [[ $# -ge 2 ]] || fail "--lines requires a count"
      lines=$2
      shift 2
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

[[ -n "$repo" ]] || fail "--repo is required"
[[ -n "$session" ]] || fail "--session is required"
[[ "$session" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$ ]] || fail "session must match [A-Za-z0-9][A-Za-z0-9_-]{0,79}"
[[ "$lines" =~ ^[1-9][0-9]{0,3}$ ]] || fail "--lines must be an integer from 1 to 9999"

for command_name in git tmux jq ps awk shasum tail; do
  command -v "$command_name" >/dev/null 2>&1 || fail "required command not found: $command_name"
done

[[ -d "$repo" ]] || fail "repository path does not exist: $repo"
repo=$(git -C "$repo" rev-parse --show-toplevel 2>/dev/null) || fail "not a Git repository: $repo"
repo=$(cd "$repo" && pwd -P)
branch=$(git -C "$repo" symbolic-ref --quiet --short HEAD 2>/dev/null || printf 'DETACHED')
head_sha=$(git -C "$repo" rev-parse HEAD 2>/dev/null || printf 'UNBORN')
current_hash=$(worktree_fingerprint "$repo")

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

executor=$(tmux show-options -v -t "$session" @real_test_executor 2>/dev/null || true)
[[ "$executor" == "pi" ]] || fail "tmux session is not marked as a Pi real test: $session"
recorded_repo=$(tmux show-options -v -t "$session" @real_test_repo 2>/dev/null || true)
recorded_hash=$(tmux show-options -v -t "$session" @real_test_worktree_hash 2>/dev/null || true)
pi_session_id=$(tmux show-options -v -t "$session" @real_test_pi_session_id 2>/dev/null || true)
recorded_model=$(tmux show-options -v -t "$session" @real_test_model 2>/dev/null || true)
recorded_thinking=$(tmux show-options -v -t "$session" @real_test_thinking 2>/dev/null || true)
turn_cursor=$(tmux show-options -v -t "$session" @real_test_turn_cursor 2>/dev/null || printf '0')
[[ "$turn_cursor" =~ ^[0-9]+$ ]] || turn_cursor=0
[[ "$recorded_repo" == "$repo" ]] || fail "tmux repository metadata does not match: $recorded_repo"
[[ -n "$pi_session_id" ]] || fail "tmux session lacks the Pi session ID"

integrity="UNCHANGED"
if [[ -z "$recorded_hash" || "$recorded_hash" != "$current_hash" ]]; then
  integrity="WARNING: WORKTREE CHANGED SINCE LAUNCH"
fi

session_root=${PI_CODING_AGENT_SESSION_DIR:-$HOME/.pi/agent/sessions}
session_file=
if [[ -d "$session_root" ]]; then
  while IFS= read -r candidate; do
    [[ -z "$session_file" ]] || fail "multiple Pi session files found for ID $pi_session_id"
    session_file=$candidate
  done < <(find "$session_root" -type f -name "*${pi_session_id}*.jsonl" -print 2>/dev/null)
fi

printf 'Repository: %s\n' "$repo"
printf 'Branch: %s\n' "$branch"
printf 'HEAD: %s\n' "$head_sha"
printf 'Tmux session: %s\n' "$session"
printf 'Pi session ID: %s\n' "$pi_session_id"
printf 'Model: %s (%s)\n' "${recorded_model:-unknown}" "${recorded_thinking:-unknown}"
printf 'Worktree integrity: %s\n' "$integrity"
printf 'Pane: %s (tmux command: %s, process: %s)\n' "$pane" "$pane_command" "$pane_process"
printf '%s\n' '--- Persisted Pi final response ---'
if [[ -n "$session_file" ]]; then
  printf 'Session file: %s\n' "$session_file"
  tail -n +"$((turn_cursor + 1))" "$session_file" | jq -rs '
    [ .[] | select(.type == "message" and (.message | type == "object")) ] as $msgs |
    ($msgs | last) as $last_msg |
    ([ $msgs[] | select(.message.role == "assistant") ] | last) as $last_assistant |
    if ($msgs | length) == 0 or $last_assistant == null then
      {turnStatus: "running", status: "no_assistant_response"}
    elif ($last_msg.message.role == "assistant")
      and (($last_msg.message.stopReason // "") != "")
      and (($last_msg.message.stopReason // "") != "toolUse") then
      ([ $last_assistant.message.content[]? | select(.type == "text") | .text ] | join("\n")) as $text |
      (
        (($last_assistant.message.stopReason // "") == "error")
        or (($last_assistant.message.stopReason // "") == "aborted")
        or (($text | gsub("^[[:space:]]+|[[:space:]]+$"; "")) == "")
      ) as $failed |
      {
        turnStatus: (if $failed then "failed" else "completed" end),
        provider: $last_assistant.message.provider,
        model: $last_assistant.message.model,
        stopReason: $last_assistant.message.stopReason,
        text: $text
      }
      + (if $failed or (($last_assistant.message.errorMessage // "") != "") then {errorMessage: ($last_assistant.message.errorMessage // null)} else {} end)
    else
      {
        turnStatus: "running",
        lastMessageRole: ($last_msg.message.role // "unknown"),
        lastAssistantStopReason: ($last_assistant.message.stopReason // null)
      }
    end
  '
else
  printf 'No persisted session file found yet under %s\n' "$session_root"
fi
printf '%s\n' '--- Recent Pi transcript ---'
tmux capture-pane -p -t "$pane" -S "-$lines"
printf '%s\n' '--- Manual check required: confirm final verdict and an idle editor ---'
