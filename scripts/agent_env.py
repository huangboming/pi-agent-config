#!/usr/bin/env python3
"""Restore the declared macOS user environment; never import runtime configuration."""
from __future__ import annotations

import argparse
import copy
import fcntl
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field

ROOT = Path(__file__).resolve().parent.parent
HARNESS_NAMES = ("pi", "agy")
WORKBENCH_NAME = "workbench"
STATE_PATH = "Library/Application Support/agent-environment/state.json"
CREDENTIAL_DIR = ".config/agent-environment/credentials"
INSTALLERS = {
    "pi": ("https://pi.dev/install.sh", "sh"),
    "agy": ("https://antigravity.google/cli/install.sh", "bash"),
}
SKILL_DEPENDENCIES = {
    "pi-stage-execute": ("tmux", "jq", "pi"),
    "pi-adversarial-review": ("tmux", "jq", "pi"),
    "pi-real-test": ("tmux", "jq", "pi"),
    "pi-red-team": (
        "tmux",
        "jq",
        "pi",
        "gitleaks",
        "osv-scanner",
        "semgrep",
        "govulncheck",
        "cargo-audit",
    ),
    "run-task": ("tmux", "jq", "pi"),
}
DELETE = object()
MISSING = object()


class EnvError(Exception):
    pass


def read_object(path: Path, *, jsonc=False, allow_empty=False):
    if not path.exists():
        return {}
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeError as error:
        raise EnvError(f"Invalid UTF-8 configuration in {path}") from error
    if jsonc:
        # Preserve strings while removing comments and trailing commas.
        token = r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*[\s\S]*?\*/'
        text = re.sub(token, lambda m: m[0] if m[0].startswith('"') else " ", text)
        text = re.sub(r'("(?:\\.|[^"\\])*\")|,\s*(?=[}\]])',
                      lambda m: m[1] if m[1] else "", text)
    if allow_empty and not text.strip():
        return {}
    try:
        result = json.loads(text)
    except json.JSONDecodeError as error:
        raise EnvError(f"Invalid JSON in {path} (line {error.lineno}, column {error.colno})") from error
    if not isinstance(result, dict):
        raise EnvError(f"Expected a JSON object in {path}")
    return result


def require_object(path: Path):
    if not path.is_file():
        raise EnvError(f"Missing declaration: {path}")
    return read_object(path, jsonc=path.suffix == ".jsonc")


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def leaves(value, prefix=()):
    for key, item in value.items():
        if not isinstance(key, str) or not key:
            raise EnvError("Configuration keys must be non-empty strings")
        if isinstance(item, dict):
            yield from leaves(item, prefix + (key,))
        else:
            yield prefix + (key,), item


def lookup(value, keys):
    for key in keys:
        if not isinstance(value, dict) or key not in value:
            return MISSING
        value = value[key]
    return value


def assign(value, keys, item):
    parent = value
    for key in keys[:-1]:
        if not isinstance(parent.get(key), dict):
            parent[key] = {}
        parent = parent[key]
    parent[keys[-1]] = item


def discard(value, keys):
    parent = value
    parents = []
    for key in keys[:-1]:
        if not isinstance(parent.get(key), dict):
            return
        parents.append((parent, key))
        parent = parent[key]
    parent.pop(keys[-1], None)
    for parent, key in reversed(parents):
        if parent[key]:
            break
        del parent[key]


def list_keys(name: str):
    parts = tuple(name.split("."))
    if not parts or any(not part for part in parts):
        raise EnvError(f"Invalid managed array path: {name}")
    return parts


def member_id(item, base: Path):
    source = item.get("source", item.get("path")) if isinstance(item, dict) else item
    if not isinstance(source, str) or not source or "\n" in source:
        raise EnvError("Resource arrays must contain paths or package sources")
    discovery_path = isinstance(item, dict) and "path" in item and "source" not in item
    if discovery_path and source.startswith("~/"):
        raise EnvError("agy discovery paths do not expand ~; use an absolute or relative path")
    if discovery_path or source.startswith(("/", "./", "../", "~/")):
        path = Path(source).expanduser()
        return str((base / path).resolve())
    return source


def target_path(home: Path, relative: str):
    path = Path(relative)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise EnvError("Invalid target in management state")
    target = home / path
    for parent in target.parents:
        if parent == home:
            break
        if parent.is_symlink():
            raise EnvError(f"Refusing symlinked parent directory: {parent}")
    return target


def atomic_write(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


@contextmanager
def state_lock(home):
    path = target_path(home, STATE_PATH).with_suffix(".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise EnvError("Management lock must not be a symlink")
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "w") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise EnvError("Another environment application is running") from error
        yield


@dataclass(frozen=True)
class Dependency:
    binary: str
    manager: str = "brew"
    package: str = ""

    def __post_init__(self):
        if not self.package:
            object.__setattr__(self, "package", self.binary)


@dataclass
class Deployment:
    fields: dict = field(default_factory=dict)
    lists: dict = field(default_factory=dict)
    files: dict = field(default_factory=dict)
    links: dict = field(default_factory=dict)
    git_includes: list = field(default_factory=list)
    manual: list = field(default_factory=list)
    dependencies: dict = field(default_factory=dict)

    def merge_json(self, target, value):
        self.fields.setdefault(target, {}).update(leaves(value))

    def add_dependency(self, dep):
        if isinstance(dep, str):
            dep = Dependency(dep)
        existing = self.dependencies.get(dep.binary)
        if existing and existing != dep:
            raise EnvError(f"Conflicting dependency declaration for {dep.binary}")
        self.dependencies[dep.binary] = dep


@dataclass
class Plan:
    writes: dict = field(default_factory=dict)
    links: dict = field(default_factory=dict)
    removals: set = field(default_factory=set)
    git_include_adds: list = field(default_factory=list)
    git_include_removals: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    takeovers: set = field(default_factory=set)
    record: dict = field(default_factory=lambda: {"json": {}, "files": [], "links": []})


def selections(root, harness):
    selected = require_object(root / "harnesses" / harness / "resources.json")
    if set(selected) != {"skills", "mcp", "instructions"}:
        raise EnvError(f"{harness}: resources.json must declare skills, mcp, instructions")
    for kind, names in selected.items():
        if not isinstance(names, list) or any(
            not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name)
            for name in names
        ) or len(names) != len(set(names)):
            raise EnvError(f"{harness}: invalid or duplicate {kind} selection")
        for name in names:
            suffix = {"skills": f"{name}/SKILL.md", "mcp": f"{name}.json", "instructions": f"{name}.md"}[kind]
            source = root / "shared" / kind / suffix
            if not source.is_file() or not source.resolve().is_relative_to(root / "shared" / kind):
                raise EnvError(f"{harness}: missing or external shared resource {kind}/{name}")
    return selected


def credential_value(home: Path, name: str, *, reveal: bool):
    relative = f"{CREDENTIAL_DIR}/{name}"
    path = target_path(home, relative)
    if not os.path.lexists(path):
        return None, (
            f"Write the credential to ~/{relative} "
            f"(chmod 700 ~/{CREDENTIAL_DIR} && chmod 600 ~/{relative}), then reapply."
        )
    if path.is_symlink() or not path.is_file():
        raise EnvError(f"Credential must be a regular file: {path}")
    if (path.parent.stat().st_mode & 0o077) or (path.stat().st_mode & 0o077):
        return None, (
            f"Restrict permissions with chmod 700 ~/{CREDENTIAL_DIR} && chmod 600 ~/{relative}, then reapply."
        )
    if path.stat().st_size == 0:
        return None, f"Write a non-empty credential to ~/{relative} (mode 0600), then reapply."
    if not reveal:
        return True, None
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeError as error:
        raise EnvError(f"Invalid UTF-8 credential in {path}") from error
    value = raw.rstrip("\r\n")
    if not value or "\n" in value or "\r" in value:
        raise EnvError(f"Credential must be a single non-empty line: {path}")
    return value, None


def render_mcp(root, home, harness, names, deployment, *, materialize):
    policies = require_object(root / "harnesses" / harness / "settings/mcp.json")
    target = ".pi/agent/mcp.json" if harness == "pi" else ".gemini/config/mcp_config.json"
    path = target_path(home, target)
    if path.is_symlink():
        raise EnvError(f"MCP configuration must be a regular file: {path}")
    existing = read_object(path, allow_empty=True)
    for name in names:
        server = require_object(root / "shared/mcp" / f"{name}.json")
        if bool(server.get("url")) == bool(server.get("command")):
            raise EnvError(f"{name}: exactly one of url or command is required")
        if set(server) - {"url", "command", "args", "env", "cwd", "headers", "oauth"}:
            raise EnvError(f"{name}: keep harness-specific MCP options in its native policy")
        if "url" in server and not isinstance(server["url"], str):
            raise EnvError(f"{name}: url must be a string")
        if "command" in server and not isinstance(server["command"], str):
            raise EnvError(f"{name}: command must be a string")
        policy = policies.get(name, {})
        allowed_policy = ({"exposure", "toolExposure", "timeout", "enabled", "description"} if harness == "pi" else
                          {"disabled", "enabledTools", "disabledTools", "tools", "timeoutSeconds", "authProviderType"})
        if not isinstance(policy, dict) or set(policy) - allowed_policy:
            raise EnvError(f"{harness}/{name}: invalid native MCP policy or duplicated connection fields")
        headers = server.get("headers", {})
        if not isinstance(headers, dict):
            raise EnvError(f"{name}: headers must be an object")
        missing = False
        for header, reference in headers.items():
            if isinstance(reference, str):
                continue
            if not isinstance(reference, dict) or set(reference) - {"credential", "env", "prefix"}:
                raise EnvError(f"{name}: invalid credential reference")
            if ("credential" in reference) == ("env" in reference):
                raise EnvError(f"{name}: reference must select credential or env")
            prefix = reference.get("prefix", "")
            key = reference.get("credential", reference.get("env"))
            if not isinstance(prefix, str) or not isinstance(key, str) or not key:
                raise EnvError(f"{name}: invalid credential reference")
            if "credential" in reference:
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", key):
                    raise EnvError(f"{name}: invalid credential name")
                value, instruction = credential_value(home, key, reveal=materialize and harness == "agy")
                dynamic = (
                    f"!{{ printf %s {shlex.quote(prefix)} && tr -d '\\r\\n'; }} "
                    f'< "$HOME/{CREDENTIAL_DIR}/{key}"'
                )
            else:
                if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
                    raise EnvError(f"{name}: invalid environment variable name")
                value = os.environ.get(key)
                dynamic = prefix + "${" + key + "}"
                instruction = f"Set {key} in the harness environment, then reapply."
            if not value:
                missing = True
                deployment.manual.append(f"{harness}/{name}: {instruction}")
                headers[header] = dynamic if harness == "pi" else ""
            elif harness == "pi":
                headers[header] = dynamic
            elif materialize:
                headers[header] = prefix + value
            else:
                # Preview/check never reads credential file contents. Compare the rest of the entry.
                current = lookup(existing, ("mcpServers", name, "headers", header))
                headers[header] = current if isinstance(current, str) and current.startswith(prefix) else prefix + "<resolved on apply>"
        server.update(policy)
        if missing:
            server["enabled" if harness == "pi" else "disabled"] = False if harness == "pi" else True
        deployment.fields.setdefault(target, {})[("mcpServers", name)] = server


def deployment_for(root, home, harness, *, materialize=False):
    selected = selections(root, harness)
    native = root / "harnesses" / harness
    deployment = Deployment()
    instruction_parts = [
        (root / "shared/instructions" / f"{name}.md").read_text(encoding="utf-8").strip()
        for name in selected["instructions"]
    ]
    native_instructions = native / "instructions.md"
    if native_instructions.exists():
        if not native_instructions.is_file() or not native_instructions.resolve().is_relative_to(native.resolve()):
            raise EnvError(f"{harness}: invalid or external native instructions.md")
        instruction_parts.append(native_instructions.read_text(encoding="utf-8").strip())
    instructions = "\n\n".join(part for part in instruction_parts if part)
    if instructions:
        if harness == "pi":
            deployment.files[".pi/agent/APPEND_SYSTEM.md"] = instructions + "\n"
        else:
            deployment.files[".gemini/config/rules/agent-environment.md"] = "---\ntrigger: always_on\n---\n\n" + instructions + "\n"
    settings = require_object(native / "settings/settings.json")
    agy_skills = []
    for skill in sorted((native / "skills").glob("*/SKILL.md")):
        if skill.parent.name in selected["skills"]:
            raise EnvError(f"{harness}: native and shared skill names collide: {skill.parent.name}")
        if harness == "agy":
            agy_skills.append({"path": str(skill.parent)})
    for name in selected["skills"]:
        skill = root / "shared/skills" / name
        content = (skill / "SKILL.md").read_text()
        if not re.search(rf"^name: {re.escape(name)}\s*$", content, re.MULTILINE):
            raise EnvError(f"Skill name must match its resource ID: {name}")
        if harness == "agy":
            agy_skills.append({"path": str(skill)})
    if harness == "pi":
        package = require_object(native / "package.json")
        if package.get("private") is not True or "pi" not in package:
            raise EnvError("Pi package must remain private and declare its resources")
        if "skills" in settings:
            raise EnvError("Pi shared skill paths are generated from resources.json")
        packages = settings.pop("packages", None)
        if not isinstance(packages, list) or any(not isinstance(p, str) or not p for p in packages):
            raise EnvError("Pi packages must be non-empty source strings")
        target = ".pi/agent/settings.json"
        deployment.merge_json(target, settings)
        deployment.fields[target][("quietStartup",)] = DELETE
        deployment.lists[target] = {
            "packages": packages + [str(native)],
            "skills": [str(root / "shared/skills" / name) for name in selected["skills"]],
        }
        deployment.merge_json(".pi/agent/keybindings.json", require_object(native / "settings/keybindings.json"))
        deployment.merge_json(".pi/agent/web-search.json", require_object(native / "settings/extensions/web-search.json"))
        magic_target = ".config/cortexkit/magic-context.jsonc"
        deployment.merge_json(magic_target, require_object(native / "settings/extensions/magic-context.jsonc"))
        deployment.fields[magic_target][("sidekick",)] = DELETE
    else:
        target = ".gemini/antigravity-cli/settings.json"
        permissions = settings.pop("permissions", None)
        if permissions is not None:
            if not isinstance(permissions, dict) or set(permissions) - {"allow", "ask", "deny"}:
                raise EnvError("agy permissions must be an object with allow, ask, or deny arrays")
            for action, rules in permissions.items():
                if not isinstance(rules, list) or any(not isinstance(r, str) or not r or "\n" in r for r in rules):
                    raise EnvError(f"agy permissions.{action} must be non-empty rule strings")
                deployment.lists.setdefault(target, {})[f"permissions.{action}"] = rules
        deployment.merge_json(target, settings)
        deployment.lists[".gemini/config/skills.json"] = {"entries": agy_skills}
        deployment.links[".gemini/antigravity-cli/statusline.sh"] = str(native / "statusline.sh")
        hooks_path = native / "settings/hooks.json"
        if hooks_path.exists():
            hooks = require_object(hooks_path)
            for hook_name, hook_spec in hooks.items():
                if not isinstance(hook_name, str) or not hook_name or not isinstance(hook_spec, dict):
                    raise EnvError(f"agy hook {hook_name!r} must be a non-empty name mapping to an object")
                deployment.fields.setdefault(".gemini/config/hooks.json", {})[(hook_name,)] = hook_spec
        hooks_dir = native / "hooks"
        if hooks_dir.is_dir():
            for script in sorted(hooks_dir.iterdir()):
                if script.name.startswith(".") or script.name == "__pycache__":
                    continue
                if not script.is_file() or not script.resolve().is_relative_to(hooks_dir.resolve()):
                    raise EnvError(f"agy: invalid or external hook script: {script.name}")
                deployment.links[f".gemini/config/hooks/{script.name}"] = str(script)
        deployment.add_dependency("jq")
    for name in selected["skills"]:
        for dependency in SKILL_DEPENDENCIES.get(name, ()):
            if dependency != harness:
                deployment.add_dependency(dependency)
    render_mcp(root, home, harness, selected["mcp"], deployment, materialize=materialize)
    return deployment


def deployment_for_workbench(root, home):
    workbench_dir = (root / WORKBENCH_NAME).resolve()
    manifest = require_object(root / WORKBENCH_NAME / "manifest.json")
    allowed_keys = {"dependencies", "files", "links", "git_includes"}
    if set(manifest) - allowed_keys:
        raise EnvError("workbench: manifest.json may only declare dependencies, files, links, git_includes")
    deployment = Deployment()
    raw_deps = manifest.get("dependencies", [])
    if not isinstance(raw_deps, list):
        raise EnvError("workbench: dependencies must be an array")
    seen_bins = set()
    for item in raw_deps:
        if not isinstance(item, dict) or set(item) - {"binary", "manager", "package"}:
            raise EnvError("workbench: invalid dependency declaration")
        binary = item.get("binary")
        manager = item.get("manager", "brew")
        package = item.get("package", binary)
        if not isinstance(binary, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", binary):
            raise EnvError(f"workbench: invalid dependency binary name: {binary!r}")
        if manager not in ("brew", "brew-cask", "pnpm"):
            raise EnvError(f"workbench: unsupported dependency manager for {binary}: {manager!r}")
        if not isinstance(package, str) or not package or package.startswith("-") or any(ch.isspace() for ch in package):
            raise EnvError(f"workbench: invalid dependency package for {binary}: {package!r}")
        if binary in seen_bins:
            raise EnvError(f"workbench: duplicate dependency binary: {binary}")
        seen_bins.add(binary)
        deployment.add_dependency(Dependency(binary, manager, package))
    for category in ("files", "links"):
        entries = manifest.get(category, [])
        if not isinstance(entries, list):
            raise EnvError(f"workbench: {category} must be an array")
        seen_targets = set()
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {"source", "target"}:
                raise EnvError(f"workbench: each {category} entry must declare source and target")
            source_rel, target_rel = entry["source"], entry["target"]
            if not isinstance(source_rel, str) or not source_rel or Path(source_rel).is_absolute():
                raise EnvError(f"workbench: invalid {category} source path: {source_rel!r}")
            if not isinstance(target_rel, str) or not target_rel:
                raise EnvError(f"workbench: invalid {category} target path: {target_rel!r}")
            target_path(home, target_rel)
            if target_rel in seen_targets:
                raise EnvError(f"workbench: duplicate {category} target: {target_rel}")
            seen_targets.add(target_rel)
            source = root / WORKBENCH_NAME / source_rel
            if not source.is_file() or not source.resolve().is_relative_to(workbench_dir):
                raise EnvError(f"workbench: missing or external {category} source: {source_rel}")
            if category == "files":
                try:
                    deployment.files[target_rel] = source.read_text(encoding="utf-8")
                except UnicodeError as error:
                    raise EnvError(f"workbench: invalid UTF-8 file {source_rel}") from error
            else:
                deployment.links[target_rel] = str(source)
    raw_includes = manifest.get("git_includes", [])
    if not isinstance(raw_includes, list) or any(
        not isinstance(item, str) or not item or "\n" in item or "\r" in item for item in raw_includes
    ) or len(raw_includes) != len(set(raw_includes)):
        raise EnvError("workbench: git_includes must be unique non-empty single-line paths")
    deployment.git_includes = list(raw_includes)
    return deployment


def validate_record(home, record):
    if not isinstance(record, dict):
        raise EnvError("Invalid management state record")
    for category in ("json", "files", "links"):
        if not isinstance(record.get(category), dict if category == "json" else list):
            raise EnvError("Invalid management state record")
        for relative in record[category]:
            if not isinstance(relative, str):
                raise EnvError("Invalid management state path")
            target_path(home, relative)
    for entry in record["json"].values():
        if not isinstance(entry, dict) or not isinstance(entry.get("fields"), list) or not isinstance(entry.get("lists"), dict):
            raise EnvError("Invalid managed JSON record")
        for keys in entry["fields"]:
            if not isinstance(keys, list) or not keys or any(not isinstance(k, str) or not k for k in keys):
                raise EnvError("Invalid managed field path")
        for name, members in entry["lists"].items():
            if not isinstance(name, str) or not isinstance(members, list) or any(not isinstance(m, str) for m in members):
                raise EnvError("Invalid managed array record")
            list_keys(name)
    if "git_includes" in record:
        includes = record["git_includes"]
        if not isinstance(includes, list) or any(not isinstance(item, str) or not item for item in includes):
            raise EnvError("Invalid managed git_includes record")


def load_state(home):
    path = target_path(home, STATE_PATH)
    if path.is_symlink():
        raise EnvError("Management state must not be a symlink")
    if not path.exists():
        return {"version": 1, "harnesses": {}}
    state = read_object(path)
    if state.get("version") != 1 or not isinstance(state.get("harnesses"), dict):
        raise EnvError("Unknown management state format; restore it or confirm takeover again")
    if set(state) - {"version", "harnesses", "workbench"}:
        raise EnvError("Unknown management state format; restore it or confirm takeover again")
    for harness, record in state["harnesses"].items():
        if harness not in HARNESS_NAMES:
            raise EnvError("Invalid harness in management state")
        validate_record(home, record)
    if "workbench" in state:
        validate_record(home, state["workbench"])
    return state


def read_git_includes(home):
    gitconfig = target_path(home, ".gitconfig")
    if gitconfig.is_symlink():
        raise EnvError(f"Git configuration must be a regular file: {gitconfig}")
    if not gitconfig.exists():
        return []
    if gitconfig.is_dir():
        raise EnvError(f"Refusing to replace or read a directory as .gitconfig: {gitconfig}")
    env = dict(os.environ, HOME=str(home), NO_COLOR="1", FORCE_COLOR="0")
    result = subprocess.run(
        ["git", "config", "--file", str(gitconfig), "--get-all", "include.path"],
        cwd=home, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if result.returncode == 0:
        return [line for line in result.stdout.splitlines() if line]
    if result.returncode == 1:
        return []
    raise EnvError(f"Failed to read {gitconfig} (exit {result.returncode})")


def reconcile(root, home, harness, deployment, old):
    plan = Plan()
    previous_json = old.get("json", {})
    targets = set(previous_json) | set(deployment.fields) | set(deployment.lists)
    for relative in sorted(targets):
        path = target_path(home, relative)
        if path.is_symlink():
            raise EnvError(f"JSON configuration must be a regular file: {path}")
        current = read_object(path, jsonc=path.suffix == ".jsonc", allow_empty=True)
        updated = copy.deepcopy(current)
        previous = previous_json.get(relative, {})
        owned = {tuple(keys) for keys in previous.get("fields", [])}
        desired = deployment.fields.get(relative, {})
        lists = deployment.lists.get(relative, {})
        for keys in owned - set(desired):
            discard(updated, keys)
        for keys, value in desired.items():
            observed = lookup(current, keys)
            for size in range(1, len(keys)):
                ancestor = lookup(current, keys[:size])
                if ancestor is not MISSING and not isinstance(ancestor, dict):
                    if keys[:size] not in owned:
                        plan.takeovers.add(f"{relative}: {'.'.join(keys[:size])}")
                    break
            if observed is not MISSING and keys not in owned:
                plan.takeovers.add(f"{relative}: {'.'.join(keys)}")
            if value is DELETE:
                discard(updated, keys)
            else:
                assign(updated, keys, value)
        owned_lists = previous.get("lists", {})
        recorded_lists = {}
        for name in sorted(set(owned_lists) | set(lists)):
            keys = list_keys(name)
            for size in range(1, len(keys)):
                ancestor = lookup(current, keys[:size])
                if ancestor is not MISSING and not isinstance(ancestor, dict):
                    if keys[:size] not in owned:
                        plan.takeovers.add(f"{relative}: {'.'.join(keys[:size])}")
                    break
            raw = lookup(current, keys)
            members = [] if raw is MISSING else raw
            if not isinstance(members, list):
                raise EnvError(f"{relative}: {name} must be an array")
            before = {member_id(item, path.parent) for item in members}
            desired_members = lists.get(name, [])
            wanted = {member_id(item, path.parent): item for item in desired_members}
            if len(wanted) != len(desired_members):
                raise EnvError(f"{harness}: duplicate {name} declaration")
            previously_owned = set(owned_lists.get(name, []))
            legacy = set()
            if harness == "pi" and name == "packages":
                legacy = {key for key in before if key == str(root) or re.fullmatch(
                    r"(?:git:)?(?:https://github\.com/|github\.com/|git@github\.com:|ssh://git@github\.com/)"
                    r"huangboming/pi-agent-config(?:\.git)?(?:@[^\s]+)?", key)}
            for key in (set(wanted) | legacy) & before - previously_owned:
                plan.takeovers.add(f"{relative}: {name}[{key}]")
            kept = [item for item in members
                    if member_id(item, path.parent) not in previously_owned | set(wanted) | legacy]
            existing_by_id = {member_id(item, path.parent): item for item in members}
            kept.extend(existing_by_id.get(key, item) for key, item in wanted.items())
            if kept or (raw is not MISSING and name in lists):
                assign(updated, keys, kept)
            elif raw is not MISSING:
                if len(keys) == 1:
                    assign(updated, keys, kept)
                else:
                    discard(updated, keys)
            if name in lists:
                recorded_lists[name] = list(wanted)
        changed = [".".join(keys) for keys in sorted(set(owned) | set(desired))
                   if lookup(current, keys) != lookup(updated, keys)]
        changed.extend(name for name in sorted(set(owned_lists) | set(lists))
                       if lookup(current, list_keys(name)) != lookup(updated, list_keys(name)))
        tighten_mode = path.exists() and path.stat().st_mode & 0o077
        if updated != current or tighten_mode:
            plan.writes[relative] = json_text(updated)
            if tighten_mode:
                changed.append("permissions -> 0600")
            plan.actions.append(f"UPDATE {relative}: {', '.join(changed)} (values not displayed)")
        if desired or lists:
            plan.record["json"][relative] = {"fields": [list(keys) for keys in sorted(desired)], "lists": recorded_lists}
    for category in ("files", "links"):
        desired = getattr(deployment, category)
        previous = set(old.get(category, []))
        for relative in sorted(previous | set(desired)):
            path = target_path(home, relative)
            exists = os.path.lexists(path)
            if exists and path.is_dir() and not path.is_symlink():
                raise EnvError(f"Refusing to replace or delete a real directory; relocate it first: {path}")
            if relative not in desired:
                if exists:
                    plan.removals.add(relative)
                    plan.actions.append(f"REMOVE {relative}")
                continue
            if exists and relative not in previous:
                plan.takeovers.add(relative)
            value = desired[relative]
            matches = (path.is_symlink() and os.readlink(path) == value) if category == "links" else (
                path.is_file() and not path.is_symlink() and path.read_bytes() == value.encode("utf-8") and not path.stat().st_mode & 0o077)
            if not matches:
                if category == "links":
                    plan.links[relative] = value
                else:
                    plan.writes[relative] = value
                plan.actions.append(f"{'LINK' if category == 'links' else 'WRITE'} {relative}")
            plan.record[category].append(relative)
    previous_includes = list(old.get("git_includes", []))
    desired_includes = list(deployment.git_includes)
    if previous_includes or desired_includes:
        current_includes = read_git_includes(home)
        current_set = set(current_includes)
        previous_set = set(previous_includes)
        desired_set = set(desired_includes)
        for inc in previous_includes:
            if inc not in desired_set and inc in current_set:
                plan.git_include_removals.append(inc)
                plan.actions.append(f"REMOVE .gitconfig: include.path[{inc}]")
        for inc in desired_includes:
            if inc in current_set and inc not in previous_set:
                plan.takeovers.add(f".gitconfig: include.path[{inc}]")
            if inc not in current_set:
                plan.git_include_adds.append(inc)
                plan.actions.append(f"ADD .gitconfig: include.path[{inc}]")
        if desired_includes:
            plan.record["git_includes"] = desired_includes
    return plan


def executable(name, home):
    found = shutil.which(name)
    if found:
        return found
    candidates = [home / ".pi/agent/bin" / name, home / ".local/bin" / name,
                  home / "Library/pnpm/bin" / name,
                  Path("/opt/homebrew/bin") / name, Path("/usr/local/bin") / name]
    return next((str(p) for p in candidates if p.is_file() and os.access(p, os.X_OK)), None)


def run_command(args, home, *, capture=False, extra_env=None):
    env = dict(os.environ, HOME=str(home), NO_COLOR="1", FORCE_COLOR="0")
    if extra_env:
        env.update(extra_env)
    # Never grant trust to project configuration or install a package project-locally.
    result = subprocess.run(args, cwd=home, env=env, text=True,
                            stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.PIPE if capture else None)
    if result.returncode:
        raise EnvError(f"Command failed: {shlex.join(args)} (exit {result.returncode})")
    return result.stdout if capture else None


def package_key(source, home):
    # pi list prints user-scope local packages relative to the agent directory.
    if re.match(r"[a-z][a-z0-9+.-]*:", source):
        return source
    path = Path(source).expanduser()
    return str((path if path.is_absolute() else home / ".pi/agent" / path).resolve())


def missing_packages(root, home):
    settings = require_object(root / "harnesses/pi/settings/settings.json")
    sources = settings["packages"] + [str(root / "harnesses/pi")]
    pi = executable("pi", home)
    if not pi:
        return sources
    listing = run_command([pi, "list", "--no-approve"], home, capture=True).splitlines()
    keys = {package_key(source, home) for source in sources}
    installed = set()
    for index, line in enumerate(listing):
        key = package_key(line.strip().removesuffix(" (filtered)"), home)
        if key in keys and index + 1 < len(listing):
            candidate = listing[index + 1]
            if candidate.startswith("    ") and Path(candidate.strip()).exists():
                installed.add(key)
    return [source for source in sources if package_key(source, home) not in installed]


def installer(url, shell, home):
    with tempfile.TemporaryDirectory(prefix="agent-installer-") as directory:
        path = Path(directory) / "install.sh"
        run_command(["curl", "-fsSL", url, "-o", str(path)], home)
        # Piped stdout prevents the Pi installer from launching a model session.
        with subprocess.Popen([shell, str(path)], cwd=home, env=dict(os.environ, HOME=str(home)),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as process:
            for line in process.stdout:
                print(line, end="", flush=True)
            if process.wait():
                raise EnvError(f"Installer failed: {url}")


def collect_dependencies(deployments):
    deps = {}
    for deployment in deployments.values():
        for binary, dep in deployment.dependencies.items():
            existing = deps.get(binary)
            if existing and existing != dep:
                raise EnvError(f"Conflicting dependency declaration for {binary}")
            deps[binary] = dep
    return deps


def ensure_installed(home, harness_names, deployments):
    deps = collect_dependencies(deployments)
    needed_harnesses = set(harness_names) | (set(deps) & set(HARNESS_NAMES))
    missing_tools = [
        dep for binary, dep in sorted(deps.items())
        if binary not in HARNESS_NAMES and not executable(binary, home)
    ]
    brew_deps = [dep for dep in missing_tools if dep.manager == "brew"]
    cask_deps = [dep for dep in missing_tools if dep.manager == "brew-cask"]
    pnpm_deps = [dep for dep in missing_tools if dep.manager == "pnpm"]
    if pnpm_deps and not executable("pnpm", home) and all(dep.binary != "pnpm" for dep in brew_deps + cask_deps):
        brew_deps.append(Dependency("pnpm", "brew", "pnpm"))
    if brew_deps or cask_deps:
        brew = executable("brew", home)
        if not brew:
            installer("https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh", "/bin/bash", home)
            brew = executable("brew", home)
        if not brew:
            raise EnvError("Homebrew is unavailable; install the listed dependencies and retry")
        if brew_deps:
            run_command([brew, "install", *[dep.package for dep in brew_deps]], home)
        if cask_deps:
            run_command([brew, "install", "--cask", *[dep.package for dep in cask_deps]], home)
        for dep in brew_deps + cask_deps:
            if not executable(dep.binary, home):
                raise EnvError(f"Dependency {dep.binary} is still unavailable after installation")
    if pnpm_deps:
        pnpm = executable("pnpm", home)
        if not pnpm:
            raise EnvError("pnpm is unavailable; install pnpm and retry")
        pnpm_home = home / "Library/pnpm"
        pnpm_bin = pnpm_home / "bin"
        pnpm_bin.mkdir(parents=True, exist_ok=True)
        path_value = f"{pnpm_bin}{os.pathsep}{os.environ.get('PATH', '')}"
        run_command(
            [pnpm, "add", "-g", *[dep.package for dep in pnpm_deps]],
            home,
            extra_env={"PNPM_HOME": str(pnpm_home), "PATH": path_value},
        )
        for dep in pnpm_deps:
            if not executable(dep.binary, home):
                raise EnvError(f"Dependency {dep.binary} is still unavailable after installation")
    for name in HARNESS_NAMES:
        if name in needed_harnesses and not executable(name, home):
            installer(*INSTALLERS[name], home)
        if name in needed_harnesses:
            binary = executable(name, home)
            if not binary:
                raise EnvError(f"{name} was not installed on PATH or in its native user directory")
            run_command([binary, "--version"], home, capture=True)


def show_plan(names, deployments, plans, home, packages):
    all_deps = collect_dependencies(deployments)
    for name in names:
        print(f"[{name}]")
        if name in HARNESS_NAMES and not executable(name, home):
            print(f"  INSTALL {name}: {INSTALLERS[name][0]}")
        for binary, dep in sorted(deployments[name].dependencies.items()):
            if not executable(binary, home):
                if dep.manager == "brew" and dep.package == binary:
                    print(f"  INSTALL dependency: {binary}")
                else:
                    print(f"  INSTALL dependency: {binary} ({dep.manager}: {dep.package})")
        for action in plans[name].actions:
            print(f"  {action}")
        for takeover in sorted(plans[name].takeovers):
            print(f"  CONFIRM first takeover: {takeover}")
        if not plans[name].actions and not plans[name].takeovers:
            print("  Configuration matches the declaration.")
    for source in packages:
        print(f"  INSTALL Pi package: {source}")
    needs_pnpm = any(dep.manager == "pnpm" and not executable(binary, home) for binary, dep in all_deps.items())
    if needs_pnpm and not executable("pnpm", home) and "pnpm" not in all_deps:
        print("  INSTALL dependency: pnpm")
    needs_brew = any(
        dep.manager in ("brew", "brew-cask") and not executable(binary, home)
        for binary, dep in all_deps.items()
        if binary not in HARNESS_NAMES
    ) or (needs_pnpm and not executable("pnpm", home))
    if needs_brew and not executable("brew", home):
        print("  INSTALL Homebrew for missing tool dependencies (may request macOS authorization).")


def confirm(message):
    if not sys.stdin.isatty():
        raise EnvError(message + " Noninteractive: explicitly pass --take-over or --yes as applicable.")
    if input(message + " [y/N] ").strip().lower() not in ("y", "yes"):
        raise EnvError("Cancelled; no configuration was changed")


def apply_plan(home, plan):
    for relative in sorted(plan.removals):
        target_path(home, relative).unlink()
    for relative, content in plan.writes.items():
        atomic_write(target_path(home, relative), content)
    for relative, source in plan.links.items():
        path = target_path(home, relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f".{path.name}.", dir=path.parent) as directory:
            temporary = Path(directory) / "link"
            temporary.symlink_to(source)
            os.replace(temporary, path)
    if plan.git_include_removals or plan.git_include_adds:
        gitconfig = target_path(home, ".gitconfig")
        if gitconfig.is_symlink():
            raise EnvError(f"Git configuration must be a regular file: {gitconfig}")
        for inc in plan.git_include_removals:
            run_command(["git", "config", "--file", str(gitconfig), "--fixed-value", "--unset-all", "include.path", inc], home)
        for inc in plan.git_include_adds:
            run_command(["git", "config", "--file", str(gitconfig), "--add", "include.path", inc], home)


def target_state(state, name):
    if name == WORKBENCH_NAME:
        return state.get(WORKBENCH_NAME, {})
    return state["harnesses"].get(name, {})


def store_target_state(state, name, record):
    if name == WORKBENCH_NAME:
        state[WORKBENCH_NAME] = record
    else:
        state["harnesses"][name] = record


def deployment_for_target(root, home, name, *, materialize=False):
    if name == WORKBENCH_NAME:
        return deployment_for_workbench(root, home)
    return deployment_for(root, home, name, materialize=materialize)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--harness", choices=(*HARNESS_NAMES, "all"), default="all")
    parser.add_argument(
        "--workbench",
        choices=("auto", "only", "skip"),
        default="auto",
        help="workbench tools and configs: auto (with --harness all), only, or skip",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="preview and check local configuration, dependencies and credential references without writing")
    mode.add_argument("--install-only", action="store_true", help="install missing harnesses/dependencies without applying configuration")
    parser.add_argument("--yes", action="store_true", help="approve listed installations and configuration changes, not first takeover")
    parser.add_argument("--take-over", action="store_true", help="explicitly approve first takeover of the listed existing items")
    args = parser.parse_args(argv)
    if args.workbench == "only" and args.harness != "all":
        raise EnvError("--workbench only cannot be combined with a specific --harness")
    if sys.version_info < (3, 9):
        raise EnvError("Python 3.9+ is required")
    if platform.system() != "Darwin":
        raise EnvError("Only macOS is supported")
    home = Path.home().resolve()
    if args.workbench == "only":
        harness_names = []
        names = [WORKBENCH_NAME]
    else:
        harness_names = list(HARNESS_NAMES) if args.harness == "all" else [args.harness]
        include_workbench = args.workbench == "auto" and args.harness == "all"
        names = harness_names + ([WORKBENCH_NAME] if include_workbench else [])
    if "pi" in harness_names and os.environ.get("PI_CODING_AGENT_DIR") and Path(os.environ["PI_CODING_AGENT_DIR"]).expanduser().resolve() != home / ".pi/agent":
        raise EnvError("This source manages ~/.pi/agent; unset PI_CODING_AGENT_DIR before applying")
    deployments = {name: deployment_for_target(ROOT, home, name) for name in names}
    state = load_state(home)
    plans = {name: reconcile(ROOT, home, name, deployments[name], target_state(state, name)) for name in names}
    packages = missing_packages(ROOT, home) if "pi" in harness_names and not args.install_only else []
    show_plan(names, deployments, plans, home, packages)
    manual = sorted({item for d in deployments.values() for item in d.manual})
    if args.check:
        for item in manual:
            print(f"MANUAL {item}")
        needs_work = bool(packages or manual or any(p.actions or p.takeovers for p in plans.values()))
        needs_work |= any(not executable(name, home) for name in harness_names)
        needs_work |= any(not executable(dep, home) for d in deployments.values() for dep in d.dependencies)
        if not needs_work:
            if harness_names:
                print("Configuration ready. Model login and live MCP connections are NOT verified.")
            else:
                print("Configuration ready.")
        return 1 if needs_work else 0
    takeovers = {item for p in plans.values() for item in p.takeovers}
    if takeovers and not args.take_over and not args.install_only:
        confirm("Take over the listed existing configuration items?")
    required = set(harness_names) | {dep for d in deployments.values() for dep in d.dependencies}
    has_installs = bool(packages or any(not executable(name, home) for name in required))
    has_config_changes = not args.install_only and any(p.actions for p in plans.values())
    if not args.yes:
        if has_installs and has_config_changes:
            confirm("Run the listed installations and apply the listed configuration changes? Native installers may also configure shell PATH.")
        elif has_installs:
            confirm("Run the listed installations? Native installers may also configure shell PATH.")
        elif has_config_changes:
            confirm("Apply the listed configuration changes?")
    with state_lock(home):
        # Recheck under the lock; a different run may have completed since preview.
        state = load_state(home)
        locked = {name: reconcile(ROOT, home, name, deployments[name], target_state(state, name)) for name in names}
        if not args.take_over and {item for p in locked.values() for item in p.takeovers} - takeovers:
            raise EnvError("Configuration ownership changed; preview and confirm again")
        if not args.yes and not args.install_only and not has_config_changes and any(p.actions for p in locked.values()):
            raise EnvError("Configuration changed since preview; run again to review and confirm")
        ensure_installed(home, harness_names, deployments)
        if args.install_only:
            print("Installation complete; configuration was not applied.")
            return 0
        if "pi" in harness_names:
            for source in missing_packages(ROOT, home):
                run_command([executable("pi", home), "install", source, "--no-approve"], home)
        for name in names:
            deployment = deployment_for_target(ROOT, home, name, materialize=True)
            plan = reconcile(ROOT, home, name, deployment, target_state(state, name))
            new_takeovers = plan.takeovers - takeovers
            # Native pi install adds only the package declarations we just requested.
            new_takeovers = {item for item in new_takeovers if not any(
                item == f".pi/agent/settings.json: packages[{source}]" for source in packages)}
            if new_takeovers and not args.take_over:
                raise EnvError("Configuration changed during installation; preview and confirm again")
            apply_plan(home, plan)
            store_target_state(state, name, plan.record)
            atomic_write(target_path(home, STATE_PATH), json_text(state))
    print("Configuration applied. Credentials and sessions were not migrated.")
    for name in names:
        if name == "pi":
            print("Pi: run /reload, then /login if needed; verify MCP with pi mcp list.")
        elif name == "agy":
            print("agy: restart (or /skills reload for skills), sign in if needed; inspect /mcp.")
        else:
            print("Workbench: restart lazygit and Winc if open, run `rex config reload` for Rex, and ensure ~/Library/pnpm/bin is on PATH for difit.")
    for item in sorted({item for name in names for item in deployment_for_target(ROOT, home, name).manual}):
        print(f"MANUAL {item}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (EnvError, OSError, KeyboardInterrupt) as error:
        print(f"setup: {error}", file=sys.stderr)
        sys.exit(1)
