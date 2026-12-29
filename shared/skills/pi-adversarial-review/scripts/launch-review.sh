#!/usr/bin/env bash
set -euo pipefail

readonly DEFAULT_MODEL="openai-codex/gpt-6.3-astra"
readonly DEFAULT_THINKING="medium"
readonly READY_ATTEMPTS=100
readonly READY_INTERVAL=0.1

usage() {
  cat <<'EOF'
Usage:
  launch-review.sh --repo PATH --session NAME [--model MODEL] [--thinking LEVEL]

Reads the review brief from standard input and starts an interactive, read-only
Pi adversarial reviewer in a detached tmux session. Dirty worktrees, staged
changes, and detached HEAD are permitted.
EOF
}

fail() {
  printf 'launch-review: %s\n' "$*" >&2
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
model=$DEFAULT_MODEL
thinking=$DEFAULT_THINKING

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
      shift 2
      ;;
    --thinking)
      [[ $# -ge 2 ]] || fail "--thinking requires a level"
      thinking=$2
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
[[ "$model" =~ ^[^[:space:]]+$ ]] || fail "--model must be non-empty without whitespace"
[[ "$thinking" =~ ^[A-Za-z0-9_-]+$ ]] || fail "--thinking must match [A-Za-z0-9_-]+"

for command_name in git tmux pi uuidgen ps awk shasum; do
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

[[ ! -t 0 ]] || fail "read the review brief from standard input"
prompt=$(cat)
[[ "$prompt" =~ [^[:space:]] ]] || fail "review brief is empty"

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
skill_dir=$(cd -- "$script_dir/.." && pwd -P)
reviewer_prompt="$skill_dir/references/adversarial-reviewer.md"
[[ -r "$reviewer_prompt" ]] || fail "reviewer prompt is unreadable: $reviewer_prompt"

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
  --append-system-prompt "$reviewer_prompt"
  --
  "$prompt"
)

runner=$(mktemp "${TMPDIR:-/tmp}/pi-adversarial-review.XXXXXX")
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
    fail "Pi exited before the interactive review session became ready"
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

tmux set-option -t "$session" @review_executor pi
tmux set-option -t "$session" @review_repo "$repo"
tmux set-option -t "$session" @review_head "$head_sha"
tmux set-option -t "$session" @review_worktree_hash "$worktree_hash"
tmux set-option -t "$session" @review_pi_session_id "$pi_session_id"
tmux set-option -t "$session" @review_model "$model"
tmux set-option -t "$session" @review_thinking "$thinking"
tmux set-option -t "$session" @review_turn_cursor 0
tmux set-option -t "$session" @review_turn_started_at "$(date +%s)"

printf 'Started Pi adversarial review in tmux session %q.\n' "$session"
printf 'Repository: %s\n' "$repo"
printf 'Branch: %s\n' "$branch"
printf 'HEAD: %s\n' "$head_sha"
printf 'Pi session ID: %s\n' "$pi_session_id"
printf 'Model: %s (%s)\n' "$model" "$thinking"
printf 'Attach: tmux attach-session -t %q\n' "$session"
if [[ -n "${TMUX:-}" ]]; then
  printf 'Switch (inside tmux): tmux switch-client -t %q\n' "$session"
fi
