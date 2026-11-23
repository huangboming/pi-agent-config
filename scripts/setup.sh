#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
command -v python3 >/dev/null 2>&1 || {
	printf 'setup: Python 3.9+ is required (install Xcode Command Line Tools or Python).\n' >&2
	exit 1
}
exec python3 "$repo_dir/scripts/agent_env.py" "$@"
