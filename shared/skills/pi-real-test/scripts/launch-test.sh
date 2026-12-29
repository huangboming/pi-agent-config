#!/usr/bin/env bash
set -euo pipefail

readonly PREFERRED_MODEL="local-vllm/deepseek-v4.1-flash"
readonly FALLBACK_MODEL="openai-codex/gpt-6.3-astra"
readonly DEFAULT_LOCAL_THINKING="high"
readonly DEFAULT_THINKING="medium"
readonly DEFAULT_PROBE_TIMEOUT="2"
readonly READY_ATTEMPTS=100
readonly READY_INTERVAL=0.1

usage() {
  cat <<'EOF'
Usage:
  launch-test.sh --repo PATH --session NAME [--model MODEL] [--fallback MODEL] [--thinking LEVEL] [--probe-timeout SECONDS]

Reads the test brief from standard input and starts an interactive Pi real-test
session in a detached tmux session with only read and bash tools. Dirty
worktrees, staged changes, and detached HEAD are permitted.

By default, prefers local-vllm/deepseek-v4.1-flash after a quick /models health
probe and falls back to openai-codex/gpt-6.3-astra when unavailable. Passing
--model explicitly uses that model directly unless --fallback is also provided.
EOF
}

fail() {
  printf 'launch-test: %s\n' "$*" >&2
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
model=
model_specified=false
fallback=
fallback_specified=false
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

for command_name in git tmux pi uuidgen ps awk shasum jq python3; do
  command -v "$command_name" >/dev/null 2>&1 || fail "required command not found: $command_name"
done

[[ -d "$repo" ]] || fail "repository path does not exist: $repo"
repo=$(git -C "$repo" rev-parse --show-toplevel 2>/dev/null) || fail "not a Git repository: $repo"
repo=$(cd "$repo" && pwd -P)
branch=$(git -C "$repo" symbolic-ref --quiet --short HEAD 2>/dev/null || printf 'DETACHED')
head_sha=$(git -C "$repo" rev-parse HEAD 2>/dev/null || printf 'UNBORN')
worktree_hash=$(worktree_fingerprint "$repo")

if tmux has-session -t "=$session" 2>/dev/null; then
  fail "tmux session already exists: $session"
fi

[[ ! -t 0 ]] || fail "read the test brief from standard input"
prompt=$(cat)
[[ "$prompt" =~ [^[:space:]] ]] || fail "test brief is empty"

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
skill_dir=$(cd -- "$script_dir/.." && pwd -P)
shared_dir=$(cd -- "$skill_dir/../.." && pwd -P)
tester_prompt="$skill_dir/references/real-tester.md"
[[ -r "$tester_prompt" ]] || fail "tester prompt is unreadable: $tester_prompt"

fallback_from=
fallback_reason=
if [[ "$model_specified" != true || "$fallback_specified" == true ]]; then
  probe_script="$shared_dir/scripts/local_model.py"
  [[ -r "$probe_script" ]] || fail "local model probe helper is unreadable: $probe_script"
  preferred_model=$PREFERRED_MODEL
  if [[ "$model_specified" == true ]]; then
    preferred_model=$model
  fi
  resolved_fallback=$FALLBACK_MODEL
  if [[ "$fallback_specified" == true ]]; then
    resolved_fallback=$fallback
  fi
  resolve_json=$(python3 "$probe_script" resolve \
    --preferred "$preferred_model" \
    --fallback "$resolved_fallback" \
    --timeout "$probe_timeout" \
    --json) || fail "failed to resolve model for $preferred_model"
  model=$(printf '%s\n' "$resolve_json" | jq -r '.selected // empty')
  [[ -n "$model" ]] || fail "model resolution returned empty selection"
  if [[ "$(printf '%s\n' "$resolve_json" | jq -r '.fallback_used')" == "true" ]]; then
    fallback_from=$preferred_model
    fallback_reason=$(printf '%s\n' "$resolve_json" | jq -r '.reason // "unavailable"')
  fi
fi

if [[ "$thinking_specified" != true ]]; then
  if [[ "$model" == "$PREFERRED_MODEL" ]]; then
    thinking=$DEFAULT_LOCAL_THINKING
  else
    thinking=$DEFAULT_THINKING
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
  --append-system-prompt "$tester_prompt"
  --
  "$prompt"
)

runner=$(mktemp "${TMPDIR:-/tmp}/pi-real-test.XXXXXX")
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
tmux new-session -d -s "$session" -c "$repo" "$runner_command"
cleanup_runner=false

ready=false
pane_command=
pane_process=
for ((attempt = 0; attempt < READY_ATTEMPTS; attempt++)); do
  if ! tmux has-session -t "=$session" 2>/dev/null; then
    fail "Pi exited before the interactive test session became ready"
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

tmux set-option -t "$session" @real_test_executor pi
tmux set-option -t "$session" @real_test_repo "$repo"
tmux set-option -t "$session" @real_test_head "$head_sha"
tmux set-option -t "$session" @real_test_worktree_hash "$worktree_hash"
tmux set-option -t "$session" @real_test_pi_session_id "$pi_session_id"
tmux set-option -t "$session" @real_test_model "$model"
tmux set-option -t "$session" @real_test_thinking "$thinking"
if [[ -n "$fallback_reason" ]]; then
  tmux set-option -t "$session" @real_test_fallback_from "$fallback_from"
  tmux set-option -t "$session" @real_test_fallback_reason "$fallback_reason"
fi
tmux set-option -t "$session" @real_test_turn_cursor 0
tmux set-option -t "$session" @real_test_turn_started_at "$(date +%s)"

printf 'Started Pi real test in tmux session %q.\n' "$session"
printf 'Repository: %s\n' "$repo"
printf 'Branch: %s\n' "$branch"
printf 'HEAD: %s\n' "$head_sha"
printf 'Pi session ID: %s\n' "$pi_session_id"
if [[ -n "$fallback_reason" ]]; then
  printf 'Model fallback: %s unavailable (%s) -> using %s\n' "$fallback_from" "$fallback_reason" "$model"
fi
printf 'Model: %s (%s)\n' "$model" "$thinking"
printf 'Attach: tmux attach-session -t %q\n' "$session"
if [[ -n "${TMUX:-}" ]]; then
  printf 'Switch (inside tmux): tmux switch-client -t %q\n' "$session"
fi
