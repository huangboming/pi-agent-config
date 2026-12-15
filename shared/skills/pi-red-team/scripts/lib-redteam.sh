#!/usr/bin/env bash
# Shared target resolution and tamper-evident fingerprinting for pi-red-team.
# Compatible with macOS Bash 3.2+ and BSD userland.

TARGET_MODE=
TARGET_ROOT=
TARGET_MAIN_ROOT=
TARGET_BRANCH=
TARGET_HEAD=
TARGET_REPOS=()

resolve_target_root() {
  local raw_path=$1
  [[ -d "$raw_path" ]] || fail "repository or workspace path does not exist: $raw_path"
  local abs_dir
  abs_dir=$(cd "$raw_path" && pwd -P)

  local top
  top=$(git -C "$abs_dir" rev-parse --show-toplevel 2>/dev/null || true)
  if [[ -n "$top" ]]; then
    TARGET_MODE="git"
    TARGET_ROOT=$(cd "$top" && pwd -P)
    TARGET_BRANCH=$(git -C "$TARGET_ROOT" symbolic-ref --quiet --short HEAD 2>/dev/null || printf 'DETACHED')
    TARGET_HEAD=$(git -C "$TARGET_ROOT" rev-parse HEAD 2>/dev/null || printf 'UNBORN')

    local common_dir
    common_dir=$(git -C "$TARGET_ROOT" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)
    if [[ -n "$common_dir" && -d "$common_dir" && "$(basename "$common_dir")" == ".git" ]]; then
      TARGET_MAIN_ROOT=$(cd "$common_dir/.." && pwd -P)
    else
      TARGET_MAIN_ROOT=$TARGET_ROOT
    fi
    TARGET_REPOS=("$TARGET_ROOT")
    return 0
  fi

  TARGET_REPOS=()
  local entry child_abs child_top already_added existing
  while IFS= read -r entry; do
    [[ -n "$entry" ]] || continue
    child_abs=$(cd "$entry" 2>/dev/null && pwd -P || true)
    [[ -n "$child_abs" ]] || continue
    child_top=$(git -C "$child_abs" rev-parse --show-toplevel 2>/dev/null || true)
    [[ -n "$child_top" ]] || continue
    child_top=$(cd "$child_top" 2>/dev/null && pwd -P || true)
    if [[ "$child_top" == "$child_abs" ]]; then
      already_added=false
      for existing in ${TARGET_REPOS[@]+"${TARGET_REPOS[@]}"}; do
        if [[ "$existing" == "$child_abs" ]]; then
          already_added=true
          break
        fi
      done
      if [[ "$already_added" == false ]]; then
        TARGET_REPOS+=("$child_abs")
      fi
    fi
  done < <(find "$abs_dir" -mindepth 1 -maxdepth 1 \( -type d -o -type l \) ! -name '.*' -print 2>/dev/null | LC_ALL=C sort)

  if (( ${#TARGET_REPOS[@]} == 0 )); then
    fail "not a Git repository or multi-repo workspace containing child Git repos: $raw_path"
  fi

  TARGET_MODE="workspace"
  TARGET_ROOT=$abs_dir
  TARGET_MAIN_ROOT=$abs_dir
  TARGET_BRANCH="WORKSPACE(${#TARGET_REPOS[@]}-repos)"
  TARGET_HEAD="MULTI"
}

_repo_fingerprint_stream() {
  local target_repo=$1
  git -C "$target_repo" rev-parse HEAD 2>/dev/null || printf 'UNBORN\n'
  printf '\0'
  git -C "$target_repo" status --porcelain=v1 --untracked-files=normal
  printf '\0'
  git -C "$target_repo" diff --no-ext-diff
  printf '\0'
  git -C "$target_repo" diff --cached --no-ext-diff
  printf '\0'
}

compute_target_fingerprint() {
  if [[ "$TARGET_MODE" == "git" ]]; then
    _repo_fingerprint_stream "$TARGET_ROOT" | shasum -a 256 | awk '{print $1}'
    return 0
  fi

  {
    printf 'WORKSPACE:%s\0' "$TARGET_ROOT"
    find "$TARGET_ROOT" -mindepth 1 -maxdepth 1 ! -name '.agents' ! -name '.DS_Store' -print 2>/dev/null | LC_ALL=C sort
    printf '\0'
    local child_repo
    for child_repo in ${TARGET_REPOS[@]+"${TARGET_REPOS[@]}"}; do
      printf 'REPO:%s\0' "$child_repo"
      _repo_fingerprint_stream "$child_repo"
    done
  } | shasum -a 256 | awk '{print $1}'
}

discover_threat_models() {
  THREAT_MODELS=()
  local candidate child_repo
  if [[ "$TARGET_MODE" == "git" ]]; then
    for candidate in \
      "$TARGET_MAIN_ROOT/.agents/security/threat-model.md" \
      "$TARGET_ROOT/.agents/security/threat-model.md"; do
      if [[ -f "$candidate" && -r "$candidate" ]]; then
        THREAT_MODELS+=("$candidate")
        break
      fi
    done
    return 0
  fi

  candidate="$TARGET_MAIN_ROOT/.agents/security/threat-model.md"
  if [[ -f "$candidate" && -r "$candidate" ]]; then
    THREAT_MODELS+=("$candidate")
  fi
  for child_repo in ${TARGET_REPOS[@]+"${TARGET_REPOS[@]}"}; do
    candidate="$child_repo/.agents/security/threat-model.md"
    if [[ -f "$candidate" && -r "$candidate" ]]; then
      THREAT_MODELS+=("$candidate")
    fi
  done
}
