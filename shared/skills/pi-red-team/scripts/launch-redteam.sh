#!/usr/bin/env bash
set -euo pipefail

readonly PREFERRED_MODEL="local-vllm/deepseek-v4.1-flash"
readonly DEFAULT_LOCAL_THINKING="high"
readonly DEFAULT_THINKING="medium"
readonly DEFAULT_PROBE_TIMEOUT="2"
readonly READY_ATTEMPTS=100
readonly READY_INTERVAL=0.1

usage() {
  cat <<'EOF'
Usage:
  launch-redteam.sh --repo PATH --session NAME [--model MODEL] [--fallback MODEL] [--probe] [--thinking LEVEL] [--probe-timeout SECONDS]

Reads the red-team attack brief from standard input and starts an isolated Pi
red-team session in a detached tmux session with only read and bash tools.
Supports both a single Git repository (including linked worktrees) and a
multi-repo parent workspace containing child Git repositories.

Exit codes:
  0: Session launched cleanly.
  1: Invalid arguments, missing prerequisites, or startup failure.
  2: Local model unavailable (fail-closed; no automatic cloud fallback).

By default, probes local-vllm/deepseek-v4.1-flash and exits 2 when offline so
sensitive targets and PoCs never spill to cloud APIs silently. Pass --model (or
--fallback) explicitly only when non-local execution is authorized.
EOF
}

fail() {
  printf 'launch-redteam: %s\n' "$*" >&2
  exit 1
}

fail_unavailable() {
  printf 'launch-redteam: %s\n' "$*" >&2
  exit 2
}

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=./lib-redteam.sh
source "$script_dir/lib-redteam.sh"

repo=
session=
model=
model_specified=false
fallback=
fallback_specified=false
force_probe=false
thinking=
thinking_specified=false
probe_timeout=$DEFAULT_PROBE_TIMEOUT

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
    --model)
      [[ $# -ge 2 ]] || fail "--model requires a provider/model identifier"
      model=$2
      model_specified=true
      shift 2
      ;;
    --fallback)
      [[ $# -ge 2 ]] || fail "--fallback requires a provider/model identifier"
      fallback=$2
      fallback_specified=true
      shift 2
      ;;
    --probe)
      force_probe=true
      shift
      ;;
    --thinking)
      [[ $# -ge 2 ]] || fail "--thinking requires a level"
      thinking=$2
      thinking_specified=true
      shift 2
      ;;
    --probe-timeout)
      [[ $# -ge 2 ]] || fail "--probe-timeout requires seconds"
      probe_timeout=$2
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
if [[ "$model_specified" == true ]]; then
  [[ "$model" =~ ^[^[:space:]]+$ ]] || fail "--model must be non-empty without whitespace"
fi
if [[ "$fallback_specified" == true ]]; then
  [[ "$fallback" =~ ^[^[:space:]]+$ ]] || fail "--fallback must be non-empty without whitespace"
fi
if [[ "$thinking_specified" == true ]]; then
  [[ "$thinking" =~ ^[A-Za-z0-9_-]+$ ]] || fail "--thinking must match [A-Za-z0-9_-]+"
fi
[[ "$probe_timeout" =~ ^([0-9]+(\.[0-9]+)?|\.[0-9]+)$ ]] || fail "--probe-timeout must be a number between 0 and 30"
awk -v t="$probe_timeout" 'BEGIN { exit !(t > 0 && t <= 30) }' || fail "--probe-timeout must be a number between 0 and 30"

for command_name in git tmux pi uuidgen ps awk shasum jq python3 find; do
  command -v "$command_name" >/dev/null 2>&1 || fail "required command not found: $command_name"
done

resolve_target_root "$repo"
worktree_hash=$(compute_target_fingerprint)
discover_threat_models

if tmux has-session -t "=$session" 2>/dev/null; then
  fail "tmux session already exists: $session"
fi

[[ ! -t 0 ]] || fail "read the red-team brief from standard input"
prompt=$(cat)
[[ "$prompt" =~ [^[:space:]] ]] || fail "red-team brief is empty"

skill_dir=$(cd -- "$script_dir/.." && pwd -P)
shared_dir=$(cd -- "$skill_dir/../.." && pwd -P)
redteamer_prompt="$skill_dir/references/red-teamer.md"
[[ -r "$redteamer_prompt" ]] || fail "red-teamer prompt is unreadable: $redteamer_prompt"

fallback_from=
fallback_reason=
if [[ "$model_specified" != true || "$fallback_specified" == true || "$force_probe" == true ]]; then
  probe_script="$shared_dir/scripts/local_model.py"
  [[ -r "$probe_script" ]] || fail "local model probe helper is unreadable: $probe_script"
  preferred_model=$PREFERRED_MODEL
  if [[ "$model_specified" == true ]]; then
    preferred_model=$model
  fi

  resolve_cmd=(
    python3 "$probe_script" resolve
    --preferred "$preferred_model"
    --timeout "$probe_timeout"
    --json
  )
  if [[ "$fallback_specified" == true ]]; then
    resolve_cmd+=(--fallback "$fallback")
  fi

  set +e
  resolve_json=$("${resolve_cmd[@]}")
  resolve_rc=$?
  set -e

  if [[ -z "$resolve_json" ]]; then
    fail "failed to probe model $preferred_model"
  fi

  selected_model=$(printf '%s\n' "$resolve_json" | jq -r '.selected // empty' 2>/dev/null || true)
  probe_reason=$(printf '%s\n' "$resolve_json" | jq -r '.reason // "unavailable"' 2>/dev/null || printf 'unavailable')

  if [[ -z "$selected_model" || "$resolve_rc" -ne 0 ]]; then
    fail_unavailable "local model $preferred_model unavailable ($probe_reason); fail-closed (no automatic cloud fallback). Switch to white-box + deterministic mode, or pass --model/--fallback explicitly if non-local execution is authorized."
  fi

  model=$selected_model
  if [[ "$(printf '%s\n' "$resolve_json" | jq -r '.fallback_used')" == "true" ]]; then
    fallback_from=$preferred_model
    fallback_reason=$probe_reason
  fi
fi

if [[ "$thinking_specified" != true ]]; then
  if [[ "$model" == "$PREFERRED_MODEL" ]]; then
    thinking=$DEFAULT_LOCAL_THINKING
  else
    thinking=$DEFAULT_THINKING
  fi
fi

effective_prompt=$prompt
threat_model_summary="none"
if (( ${#THREAT_MODELS[@]} > 0 )); then
  threat_model_summary=$(printf '%s, ' "${THREAT_MODELS[@]}")
  threat_model_summary=${threat_model_summary%, }
  missing_pointers=()
  for tm_path in "${THREAT_MODELS[@]}"; do
    if [[ "$prompt" != *"$tm_path"* ]]; then
      missing_pointers+=("$tm_path")
    fi
  done
  if (( ${#missing_pointers[@]} > 0 )); then
    pointer_block="Detected threat model file(s) (read first before probing):"
    for tm_path in "${missing_pointers[@]}"; do
      pointer_block+=$'\n'"- $tm_path"
    done
    effective_prompt="${effective_prompt}"$'\n\n'"${pointer_block}"
  fi
fi

pi_session_id=$(uuidgen | tr '[:upper:]' '[:lower:]')
pi_bin=$(command -v pi)
pi_args=(
  "$pi_bin"
  --model "$model"
  --thinking "$thinking"
  --session-id "$pi_session_id"
  --name "$session"
  --no-extensions
  -e builtin:codemode
  --no-mcp
  --no-skills
  --no-prompt-templates
  --no-approve
  --tools "read,bash,codemode"
  --append-system-prompt "$redteamer_prompt"
  --
  "$effective_prompt"
)

runner=$(mktemp "${TMPDIR:-/tmp}/pi-red-team.XXXXXX")
cleanup_runner=true
cleanup() {
  if [[ "$cleanup_runner" == true ]]; then
    rm -f -- "$runner"
  fi
}
trap cleanup EXIT

{
  printf '#!/usr/bin/env bash\n'
  printf 'set -euo pipefail\n'
  printf 'rm -f -- %q\n' "$runner"
  printf 'exec'
  printf ' %q' "${pi_args[@]}"
  printf '\n'
} >"$runner"
chmod 700 "$runner"

printf -v runner_command 'exec %q' "$runner"
tmux new-session -d -s "$session" -c "$TARGET_ROOT" "$runner_command"
cleanup_runner=false

ready=false
pane_command=
pane_process=
for ((attempt = 0; attempt < READY_ATTEMPTS; attempt++)); do
  if ! tmux has-session -t "=$session" 2>/dev/null; then
    fail "Pi exited before the interactive red-team session became ready"
  fi
  pane_count=$(tmux list-panes -t "=$session" -F '#{pane_id}' | wc -l | tr -d '[:space:]')
  if [[ "$pane_count" == "1" ]]; then
    pane=$(tmux list-panes -t "=$session" -F '#{pane_id}')
    pane_command=$(tmux display-message -p -t "$pane" '#{pane_current_command}')
    pane_pid=$(tmux display-message -p -t "$pane" '#{pane_pid}')
    pane_process=$(ps -p "$pane_pid" -o comm= 2>/dev/null | awk '{$1=$1; print}')
    if [[ "$pane_process" == "pi" ]]; then
      ready=true
      break
    fi
  fi
  sleep "$READY_INTERVAL"
done
if [[ "$ready" != true ]]; then
  tmux kill-session -t "=$session" 2>/dev/null || true
  fail "tmux session started but Pi did not become ready (tmux command: ${pane_command:-unknown}, process: ${pane_process:-unknown})"
fi

tmux set-option -t "$session" @red_team_executor pi
tmux set-option -t "$session" @red_team_repo "$TARGET_ROOT"
tmux set-option -t "$session" @red_team_mode "$TARGET_MODE"
tmux set-option -t "$session" @red_team_head "$TARGET_HEAD"
tmux set-option -t "$session" @red_team_worktree_hash "$worktree_hash"
tmux set-option -t "$session" @red_team_pi_session_id "$pi_session_id"
tmux set-option -t "$session" @red_team_model "$model"
tmux set-option -t "$session" @red_team_thinking "$thinking"
tmux set-option -t "$session" @red_team_threat_models "$threat_model_summary"
if [[ -n "$fallback_reason" ]]; then
  tmux set-option -t "$session" @red_team_fallback_from "$fallback_from"
  tmux set-option -t "$session" @red_team_fallback_reason "$fallback_reason"
fi
tmux set-option -t "$session" @red_team_turn_cursor 0
tmux set-option -t "$session" @red_team_turn_started_at "$(date +%s)"

printf 'Started Pi red-team session in tmux session %q.\n' "$session"
printf 'Target (%s): %s\n' "$TARGET_MODE" "$TARGET_ROOT"
printf 'Branch: %s\n' "$TARGET_BRANCH"
printf 'HEAD: %s\n' "$TARGET_HEAD"
printf 'Threat model: %s\n' "$threat_model_summary"
printf 'Pi session ID: %s\n' "$pi_session_id"
if [[ -n "$fallback_reason" ]]; then
  printf 'Model fallback: %s unavailable (%s) -> using %s\n' "$fallback_from" "$fallback_reason" "$model"
fi
printf 'Model: %s (%s)\n' "$model" "$thinking"
printf 'Attach: tmux attach-session -t %q\n' "$session"
if [[ -n "${TMUX:-}" ]]; then
  printf 'Switch (inside tmux): tmux switch-client -t %q\n' "$session"
fi
