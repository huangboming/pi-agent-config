#!/usr/bin/env python3
"""Antigravity PreToolUse safety guard: deny sensitive credentials, gate out-of-workspace writes and risky commands."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys

READ_TOOLS = {"read_file", "view_file"}
WRITE_TOOLS = {
    "write_file",
    "write_to_file",
    "edit_file",
    "replace_file_content",
    "multi_replace_file_content",
}
PATH_ARG_KEYS = (
    "Path",
    "path",
    "TargetFile",
    "targetFile",
    "AbsolutePath",
    "absolutePath",
    "FilePath",
    "filePath",
)
COMMAND_ARG_KEYS = ("CommandLine", "commandLine", "command")

SENSITIVE_HOME_DIRS = (
    ".ssh",
    ".aws",
    ".gnupg",
    ".kube",
    ".config/agent-environment/credentials",
)
SENSITIVE_HOME_FILES = (
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    ".gemini/config/mcp_config.json",
    ".pi/agent/auth.json",
    ".pi/agent/gpt-accounts.json",
)
SAFE_ENV_NAMES = {
    ".env.example",
    ".env.sample",
    ".env.template",
    ".env.dist",
    ".env.schema",
}
PRIVATE_KEY_NAMES = {
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "id_dsa",
}

# Match commands at a shell command boundary (start, separator, subshell, or newline)
# with optional leading env vars or simple command wrappers.
CMD_PREFIX = r"(?:^|[;&|(\n`]\s*(?:(?:sudo|command|exec)\s+|env\s+(?:\S+=\S+\s+)*|(?:[A-Za-z_][A-Za-z0-9_]*=\S+\s+)*)?)"
GIT_GLOBAL_OPTS = r"(?:\s+(?:-[Cc]\s+\S+|--git-dir(?:=\S+|\s+\S+)|--work-tree(?:=\S+|\s+\S+)|--no-pager|-p|--paginate))*"
GIT_ALT_REPO_OPTS = r"(?:\s+(?:-[Cc]\s+\S+|--git-dir(?:=\S+|\s+\S+)|--work-tree(?:=\S+|\s+\S+)))"

KEYCHAIN_READ_RE = re.compile(
    CMD_PREFIX + r"security\b[^;&|\n]*\bfind-(?:generic|internet)-password\b[^;&|\n]*(?:\s-[a-zA-Z]*w\b)",
)
KEYCHAIN_READ_FLAG_FIRST_RE = re.compile(
    CMD_PREFIX + r"security\b[^;&|\n]*\s-[a-zA-Z]*w\b[^;&|\n]*\bfind-(?:generic|internet)-password\b",
)
RM_COMMAND_RE = re.compile(CMD_PREFIX + r"rm\b([^;&|\n]*)")
GIT_FORCE_PUSH_MAIN_RE = re.compile(
    CMD_PREFIX
    + r"git"
    + GIT_GLOBAL_OPTS
    + r"\s+push\b[^;&|\n]*(?:\s(?:-f|--force)\b[^;&|\n]*\b(?:main|master)\b|\b(?:main|master)\b[^;&|\n]*\s(?:-f|--force)\b)"
)
GIT_FORCE_PUSH_RE = re.compile(
    CMD_PREFIX + r"git" + GIT_GLOBAL_OPTS + r"\s+push\b[^;&|\n]*\s(?:-f|--force|--force-with-lease)\b"
)
GIT_ALT_REPO_RISKY_RE = re.compile(
    CMD_PREFIX
    + r"git"
    + GIT_GLOBAL_OPTS
    + GIT_ALT_REPO_OPTS
    + GIT_GLOBAL_OPTS
    + r"\s+(?:push\b|reset\s+[^;&|\n]*--hard\b|clean\b|checkout\s+--\b|restore\b|branch\s+[^;&|\n]*-D\b)"
)


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _candidate_paths(raw: str, base: Path | None) -> list[Path]:
    expanded = Path(os.path.expanduser(raw))
    if not expanded.is_absolute() and base is not None:
        expanded = base / expanded
    candidates = [expanded]
    try:
        resolved = expanded.resolve(strict=False)
        if resolved != expanded:
            candidates.append(resolved)
    except OSError:
        pass
    return candidates


def _sensitive_reason(raw: str, base: Path | None, home: Path) -> str | None:
    resolved_home = home.resolve(strict=False)
    homes = {home, resolved_home}
    for path in _candidate_paths(raw, base):
        name = path.name
        lower_name = name.lower()
        if (lower_name == ".env" or lower_name.startswith(".env.")) and lower_name not in SAFE_ENV_NAMES:
            return f"Blocked access to environment secret file: {name}"
        if name in PRIVATE_KEY_NAMES:
            return f"Blocked access to private key file: {name}"
        for home_root in homes:
            for rel_dir in SENSITIVE_HOME_DIRS:
                if _is_within(path, home_root / rel_dir):
                    return f"Blocked access to sensitive directory ~/{rel_dir}"
            for rel_file in SENSITIVE_HOME_FILES:
                if path == home_root / rel_file:
                    return f"Blocked access to sensitive credential file ~/{rel_file}"
    return None


def _is_in_allowed_write_roots(raw: str, payload: dict, base: Path | None) -> bool:
    roots: list[Path] = []
    for entry in payload.get("workspacePaths") or ():
        if isinstance(entry, str) and entry:
            roots.append(Path(os.path.expanduser(entry)).resolve(strict=False))
    artifact_dir = payload.get("artifactDirectoryPath")
    if isinstance(artifact_dir, str) and artifact_dir:
        roots.append(Path(os.path.expanduser(artifact_dir)).resolve(strict=False))
    if not roots:
        return False
    target = Path(os.path.expanduser(raw))
    if not target.is_absolute() and base is not None:
        target = base / target
    resolved_target = target.resolve(strict=False)
    return any(_is_within(resolved_target, root) for root in roots)


def _rm_wipes_root_or_home(command: str) -> bool:
    for match in RM_COMMAND_RE.finditer(command):
        tokens = match.group(1).split()
        recursive = False
        force = False
        targets: list[str] = []
        end_of_opts = False
        for token in tokens:
            if not end_of_opts and token == "--":
                end_of_opts = True
                continue
            if not end_of_opts and token.startswith("--"):
                if token == "--recursive":
                    recursive = True
                elif token == "--force":
                    force = True
            elif not end_of_opts and token.startswith("-") and len(token) > 1:
                flags = set(token[1:])
                if flags & {"r", "R"}:
                    recursive = True
                if "f" in flags:
                    force = True
            else:
                targets.append(token.strip("\"'"))
        if not (recursive and force):
            continue
        for target in targets:
            normalized = target.rstrip("/") or ("/" if target.startswith("/") else "")
            if normalized in {"/", "/*", "~", "$HOME", "${HOME}"} or target in {"/*", "~/*", "$HOME/*", "${HOME}/*"}:
                return True
    return False


def _evaluate_command(command: str) -> dict:
    if KEYCHAIN_READ_RE.search(command) or KEYCHAIN_READ_FLAG_FIRST_RE.search(command):
        return {"decision": "deny", "reason": "Blocked Keychain secret extraction via security -w."}
    if _rm_wipes_root_or_home(command):
        return {"decision": "deny", "reason": "Blocked recursive forced deletion of root or home directory."}
    if GIT_FORCE_PUSH_MAIN_RE.search(command):
        return {"decision": "deny", "reason": "Blocked force push to main/master."}
    if GIT_FORCE_PUSH_RE.search(command):
        return {"decision": "force_ask", "reason": "Force push requires explicit confirmation."}
    if GIT_ALT_REPO_RISKY_RE.search(command):
        return {
            "decision": "force_ask",
            "reason": "Destructive or remote Git operation targeting another repository requires confirmation.",
        }
    return {"decision": "allow"}


def evaluate(payload: dict, *, home: Path | None = None) -> dict:
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return {"decision": "allow"}
    name = tool_call.get("name")
    args = tool_call.get("args")
    if not isinstance(name, str) or not isinstance(args, dict):
        return {"decision": "allow"}

    resolved_home = home if home is not None else Path.home()
    cwd_raw = payload.get("cwd")
    base = Path(os.path.expanduser(cwd_raw)) if isinstance(cwd_raw, str) and cwd_raw else None
    if base is None:
        workspaces = payload.get("workspacePaths")
        if isinstance(workspaces, list) and workspaces and isinstance(workspaces[0], str):
            base = Path(os.path.expanduser(workspaces[0]))

    if name in READ_TOOLS or name in WRITE_TOOLS:
        raw_path = next((args[k] for k in PATH_ARG_KEYS if isinstance(args.get(k), str) and args[k]), None)
        if raw_path is None:
            return {"decision": "allow"}
        reason = _sensitive_reason(raw_path, base, resolved_home)
        if reason:
            return {"decision": "deny", "reason": reason}
        if name in WRITE_TOOLS and not _is_in_allowed_write_roots(raw_path, payload, base):
            return {"decision": "force_ask", "reason": f"Write outside active workspace requires confirmation: {raw_path}"}
        return {"decision": "allow"}

    if name == "run_command":
        command = next((args[k] for k in COMMAND_ARG_KEYS if isinstance(args.get(k), str) and args[k]), None)
        if command is None:
            return {"decision": "allow"}
        return _evaluate_command(command)

    return {"decision": "allow"}


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        json.dump({"decision": "deny", "reason": "guard.py received invalid JSON payload."}, sys.stdout)
        sys.stdout.write("\n")
        return 0
    if not isinstance(payload, dict):
        json.dump({"decision": "deny", "reason": "guard.py expected a JSON object payload."}, sys.stdout)
        sys.stdout.write("\n")
        return 0
    json.dump(evaluate(payload), sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
