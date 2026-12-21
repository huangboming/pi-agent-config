#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage:
  wait-review.sh --repo PATH --session NAME [--timeout SECONDS] [--interval SECONDS] [--lines COUNT]

Blocks locally until the Pi adversarial review turn completes or --timeout
(default: 240s) elapses, without LLM polling turns. Exits 0 with
"Wait status: completed" (including worktree integrity, persisted final
response, and pane tail) as soon as Pi becomes idle, or "Wait status: running"
with a compact progress heartbeat when --timeout elapses so the caller can
refresh prompt cache warmth and continue waiting. Exits non-zero if Pi exits.
EOF
}

fail() {
  printf 'wait-review: %s\n' "$*" >&2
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

file_mtime() {
  local target=$1 mtime
  mtime=$(stat -f %m "$target" 2>/dev/null || true)
  if [[ "$mtime" =~ ^[0-9]+$ ]]; then
    printf '%s\n' "$mtime"
    return 0
  fi
  mtime=$(stat -c %Y "$target" 2>/dev/null || true)
  if [[ "$mtime" =~ ^[0-9]+$ ]]; then
    printf '%s\n' "$mtime"
    return 0
  fi
  return 1
}

find_session_file() {
  local target_id=$1
  local root=${PI_CODING_AGENT_SESSION_DIR:-$HOME/.pi/agent/sessions}
  local found='' candidate
  if [[ -d "$root" ]]; then
    while IFS= read -r candidate; do
      [[ -z "$found" ]] || fail "multiple Pi session files found for ID $target_id"
      found=$candidate
    done < <(find "$root" -type f -name "*${target_id}*.jsonl" -print 2>/dev/null)
  fi
  printf '%s' "$found"
}

analyze_turn_slice() {
  local file=$1 cursor=$2
  tail -n +"$((cursor + 1))" "$file" 2>/dev/null | jq -rcs '
    def last_tool_name($msgs):
      ([ $msgs[]
         | if .message.role == "toolResult" then
             (.message.toolName // .message.name // empty)
           elif .message.role == "assistant" then
             (.message.content[]? | select(.type == "toolCall" or .type == "tool_use") | (.name // empty))
           else empty end
       ] | last) // "";

    def assistant_text($m):
      ([ $m.message.content[]? | select(.type == "text") | .text ] | join("\n"));

    def is_failed_stop($m):
      (($m.message.stopReason // "") == "error")
      or (($m.message.stopReason // "") == "aborted")
      or ((assistant_text($m) | gsub("^[[:space:]]+|[[:space:]]+$"; "")) == "");

    . as $entries
    | [ $entries[] | select(.type == "message" and (.message | type == "object")) ] as $msgs
    | ($msgs | last) as $last_msg
    | (
        ($msgs | length) > 0
        and ($last_msg.message.role == "assistant")
        and (($last_msg.message.stopReason // "") != "")
        and (($last_msg.message.stopReason // "") != "toolUse")
      ) as $settled
    | {
        settled: $settled,
        failed: ($settled and is_failed_stop($last_msg)),
        completed: ($settled and (is_failed_stop($last_msg) | not)),
        new_entries: ($entries | length),
        assistant_count: ([ $msgs[] | select(.message.role == "assistant") ] | length),
        tool_result_count: ([ $msgs[] | select(.message.role == "toolResult") ] | length),
        last_role: ($last_msg.message.role // (($entries | last | .type) // "none")),
        last_stop_reason: ($last_msg.message.stopReason // ""),
        last_tool: last_tool_name($msgs)
      }
  ' 2>/dev/null || true
}

repo=
session=
timeout=240
interval=2
lines=20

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
    --timeout)
      [[ $# -ge 2 ]] || fail "--timeout requires seconds"
      timeout=$2
      shift 2
      ;;
    --interval)
      [[ $# -ge 2 ]] || fail "--interval requires seconds"
      interval=$2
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
[[ "$timeout" =~ ^[1-9][0-9]{0,3}$ ]] || fail "--timeout must be an integer from 1 to 3600"
(( timeout <= 3600 )) || fail "--timeout must be an integer from 1 to 3600"
[[ "$interval" =~ ^([0-9]+(\.[0-9]+)?|\.[0-9]+)$ ]] || fail "--interval must be a number from 0.05 to 60"
awk -v iv="$interval" 'BEGIN { exit !(iv >= 0.05 && iv <= 60) }' || fail "--interval must be a number from 0.05 to 60"
[[ "$lines" =~ ^[1-9][0-9]{0,3}$ ]] || fail "--lines must be an integer from 1 to 9999"

for command_name in git tmux jq ps awk shasum stat tail wc; do
  command -v "$command_name" >/dev/null 2>&1 || fail "required command not found: $command_name"
done

[[ -d "$repo" ]] || fail "repository path does not exist: $repo"
repo=$(git -C "$repo" rev-parse --show-toplevel 2>/dev/null) || fail "not a Git repository: $repo"
repo=$(cd "$repo" && pwd -P)

pane=
pane_dead=
pane_command=
pane_pid=
pane_process=
check_live_pane() {
  if ! tmux has-session -t "=$session" 2>/dev/null; then
    fail "tmux session exited while waiting: $session"
  fi
  local count
  count=$(tmux list-panes -t "=$session" -F '#{pane_id}' | wc -l | tr -d '[:space:]')
  [[ "$count" == "1" ]] || fail "tmux session must contain exactly one pane: $session"
  pane=$(tmux list-panes -t "=$session" -F '#{pane_id}')
  pane_dead=$(tmux display-message -p -t "$pane" '#{pane_dead}')
  if [[ "$pane_dead" != "0" ]]; then
    tmux capture-pane -p -t "$pane" -S "-$lines" >&2 || true
    fail "tmux pane is not live: $session"
  fi
  pane_command=$(tmux display-message -p -t "$pane" '#{pane_current_command}')
  pane_pid=$(tmux display-message -p -t "$pane" '#{pane_pid}')
  pane_process=$(ps -p "$pane_pid" -o comm= 2>/dev/null | awk '{$1=$1; print}')
  if [[ "$pane_process" != "pi" ]]; then
    tmux capture-pane -p -t "$pane" -S "-$lines" >&2 || true
    fail "tmux pane is not running Pi: $session (tmux command: ${pane_command:-unknown}, process: ${pane_process:-unknown})"
  fi
}

check_live_pane

executor=$(tmux show-options -v -t "$session" @review_executor 2>/dev/null || true)
[[ "$executor" == "pi" ]] || fail "tmux session is not marked as a Pi adversarial review: $session"
recorded_repo=$(tmux show-options -v -t "$session" @review_repo 2>/dev/null || true)
recorded_hash=$(tmux show-options -v -t "$session" @review_worktree_hash 2>/dev/null || true)
pi_session_id=$(tmux show-options -v -t "$session" @review_pi_session_id 2>/dev/null || true)
recorded_model=$(tmux show-options -v -t "$session" @review_model 2>/dev/null || true)
recorded_thinking=$(tmux show-options -v -t "$session" @review_thinking 2>/dev/null || true)
[[ "$recorded_repo" == "$repo" ]] || fail "tmux repository metadata does not match: $recorded_repo"
[[ -n "$pi_session_id" ]] || fail "tmux session lacks the Pi session ID"

pane_fingerprint() {
  tmux capture-pane -p -t "$pane" 2>/dev/null | shasum -a 256 | awk '{print $1}'
}

confirm_sleep=$(awk -v iv="$interval" 'BEGIN { printf "%s", (iv < 0.3 ? iv : 0.3) }')
wait_started_epoch=$(date +%s)
start_sec=$SECONDS
start_pane_hash=$(pane_fingerprint)
initial_session_file=$(find_session_file "$pi_session_id")
start_line_count=0
if [[ -n "$initial_session_file" && -f "$initial_session_file" ]]; then
  start_line_count=$(wc -l < "$initial_session_file" | tr -d '[:space:]')
fi
session_file=
state_json=

while true; do
  check_live_pane

  turn_cursor=$(tmux show-options -v -t "$session" @review_turn_cursor 2>/dev/null || printf '0')
  [[ "$turn_cursor" =~ ^[0-9]+$ ]] || turn_cursor=0
  turn_started_at=$(tmux show-options -v -t "$session" @review_turn_started_at 2>/dev/null || printf '')
  [[ "$turn_started_at" =~ ^[0-9]+$ ]] || turn_started_at=$wait_started_epoch

  session_file=$(find_session_file "$pi_session_id")
  state_json=
  if [[ -n "$session_file" && -f "$session_file" ]]; then
    line_count=$(wc -l < "$session_file" | tr -d '[:space:]')
    state_json=$(analyze_turn_slice "$session_file" "$turn_cursor")
    if [[ "$state_json" == *'"settled":true'* ]]; then
      sleep "$confirm_sleep"
      check_live_pane
      turn_cursor_confirm=$(tmux show-options -v -t "$session" @review_turn_cursor 2>/dev/null || printf '0')
      [[ "$turn_cursor_confirm" =~ ^[0-9]+$ ]] || turn_cursor_confirm=0
      line_count_confirm=$(wc -l < "$session_file" | tr -d '[:space:]')
      state_json_confirm=$(analyze_turn_slice "$session_file" "$turn_cursor_confirm")
      if [[ "$turn_cursor_confirm" == "$turn_cursor" && "$line_count_confirm" == "$line_count" && "$state_json_confirm" == *'"settled":true'* ]]; then
        wait_status="completed"
        exit_code=0
        if [[ "$state_json_confirm" == *'"failed":true'* ]]; then
          wait_status="failed"
          exit_code=1
        fi
        branch=$(git -C "$repo" symbolic-ref --quiet --short HEAD 2>/dev/null || printf 'DETACHED')
        head_sha=$(git -C "$repo" rev-parse HEAD 2>/dev/null || printf 'UNBORN')
        current_hash=$(worktree_fingerprint "$repo")
        integrity="UNCHANGED"
        if [[ -z "$recorded_hash" || "$recorded_hash" != "$current_hash" ]]; then
          integrity="WARNING: WORKTREE CHANGED SINCE LAUNCH"
        fi
        now_epoch=$(date +%s)
        elapsed=$(( now_epoch - turn_started_at ))
        (( elapsed < 0 )) && elapsed=0
        printf 'Wait status: %s\n' "$wait_status"
        if [[ "$wait_status" == "failed" ]]; then
          printf 'Next action: Inspect errorMessage and pane tail below, close via finish-review.sh, and report fail-closed (do not silently substitute an unapproved model).\n'
        fi
        printf 'Elapsed: %ss\n' "$elapsed"
        printf 'Repository: %s\n' "$repo"
        printf 'Branch: %s\n' "$branch"
        printf 'HEAD: %s\n' "$head_sha"
        printf 'Tmux session: %s\n' "$session"
        printf 'Pi session ID: %s\n' "$pi_session_id"
        printf 'Model: %s (%s)\n' "${recorded_model:-unknown}" "${recorded_thinking:-unknown}"
        printf 'Worktree integrity: %s\n' "$integrity"
        printf 'Pane: %s (tmux command: %s, process: %s)\n' "$pane" "$pane_command" "$pane_process"
        printf '%s\n' '--- Persisted Pi final response ---'
        printf 'Session file: %s\n' "$session_file"
        tail -n +"$((turn_cursor + 1))" "$session_file" | jq -rs --arg status "$wait_status" '
          [ .[] | select(.type == "message" and (.message | type == "object")) ] | last |
          {
            turnStatus: $status,
            provider: .message.provider,
            model: .message.model,
            stopReason: .message.stopReason,
            text: ([ .message.content[]? | select(.type == "text") | .text ] | join("\n"))
          }
          + (if $status == "failed" or ((.message.errorMessage // "") != "") then {errorMessage: (.message.errorMessage // null)} else {} end)
        '
        printf '%s\n' '--- Recent Pi transcript (tail) ---'
        tmux capture-pane -p -t "$pane" -S "-$lines"
        exit "$exit_code"
      fi
    fi
  fi

  if (( SECONDS - start_sec >= timeout )); then
    now_epoch=$(date +%s)
    elapsed=$(( now_epoch - turn_started_at ))
    (( elapsed < 0 )) && elapsed=0
    end_pane_hash=$(pane_fingerprint)
    pane_state="unchanged"
    if [[ "$end_pane_hash" != "$start_pane_hash" ]]; then
      pane_state="active"
    fi
    end_line_count=0
    if [[ -n "$session_file" && -f "$session_file" ]]; then
      end_line_count=$(wc -l < "$session_file" | tr -d '[:space:]')
    fi
    stall_warning=
    if [[ -z "$session_file" || ! -f "$session_file" ]]; then
      progress_line="session file not created yet (pane: $pane_state)"
      if [[ "$pane_state" == "unchanged" ]]; then
        stall_warning="Warning: neither session file nor tmux pane changed during this ${timeout}s window; run inspect-review.sh to check whether Pi is stalled."
      fi
    else
      mtime=$(file_mtime "$session_file" || printf '%s' "$now_epoch")
      idle_age=$(( now_epoch - mtime ))
      (( idle_age < 0 )) && idle_age=0
      if [[ -n "$state_json" ]]; then
        progress_line=$(printf '%s' "$state_json" | jq -r --argjson idle "$idle_age" --arg pane "$pane_state" '
          "\(.new_entries) new entries (\(.assistant_count) assistant, \(.tool_result_count) toolResult; last: \(.last_role)"
          + (if .last_stop_reason != "" then "/\(.last_stop_reason)" else "" end)
          + (if .last_tool != "" then ", tool: \(.last_tool)" else "" end)
          + ", jsonl updated \($idle)s ago, pane: \($pane))"
        ')
      else
        progress_line="session file updating (jsonl updated ${idle_age}s ago, pane: $pane_state)"
      fi
      if (( end_line_count <= start_line_count )) && [[ "$pane_state" == "unchanged" ]]; then
        stall_warning="Warning: neither session file nor tmux pane changed during this ${timeout}s window; run inspect-review.sh to check whether Pi is stalled."
      fi
    fi

    printf 'Wait status: running\n'
    printf 'Tmux session: %s\n' "$session"
    printf 'Pi session ID: %s\n' "$pi_session_id"
    printf 'Elapsed: %ss (window: %ss)\n' "$elapsed" "$timeout"
    printf 'Progress: %s\n' "$progress_line"
    if [[ -n "$stall_warning" ]]; then
      printf '%s\n' "$stall_warning"
      printf 'Next action: Run inspect-review.sh now and abort or retry instead of waiting another window.\n'
    elif (( elapsed >= 960 )); then
      printf 'Next action: Elapsed >= 16m (4 windows); run inspect-review.sh or consult the user before waiting further.\n'
    else
      printf 'Next action: Re-run wait-review.sh (do not schedule timers, run sleep, or poll tmux).\n'
    fi
    exit 0
  fi

  sleep "$interval"
done
