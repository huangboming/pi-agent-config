"""Isolated, socket-free behavioral tests for pi-red-team scripts and invariants."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = ROOT / "shared/skills/pi-red-team"
LAUNCH_SCRIPT = SKILL_DIR / "scripts/launch-redteam.sh"
WAIT_SCRIPT = SKILL_DIR / "scripts/wait-redteam.sh"
FOLLOWUP_SCRIPT = SKILL_DIR / "scripts/send-followup.sh"
INSPECT_SCRIPT = SKILL_DIR / "scripts/inspect-redteam.sh"
FINISH_SCRIPT = SKILL_DIR / "scripts/finish-redteam.sh"

SITECUSTOMIZE_TRANSPORT = r"""
import io
import json
import os
import pathlib
from urllib.error import HTTPError, URLError
from urllib.request import OpenerDirector

config_path = os.environ.get("TEST_HTTP_MOCK_CONFIG")
if config_path:
    cfg = json.loads(pathlib.Path(config_path).read_text(encoding="utf-8"))

    class FakeResponse:
        def __init__(self, status, payload):
            self.status = status
            self._body = json.dumps(payload).encode("utf-8")

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_open(self, req, data=None, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        mode = cfg.get("mode", "ok")
        if mode == "refused":
            raise URLError(ConnectionRefusedError(61, "Connection refused"))
        if mode == "timeout":
            raise TimeoutError("timed out")
        if url.endswith("/models"):
            models = cfg.get("models", ["deepseek-v4.1-flash"])
            return FakeResponse(200, {"object": "list", "data": [{"id": m, "object": "model"} for m in models]})
        raise HTTPError(url, 404, "Not Found", {}, io.BytesIO(b'{"error":"not found"}'))

    OpenerDirector.open = fake_open
"""

FAKE_TMUX = r"""#!/usr/bin/env python3
import json, os, pathlib, shlex, sys

state_dir = pathlib.Path(os.environ["FAKE_TMUX_STATE"])
state_dir.mkdir(parents=True, exist_ok=True)
opts_file = state_dir / "options.json"
launch_file = state_dir / "launch.json"
keys_file = state_dir / "keys.json"
session_marker = state_dir / "session"

def load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default

args = sys.argv[1:]
cmd = args[0] if args else ""

if cmd == "has-session":
    sys.exit(0 if session_marker.exists() else 1)
elif cmd == "new-session":
    session_marker.write_text("active", encoding="utf-8")
    cwd = args[args.index("-c") + 1] if "-c" in args else ""
    runner_cmd = args[-1]
    parts = shlex.split(runner_cmd)
    runner_path = pathlib.Path(parts[-1])
    runner_text = runner_path.read_text(encoding="utf-8")
    launch_file.write_text(json.dumps({"cwd": cwd, "runner_text": runner_text}), encoding="utf-8")
    runner_path.unlink(missing_ok=True)
    sys.exit(0)
elif cmd == "list-panes":
    print("%1")
    sys.exit(0)
elif cmd == "display-message":
    fmt = args[-1]
    if fmt == "#{pane_dead}":
        print("0")
    elif fmt == "#{pane_current_command}":
        print("pi")
    elif fmt == "#{pane_pid}":
        print("424242")
    sys.exit(0)
elif cmd == "set-option":
    key, value = args[-2], args[-1]
    opts = load_json(opts_file, {})
    opts[key] = value
    opts_file.write_text(json.dumps(opts, indent=2), encoding="utf-8")
    sys.exit(0)
elif cmd == "show-options":
    key = args[-1]
    opts = load_json(opts_file, {})
    if key in opts:
        print(opts[key])
        sys.exit(0)
    sys.exit(1)
elif cmd == "capture-pane":
    print("pi pane transcript line")
    sys.exit(0)
elif cmd == "send-keys":
    keys = load_json(keys_file, [])
    keys.append(args[1:])
    keys_file.write_text(json.dumps(keys, indent=2), encoding="utf-8")
    if "/quit" in args:
        session_marker.unlink(missing_ok=True)
    sys.exit(0)
elif cmd == "kill-session":
    session_marker.unlink(missing_ok=True)
    sys.exit(0)
sys.exit(0)
"""

FAKE_PS = "#!/usr/bin/env python3\nprint('pi')\n"
FAKE_PI = "#!/usr/bin/env python3\nimport sys; sys.exit(0)\n"


def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _init_git_repo(path: Path, *, ignore_agents: bool = True) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git_env = _git_env()
    subprocess.run(["git", "init", "-q"], cwd=path, env=git_env, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, env=git_env, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=path, env=git_env, check=True)
    if ignore_agents:
        (path / ".gitignore").write_text(".agents/\n", encoding="utf-8")
        subprocess.run(["git", "add", ".gitignore"], cwd=path, env=git_env, check=True)
    (path / "app.py").write_text("def verify(token):\n    return token == 'dev'\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=path, env=git_env, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=path, env=git_env, check=True)
    return path


def _append_jsonl(path: Path, entries: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for entry in entries:
            handle.write(json.dumps(entry) + "\n")


class PiRedTeamSkillTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pi-red-team-test-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        self.agent_dir = self.home / ".pi/agent"
        self.sessions_dir = self.agent_dir / "sessions"
        self.sessions_dir.mkdir(parents=True)

        self.bin_dir = self.base / "bin"
        self.bin_dir.mkdir()
        for name, script in (("tmux", FAKE_TMUX), ("ps", FAKE_PS), ("pi", FAKE_PI)):
            target = self.bin_dir / name
            target.write_text(script, encoding="utf-8")
            target.chmod(0o755)
        self.tmux_state = self.base / "tmux-state"

    def _make_env(self, providers: dict, mock_cfg: dict) -> dict[str, str]:
        models_path = self.agent_dir / "models.json"
        models_path.parent.mkdir(parents=True, exist_ok=True)
        models_path.write_text(json.dumps({"providers": providers}, indent=2), encoding="utf-8")

        site_dir = self.base / "py-site"
        site_dir.mkdir(parents=True, exist_ok=True)
        (site_dir / "sitecustomize.py").write_text(SITECUSTOMIZE_TRANSPORT, encoding="utf-8")
        cfg_path = self.base / "http-mock.json"
        cfg_path.write_text(json.dumps(mock_cfg), encoding="utf-8")

        env = dict(os.environ)
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{site_dir}{os.pathsep}{existing_pp}" if existing_pp else str(site_dir)
        env["TEST_HTTP_MOCK_CONFIG"] = str(cfg_path)
        env["HOME"] = str(self.home)
        env["GIT_CONFIG_GLOBAL"] = "/dev/null"
        env["GIT_CONFIG_NOSYSTEM"] = "1"
        env["PI_CODING_AGENT_DIR"] = str(self.agent_dir)
        env["PI_CODING_AGENT_SESSION_DIR"] = str(self.sessions_dir)
        env["FAKE_TMUX_STATE"] = str(self.tmux_state)
        env["PATH"] = f"{self.bin_dir}{os.pathsep}{os.environ['PATH']}"
        return env

    def test_fail_closed_exits_2_without_launching_when_local_model_offline(self):
        repo = _init_git_repo(self.base / "repo")
        env = self._make_env(
            {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}},
            {"mode": "refused"},
        )
        proc = subprocess.run(
            ["bash", str(LAUNCH_SCRIPT), "--repo", str(repo), "--session", "rt-offline", "--probe-timeout", "1"],
            input="# Red-team target\n- Target root: test\n",
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("fail-closed (no automatic cloud fallback)", proc.stderr)
        self.assertFalse((self.tmux_state / "session").exists())
        self.assertFalse((self.tmux_state / "launch.json").exists())

    def test_linked_worktree_discovers_main_repo_threat_model_on_local_launch(self):
        main_repo = _init_git_repo(self.base / "main-repo")
        threat_model = main_repo / ".agents/security/threat-model.md"
        threat_model.parent.mkdir(parents=True)
        threat_model.write_text("# Threat Model: main-repo\n", encoding="utf-8")

        worktree = self.base / "linked-wt"
        subprocess.run(
            ["git", "worktree", "add", "-q", "-b", "sec-audit", str(worktree)],
            cwd=main_repo,
            env=_git_env(),
            check=True,
        )

        env = self._make_env(
            {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}},
            {"mode": "ok", "models": ["deepseek-v4.1-flash"]},
        )
        proc = subprocess.run(
            ["bash", str(LAUNCH_SCRIPT), "--repo", str(worktree), "--session", "rt-wt"],
            input="# Red-team target\n- Mode: diff-scoped\n",
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Model: local-vllm/deepseek-v4.1-flash (high)", proc.stdout)
        self.assertIn(f"Threat model: {threat_model}", proc.stdout)

        launch = json.loads((self.tmux_state / "launch.json").read_text(encoding="utf-8"))
        self.assertEqual(Path(launch["cwd"]).resolve(), worktree.resolve())
        exec_line = next(line for line in launch["runner_text"].splitlines() if line.startswith("exec "))
        exec_tokens = shlex.split(exec_line)
        tools_idx = exec_tokens.index("--tools")
        self.assertEqual(exec_tokens[tools_idx + 1], "read,bash,codemode")
        self.assertIn("--no-mcp", exec_tokens)
        ext_idx = exec_tokens.index("-e")
        self.assertEqual(exec_tokens[ext_idx + 1], "builtin:codemode")
        self.assertIn("red-teamer.md", launch["runner_text"])
        self.assertIn(str(threat_model), launch["runner_text"])

    def test_explicit_model_and_explicit_fallback_work_when_authorized(self):
        repo = _init_git_repo(self.base / "repo")
        env = self._make_env({}, {"mode": "refused"})
        proc = subprocess.run(
            [
                "bash",
                str(LAUNCH_SCRIPT),
                "--repo",
                str(repo),
                "--session",
                "rt-explicit",
                "--model",
                "openai-codex/gpt-6.3-astra",
            ],
            input="# Red-team target\n- Target root: test\n",
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Model: openai-codex/gpt-6.3-astra (medium)", proc.stdout)

        (self.tmux_state / "session").unlink()
        env_fb = self._make_env(
            {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}},
            {"mode": "refused"},
        )
        proc_fb = subprocess.run(
            [
                "bash",
                str(LAUNCH_SCRIPT),
                "--repo",
                str(repo),
                "--session",
                "rt-fb",
                "--fallback",
                "openai-codex/gpt-6.3-astra",
                "--probe-timeout",
                "1",
            ],
            input="# Red-team target\n- Target root: test\n",
            env=env_fb,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_fb.returncode, 0, proc_fb.stderr)
        self.assertIn(
            "Model fallback: local-vllm/deepseek-v4.1-flash unavailable (connection refused) -> using openai-codex/gpt-6.3-astra",
            proc_fb.stdout,
        )

    def test_multi_repo_workspace_integrity_followup_and_finish_lifecycle(self):
        workspace = self.base / "v-project"
        vgraph = _init_git_repo(workspace / "vgraph")
        sdk = _init_git_repo(workspace / "sdk")
        wallet = _init_git_repo(workspace / "wallet")

        ws_tm = workspace / ".agents/security/threat-model.md"
        ws_tm.parent.mkdir(parents=True)
        ws_tm.write_text("# Threat Model: v-project cross-repo\n", encoding="utf-8")
        wallet_tm = wallet / ".agents/security/threat-model.md"
        wallet_tm.parent.mkdir(parents=True)
        wallet_tm.write_text("# Threat Model: wallet\n", encoding="utf-8")

        env = self._make_env(
            {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}},
            {"mode": "ok", "models": ["deepseek-v4.1-flash"]},
        )
        launch = subprocess.run(
            ["bash", str(LAUNCH_SCRIPT), "--repo", str(workspace), "--session", "rt-vproj"],
            input="# Red-team target\n- Mode: cross-repo chain (vgraph -> sdk -> wallet)\n",
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(launch.returncode, 0, launch.stderr)
        self.assertIn(f"Target (workspace): {workspace}", launch.stdout)
        self.assertIn("Branch: WORKSPACE(3-repos)", launch.stdout)
        self.assertIn(str(ws_tm), launch.stdout)
        self.assertIn(str(wallet_tm), launch.stdout)

        opts = json.loads((self.tmux_state / "options.json").read_text(encoding="utf-8"))
        pi_session_id = opts["@red_team_pi_session_id"]
        session_file = self.sessions_dir / f"20261215_{pi_session_id}.jsonl"

        # Round 1 completes cleanly; writing reports inside .agents/security/ must not trip tamper alarm.
        (workspace / ".agents/security/reports").mkdir(parents=True, exist_ok=True)
        (wallet / ".agents/security/reports").mkdir(parents=True, exist_ok=True)
        _append_jsonl(
            session_file,
            [
                {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "round 1"}]}},
                {
                    "type": "message",
                    "message": {
                        "role": "assistant",
                        "provider": "local-vllm",
                        "model": "deepseek-v4.1-flash",
                        "stopReason": "stop",
                        "content": [{"type": "text", "text": "## Posture verdict\nleads_only"}],
                    },
                },
            ],
        )

        wait1 = subprocess.run(
            [
                "bash",
                str(WAIT_SCRIPT),
                "--repo",
                str(workspace),
                "--session",
                "rt-vproj",
                "--timeout",
                "5",
                "--interval",
                "0.05",
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(wait1.returncode, 0, wait1.stderr)
        self.assertIn("Wait status: completed", wait1.stdout)
        self.assertIn("Worktree integrity: UNCHANGED", wait1.stdout)
        self.assertIn("leads_only", wait1.stdout)

        # Round 2 follow-up advances cursor and detects mid-turn state until completed.
        followup_brief = self.base / "round2.md"
        followup_brief.write_text("Chain poisoned vgraph edge payload through sdk into wallet signer.\n", encoding="utf-8")
        send = subprocess.run(
            [
                "bash",
                str(FOLLOWUP_SCRIPT),
                "--session",
                "rt-vproj",
                "--prompt-file",
                str(followup_brief),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(send.returncode, 0, send.stderr)

        opts_after_followup = json.loads((self.tmux_state / "options.json").read_text(encoding="utf-8"))
        self.assertEqual(opts_after_followup["@red_team_turn_cursor"], "2")

        # Mid-turn toolUse must reject premature second follow-up.
        _append_jsonl(
            session_file,
            [
                {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "round 2"}]}},
                {
                    "type": "message",
                    "message": {
                        "role": "assistant",
                        "stopReason": "toolUse",
                        "content": [{"type": "toolCall", "name": "bash"}],
                    },
                },
            ],
        )
        mid_turn_send = subprocess.run(
            ["bash", str(FOLLOWUP_SCRIPT), "--session", "rt-vproj", "--prompt-file", str(followup_brief)],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(mid_turn_send.returncode, 0)
        self.assertIn("still mid-turn", mid_turn_send.stderr)

        # Mutating any child repo OR dropping a stray file at workspace root must trip tamper detection.
        leaked_artifact = wallet / "leftover_poc.py"
        leaked_artifact.write_text("print('oops')\n", encoding="utf-8")
        _append_jsonl(
            session_file,
            [
                {
                    "type": "message",
                    "message": {
                        "role": "assistant",
                        "provider": "local-vllm",
                        "model": "deepseek-v4.1-flash",
                        "stopReason": "stop",
                        "content": [{"type": "text", "text": "## Posture verdict\nvulnerable"}],
                    },
                }
            ],
        )
        wait2 = subprocess.run(
            [
                "bash",
                str(WAIT_SCRIPT),
                "--repo",
                str(workspace),
                "--session",
                "rt-vproj",
                "--timeout",
                "5",
                "--interval",
                "0.05",
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(wait2.returncode, 0, wait2.stderr)
        self.assertIn("Worktree integrity: WARNING: WORKTREE CHANGED SINCE LAUNCH", wait2.stdout)
        self.assertIn("vulnerable", wait2.stdout)

        # Clean child repo, drop stray file in workspace root -> inspect still flags workspace mutation.
        leaked_artifact.unlink()
        stray_root_file = workspace / "stray_dump.json"
        stray_root_file.write_text("{}\n", encoding="utf-8")
        inspect_dirty = subprocess.run(
            ["bash", str(INSPECT_SCRIPT), "--repo", str(workspace), "--session", "rt-vproj"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(inspect_dirty.returncode, 0, inspect_dirty.stderr)
        self.assertIn("Worktree integrity: WARNING: WORKTREE CHANGED SINCE LAUNCH", inspect_dirty.stdout)

        # Remove stray root file -> integrity returns to UNCHANGED; finish closes session via /quit.
        stray_root_file.unlink()
        _ = (vgraph, sdk)
        inspect_clean = subprocess.run(
            ["bash", str(INSPECT_SCRIPT), "--repo", str(workspace), "--session", "rt-vproj"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(inspect_clean.returncode, 0, inspect_clean.stderr)
        self.assertIn("Worktree integrity: UNCHANGED", inspect_clean.stdout)

        finish = subprocess.run(
            ["bash", str(FINISH_SCRIPT), "--session", "rt-vproj", "--timeout", "3"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(finish.returncode, 0, finish.stderr)
        self.assertIn("exited cleanly", finish.stdout)
        self.assertFalse((self.tmux_state / "session").exists())

    def test_wait_and_inspect_report_failed_on_error_aborted_or_empty_stop(self):
        repo = _init_git_repo(self.base / "repo-err")
        env = self._make_env(
            {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}},
            {"mode": "ok", "models": ["deepseek-v4.1-flash"]},
        )
        launch = subprocess.run(
            ["bash", str(LAUNCH_SCRIPT), "--repo", str(repo), "--session", "rt-err"],
            input="# Red-team target\n- Mode: diff-scoped\n",
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(launch.returncode, 0, launch.stderr)
        opts = json.loads((self.tmux_state / "options.json").read_text(encoding="utf-8"))
        pi_session_id = opts["@red_team_pi_session_id"]
        session_file = self.sessions_dir / f"20261221_{pi_session_id}.jsonl"

        _append_jsonl(
            session_file,
            [
                {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "round 1"}]}},
                {
                    "type": "message",
                    "message": {
                        "role": "assistant",
                        "provider": "local-vllm",
                        "model": "deepseek-v4.1-flash",
                        "stopReason": "error",
                        "errorMessage": "rate limit exceeded",
                        "content": [],
                    },
                },
            ],
        )

        wait_err = subprocess.run(
            [
                "bash",
                str(WAIT_SCRIPT),
                "--repo",
                str(repo),
                "--session",
                "rt-err",
                "--timeout",
                "5",
                "--interval",
                "0.05",
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(wait_err.returncode, 1)
        self.assertIn("Wait status: failed", wait_err.stdout)
        self.assertIn("Next action: Inspect errorMessage and pane tail below, close via finish-redteam.sh", wait_err.stdout)
        self.assertIn('"turnStatus": "failed"', wait_err.stdout)
        self.assertIn('"errorMessage": "rate limit exceeded"', wait_err.stdout)

        inspect_err = subprocess.run(
            ["bash", str(INSPECT_SCRIPT), "--repo", str(repo), "--session", "rt-err"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(inspect_err.returncode, 0, inspect_err.stderr)
        self.assertIn('"turnStatus": "failed"', inspect_err.stdout)
        self.assertIn('"errorMessage": "rate limit exceeded"', inspect_err.stdout)

        # Even stopReason="stop" with empty text must report failed.
        session_file.unlink()
        _append_jsonl(
            session_file,
            [
                {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "round 1"}]}},
                {
                    "type": "message",
                    "message": {
                        "role": "assistant",
                        "provider": "openai-codex",
                        "model": "gpt-6.3-astra",
                        "stopReason": "stop",
                        "content": [{"type": "text", "text": "   \n"}],
                    },
                },
            ],
        )
        wait_empty = subprocess.run(
            [
                "bash",
                str(WAIT_SCRIPT),
                "--repo",
                str(repo),
                "--session",
                "rt-err",
                "--timeout",
                "5",
                "--interval",
                "0.05",
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(wait_empty.returncode, 1)
        self.assertIn("Wait status: failed", wait_empty.stdout)
        self.assertIn('"turnStatus": "failed"', wait_empty.stdout)

    def test_sibling_wait_and_inspect_scripts_fail_on_error_stop(self):
        repo = _init_git_repo(self.base / "repo-siblings")
        head_sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=repo, env=_git_env(), text=True
        ).strip()
        env = self._make_env(
            {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}},
            {"mode": "ok", "models": ["deepseek-v4.1-flash"]},
        )

        cases = (
            (
                "review",
                ROOT / "shared/skills/pi-adversarial-review/scripts/launch-review.sh",
                ROOT / "shared/skills/pi-adversarial-review/scripts/wait-review.sh",
                ROOT / "shared/skills/pi-adversarial-review/scripts/inspect-review.sh",
                ["--repo", str(repo), "--session", "sib-review"],
                ["--repo", str(repo), "--session", "sib-review"],
                "@review_pi_session_id",
                "# Review target\n- Repository: test\n",
            ),
            (
                "test",
                ROOT / "shared/skills/pi-real-test/scripts/launch-test.sh",
                ROOT / "shared/skills/pi-real-test/scripts/wait-test.sh",
                ROOT / "shared/skills/pi-real-test/scripts/inspect-test.sh",
                ["--repo", str(repo), "--session", "sib-test"],
                ["--repo", str(repo), "--session", "sib-test"],
                "@real_test_pi_session_id",
                "# Test target\n- Repository: test\n",
            ),
            (
                "stage",
                ROOT / "shared/skills/pi-stage-execute/scripts/launch-stage.sh",
                ROOT / "shared/skills/pi-stage-execute/scripts/wait-stage.sh",
                ROOT / "shared/skills/pi-stage-execute/scripts/inspect-stage.sh",
                ["new", "--repo", str(repo), "--session", "sib-stage", "--baseline", head_sha],
                ["--repo", str(repo), "--session", "sib-stage", "--baseline", head_sha],
                "@delegate_pi_session_id",
                "# Context\n- Repository: test\n",
            ),
        )

        for label, launch_s, wait_s, inspect_s, launch_args, check_args, sid_opt, prompt in cases:
            with self.subTest(skill=label):
                for marker in ("session", "options.json", "launch.json"):
                    (self.tmux_state / marker).unlink(missing_ok=True)
                launched = subprocess.run(
                    ["bash", str(launch_s), *launch_args],
                    input=prompt,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(launched.returncode, 0, launched.stderr)
                opts = json.loads((self.tmux_state / "options.json").read_text(encoding="utf-8"))
                pi_sid = opts[sid_opt]
                session_file = self.sessions_dir / f"20261221_{pi_sid}.jsonl"
                _append_jsonl(
                    session_file,
                    [
                        {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "run"}]}},
                        {
                            "type": "message",
                            "message": {
                                "role": "assistant",
                                "provider": "openai-codex",
                                "model": "gpt-6.3-astra",
                                "stopReason": "aborted",
                                "errorMessage": "quota exhausted",
                                "content": [],
                            },
                        },
                    ],
                )
                waited = subprocess.run(
                    ["bash", str(wait_s), *check_args, "--timeout", "5", "--interval", "0.05"],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(waited.returncode, 1)
                self.assertIn("Wait status: failed", waited.stdout)
                self.assertIn(f"finish-{label}.sh", waited.stdout)
                self.assertIn("Next action:", waited.stdout)
                self.assertIn('"turnStatus": "failed"', waited.stdout)
                self.assertIn('"errorMessage": "quota exhausted"', waited.stdout)

                inspected = subprocess.run(
                    ["bash", str(inspect_s), *check_args],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(inspected.returncode, 0, inspected.stderr)
                self.assertIn('"turnStatus": "failed"', inspected.stdout)
                self.assertIn('"errorMessage": "quota exhausted"', inspected.stdout)

    def test_wait_running_emits_jit_next_action_for_stall_and_long_elapsed(self):
        repo = _init_git_repo(self.base / "repo-running-jit")
        env = self._make_env(
            {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}},
            {"mode": "ok", "models": ["deepseek-v4.1-flash"]},
        )
        launched = subprocess.run(
            ["bash", str(LAUNCH_SCRIPT), "--repo", str(repo), "--session", "rt-jit"],
            input="# Red-team target\n- Target root: test\n",
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(launched.returncode, 0, launched.stderr)
        opts_path = self.tmux_state / "options.json"
        opts = json.loads(opts_path.read_text(encoding="utf-8"))
        pi_sid = opts["@red_team_pi_session_id"]
        session_file = self.sessions_dir / f"20261221_{pi_sid}.jsonl"

        # Case 1: stalled (no session file / pane unchanged) -> inspect and abort/retry.
        stalled = subprocess.run(
            ["bash", str(WAIT_SCRIPT), "--repo", str(repo), "--session", "rt-jit", "--timeout", "1", "--interval", "0.05"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(stalled.returncode, 0, stalled.stderr)
        self.assertIn("Wait status: running", stalled.stdout)
        self.assertIn("Warning:", stalled.stdout)
        self.assertIn("Next action: Run inspect-redteam.sh now and abort or retry", stalled.stdout)

        # Case 2: active progress past 16m (>= 960s) -> inspect or consult user.
        _append_jsonl(
            session_file,
            [
                {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "go"}]}},
            ],
        )
        opts["@red_team_turn_started_at"] = str(int(time.time()) - 1000)
        opts_path.write_text(json.dumps(opts), encoding="utf-8")
        proc = subprocess.Popen(
            ["bash", str(WAIT_SCRIPT), "--repo", str(repo), "--session", "rt-jit", "--timeout", "2", "--interval", "0.05"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        time.sleep(1.0)
        _append_jsonl(
            session_file,
            [
                {
                    "type": "message",
                    "message": {
                        "role": "assistant",
                        "stopReason": "toolUse",
                        "content": [{"type": "toolCall", "name": "bash"}],
                    },
                }
            ],
        )
        out_long, err_long = proc.communicate(timeout=10)
        self.assertEqual(proc.returncode, 0, err_long)
        self.assertIn("Wait status: running", out_long)
        self.assertIn("Next action: Elapsed >= 16m (4 windows); run inspect-redteam.sh or consult the user", out_long)

        # Case 3: fresh healthy progress (elapsed < 960s and session file grows) -> re-run wait-redteam.sh.
        opts["@red_team_turn_started_at"] = str(int(time.time()))
        opts_path.write_text(json.dumps(opts), encoding="utf-8")
        proc2 = subprocess.Popen(
            ["bash", str(WAIT_SCRIPT), "--repo", str(repo), "--session", "rt-jit", "--timeout", "2", "--interval", "0.05"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        time.sleep(1.0)
        _append_jsonl(
            session_file,
            [
                {
                    "type": "message",
                    "message": {
                        "role": "toolResult",
                        "toolName": "bash",
                        "content": [{"type": "text", "text": "ok"}],
                    },
                }
            ],
        )
        out_ok, err_ok = proc2.communicate(timeout=10)
        self.assertEqual(proc2.returncode, 0, err_ok)
        self.assertIn("Wait status: running", out_ok)
        self.assertIn("Next action: Re-run wait-redteam.sh", out_ok)


if __name__ == "__main__":
    unittest.main()
