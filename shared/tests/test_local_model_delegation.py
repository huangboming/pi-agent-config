"""Isolated, socket-free tests for local-model probing, pi-real-test fallback, and audit-harness Step 3."""

from __future__ import annotations

import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import OpenerDirector

ROOT = Path(__file__).resolve().parents[2]
LOCAL_MODEL_PATH = ROOT / "shared/scripts/local_model.py"
LAUNCH_TEST_PATH = ROOT / "shared/skills/pi-real-test/scripts/launch-test.sh"
ANALYZE_BATCHES_PATH = ROOT / "shared/skills/audit-harness/scripts/analyze-batches.py"
EXTRACT_SESSIONS_PATH = ROOT / "shared/skills/audit-harness/scripts/extract-sessions.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


local_model = _load_module("local_model_under_test", LOCAL_MODEL_PATH)

# Injected via PYTHONPATH only for subprocess tests so zero TCP sockets are needed
# inside restricted sandboxes while exercising the real CLI scripts end-to-end.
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
        headers = {k.lower(): v for k, v in req.header_items()}
        expected_auth = cfg.get("expected_auth")
        if expected_auth and headers.get("authorization") != expected_auth:
            raise HTTPError(url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":"unauthorized"}'))

        mode = cfg.get("mode", "ok")
        if mode == "refused":
            raise URLError(ConnectionRefusedError(61, "Connection refused"))
        if mode == "timeout":
            raise TimeoutError("timed out")

        if url.endswith("/models"):
            status = cfg.get("models_status", 200)
            if status != 200:
                raise HTTPError(url, status, "Unavailable", {}, io.BytesIO(b'{"error":"unavailable"}'))
            models = cfg.get("models", ["deepseek-v4.1-flash"])
            return FakeResponse(200, {"object": "list", "data": [{"id": m, "object": "model"} for m in models]})

        if url.endswith("/chat/completions"):
            body = json.loads((req.data or b"{}").decode("utf-8"))
            user_msg = body["messages"][1]["content"]
            for fail_token in cfg.get("fail_chat_containing", []):
                if fail_token in user_msg:
                    raise HTTPError(url, 500, "Server Error", {}, io.BytesIO(b'{"error":"vllm oom"}'))
            for empty_token in cfg.get("empty_think_containing", []):
                if empty_token in user_msg:
                    return FakeResponse(
                        200,
                        {"choices": [{"message": {"content": "<think>cutoff before answer</think>"}}]},
                    )
            label = "batch_1" if "batch_1.md" in user_msg else "batch_2"
            return FakeResponse(
                200,
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    f"<think>internal reasoning for {label}</think>\n"
                                    f"## 1. Repeated workflows\nNone observed.\n\n"
                                    f"## 2. User corrections\n- Observed finding in {label}.\n"
                                )
                            }
                        }
                    ]
                },
            )

        raise HTTPError(url, 404, "Not Found", {}, io.BytesIO(b'{"error":"not found"}'))

    OpenerDirector.open = fake_open
"""

FAKE_TMUX = r"""#!/usr/bin/env python3
import json, os, pathlib, shlex, sys

state_dir = pathlib.Path(os.environ["FAKE_TMUX_STATE"])
state_dir.mkdir(parents=True, exist_ok=True)
opts_file = state_dir / "options.json"
launch_file = state_dir / "launch.json"

def load_opts():
    return json.loads(opts_file.read_text()) if opts_file.exists() else {}

args = sys.argv[1:]
cmd = args[0] if args else ""

if cmd == "has-session":
    exists = (state_dir / "session").exists()
    sys.exit(0 if exists else 1)
elif cmd == "new-session":
    (state_dir / "session").write_text("active")
    runner_cmd = args[-1]
    parts = shlex.split(runner_cmd)
    runner_path = pathlib.Path(parts[-1])
    runner_text = runner_path.read_text()
    launch_file.write_text(json.dumps({"runner_text": runner_text}))
    runner_path.unlink(missing_ok=True)
    sys.exit(0)
elif cmd == "list-panes":
    print("%1")
    sys.exit(0)
elif cmd == "display-message":
    fmt = args[-1]
    if fmt == "#{pane_current_command}":
        print("pi")
    elif fmt == "#{pane_pid}":
        print("424242")
    sys.exit(0)
elif cmd == "set-option":
    key, value = args[-2], args[-1]
    opts = load_opts()
    opts[key] = value
    opts_file.write_text(json.dumps(opts, indent=2))
    sys.exit(0)
elif cmd == "kill-session":
    (state_dir / "session").unlink(missing_ok=True)
    sys.exit(0)
sys.exit(0)
"""

FAKE_PS = "#!/usr/bin/env python3\nprint('pi')\n"
FAKE_PI = "#!/usr/bin/env python3\nimport sys; sys.exit(0)\n"


def _write_models_json(path: Path, providers: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"providers": providers}, indent=2), encoding="utf-8")
    return path


def _setup_http_mock_env(base_dir: Path, mock_cfg: dict, extra_env: dict | None = None) -> dict[str, str]:
    site_dir = base_dir / "py-site"
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "sitecustomize.py").write_text(SITECUSTOMIZE_TRANSPORT, encoding="utf-8")
    cfg_path = base_dir / "http-mock.json"
    cfg_path.write_text(json.dumps(mock_cfg), encoding="utf-8")
    env = dict(os.environ)
    if extra_env:
        env.update(extra_env)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{site_dir}{os.pathsep}{existing_pp}" if existing_pp else str(site_dir)
    env["TEST_HTTP_MOCK_CONFIG"] = str(cfg_path)
    return env


class _FakeResponse:
    def __init__(self, status: int, payload: dict):
        self.status = status
        self._body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class LocalModelProbeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="local-model-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.models_file = self.root / "models.json"

    def test_probe_succeeds_with_env_api_key(self):
        _write_models_json(
            self.models_file,
            {
                "local-vllm": {
                    "baseUrl": "http://127.0.0.1:8000/v1",
                    "apiKey": "TEST_LOCAL_VLLM_KEY",
                }
            },
        )
        env = _setup_http_mock_env(
            self.root,
            {"mode": "ok", "models": ["deepseek-v4.1-flash"], "expected_auth": "Bearer secret-from-env"},
            {"TEST_LOCAL_VLLM_KEY": "secret-from-env"},
        )
        proc = subprocess.run(
            [
                sys.executable,
                str(LOCAL_MODEL_PATH),
                "probe",
                "--model",
                "local-vllm/deepseek-v4.1-flash",
                "--models-file",
                str(self.models_file),
                "--json",
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["model_id"], "deepseek-v4.1-flash")

    def test_probe_detects_missing_model_and_resolves_fallback(self):
        _write_models_json(
            self.models_file,
            {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}},
        )
        original_open = OpenerDirector.open
        self.addCleanup(setattr, OpenerDirector, "open", original_open)
        OpenerDirector.open = lambda self, req, data=None, timeout=None: _FakeResponse(
            200, {"object": "list", "data": [{"id": "other-model"}]}
        )

        resolved = local_model.resolve_model(
            "local-vllm/deepseek-v4.1-flash",
            fallback="openai-codex/gpt-6.3-astra",
            models_file=self.models_file,
        )
        self.assertEqual(resolved["selected"], "openai-codex/gpt-6.3-astra")
        self.assertTrue(resolved["fallback_used"])
        self.assertIn("not loaded", resolved["reason"])
        self.assertIn("other-model", resolved["reason"])

    def test_probe_handles_connection_refused_timeout_and_http_error(self):
        _write_models_json(
            self.models_file,
            {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}},
        )
        original_open = OpenerDirector.open
        self.addCleanup(setattr, OpenerDirector, "open", original_open)

        def raise_refused(self, req, data=None, timeout=None):
            raise URLError(ConnectionRefusedError(61, "Connection refused"))

        OpenerDirector.open = raise_refused
        refused = local_model.probe_model(
            "local-vllm/deepseek-v4.1-flash",
            timeout=1.0,
            models_file=self.models_file,
        )
        self.assertFalse(refused.ok)
        self.assertEqual(refused.reason, "connection refused")

        def raise_timeout(self, req, data=None, timeout=None):
            raise TimeoutError("timed out")

        OpenerDirector.open = raise_timeout
        timed_out = local_model.probe_model(
            "local-vllm/deepseek-v4.1-flash",
            timeout=0.5,
            models_file=self.models_file,
        )
        self.assertFalse(timed_out.ok)
        self.assertEqual(timed_out.reason, "timeout (0.5s)")

        def raise_503(self, req, data=None, timeout=None):
            raise HTTPError(req.full_url, 503, "Service Unavailable", {}, io.BytesIO(b"loading"))

        OpenerDirector.open = raise_503
        unready = local_model.probe_model(
            "local-vllm/deepseek-v4.1-flash",
            models_file=self.models_file,
        )
        self.assertFalse(unready.ok)
        self.assertEqual(unready.reason, "HTTP 503 from /models")

    def test_probe_handles_missing_models_file_and_proxy_detection(self):
        missing = local_model.probe_model(
            "local-vllm/deepseek-v4.1-flash",
            models_file=self.root / "nonexistent.json",
        )
        self.assertFalse(missing.ok)
        self.assertIn("models.json not found", missing.reason)

        self.assertTrue(local_model.is_local_or_private_url("http://127.0.0.1:8000/v1"))
        self.assertTrue(local_model.is_local_or_private_url("http://192.168.1.50:8000/v1"))
        self.assertTrue(local_model.is_local_or_private_url("http://mac-studio.local:8000/v1"))
        self.assertFalse(local_model.is_local_or_private_url("https://api.openai.com/v1"))


class LaunchTestFallbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="launch-test-fallback-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.repo = self.base / "repo"
        self.repo.mkdir()
        git_env = dict(os.environ)
        git_env["GIT_CONFIG_GLOBAL"] = "/dev/null"
        git_env["GIT_CONFIG_NOSYSTEM"] = "1"
        subprocess.run(["git", "init", "-q"], cwd=self.repo, env=git_env, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.repo, env=git_env, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.repo, env=git_env, check=True)
        (self.repo / "README.md").write_text("hello\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.repo, env=git_env, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.repo, env=git_env, check=True)

        self.home = self.base / "home"
        self.home.mkdir()
        self.bin_dir = self.base / "bin"
        self.bin_dir.mkdir()
        for name, script in (("tmux", FAKE_TMUX), ("ps", FAKE_PS), ("pi", FAKE_PI)):
            target = self.bin_dir / name
            target.write_text(script, encoding="utf-8")
            target.chmod(0o755)
        self.tmux_state = self.base / "tmux-state"

    def _run_launch(self, extra_args: list[str], models_providers: dict, mock_cfg: dict):
        agent_dir = self.home / ".pi/agent"
        _write_models_json(agent_dir / "models.json", models_providers)
        env = _setup_http_mock_env(
            self.base,
            mock_cfg,
            {
                "HOME": str(self.home),
                "GIT_CONFIG_GLOBAL": "/dev/null",
                "GIT_CONFIG_NOSYSTEM": "1",
                "PI_CODING_AGENT_DIR": str(agent_dir),
                "FAKE_TMUX_STATE": str(self.tmux_state),
                "PATH": f"{self.bin_dir}{os.pathsep}{os.environ['PATH']}",
            },
        )
        return subprocess.run(
            [
                "bash",
                str(LAUNCH_TEST_PATH),
                "--repo",
                str(self.repo),
                "--session",
                "test-session",
                *extra_args,
            ],
            input="# Test target\n- Repository: test\n",
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_defaults_to_local_deepseek_when_reachable(self):
        proc = self._run_launch(
            [],
            {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}},
            {"mode": "ok", "models": ["deepseek-v4.1-flash"]},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("Model fallback:", proc.stdout)
        self.assertIn("Model: local-vllm/deepseek-v4.1-flash (high)", proc.stdout)

        opts = json.loads((self.tmux_state / "options.json").read_text())
        self.assertEqual(opts["@real_test_model"], "local-vllm/deepseek-v4.1-flash")
        self.assertEqual(opts["@real_test_thinking"], "high")
        self.assertNotIn("@real_test_fallback_reason", opts)

        launch = json.loads((self.tmux_state / "launch.json").read_text())
        self.assertIn("local-vllm/deepseek-v4.1-flash", launch["runner_text"])

    def test_falls_back_to_cloud_default_with_notice_when_local_unavailable(self):
        proc = self._run_launch(
            ["--probe-timeout", "1"],
            {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}},
            {"mode": "refused"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(
            "Model fallback: local-vllm/deepseek-v4.1-flash unavailable (connection refused) -> using openai-codex/gpt-6.3-astra",
            proc.stdout,
        )
        self.assertIn("Model: openai-codex/gpt-6.3-astra (medium)", proc.stdout)

        opts = json.loads((self.tmux_state / "options.json").read_text())
        self.assertEqual(opts["@real_test_model"], "openai-codex/gpt-6.3-astra")
        self.assertEqual(opts["@real_test_fallback_from"], "local-vllm/deepseek-v4.1-flash")
        self.assertEqual(opts["@real_test_fallback_reason"], "connection refused")

        launch = json.loads((self.tmux_state / "launch.json").read_text())
        self.assertIn("openai-codex/gpt-6.3-astra", launch["runner_text"])

    def test_explicit_model_skips_probe_unless_fallback_requested(self):
        proc = self._run_launch(
            ["--model", "openai-codex/gpt-6.3-astra"],
            {},
            {"mode": "refused"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("Model fallback:", proc.stdout)
        self.assertIn("Model: openai-codex/gpt-6.3-astra (medium)", proc.stdout)

        (self.tmux_state / "session").unlink()
        proc2 = self._run_launch(
            ["--model", "local-vllm/missing-model", "--fallback", "openai-codex/gpt-6.3-astra"],
            {},
            {"mode": "refused"},
        )
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        self.assertIn("Model fallback: local-vllm/missing-model unavailable", proc2.stdout)
        self.assertIn("Model: openai-codex/gpt-6.3-astra (medium)", proc2.stdout)


class AuditHarnessAnalyzeBatchesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="audit-analyze-test-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.extract_dir = self.base / "extract"
        chunks = self.extract_dir / "chunks"
        chunks.mkdir(parents=True)
        (chunks / "batch_1.md").write_text(
            "SESSION [agy] aaa11111 | 2026-12-10 | Turn #1\nplease fix commit scope\n",
            encoding="utf-8",
        )
        (chunks / "batch_2.md").write_text(
            "SESSION [pi] bbb22222 | 2026-12-11 | Turn #2\nstop adding defensive checks\n",
            encoding="utf-8",
        )
        self.models_file = self.base / "models.json"
        _write_models_json(self.models_file, {"local-vllm": {"baseUrl": "http://127.0.0.1:8000/v1"}})

    def _run_cli(self, mock_cfg: dict, *extra: str):
        env = _setup_http_mock_env(self.base, mock_cfg)
        return subprocess.run(
            [
                sys.executable,
                str(ANALYZE_BATCHES_PATH),
                "--dir",
                str(self.extract_dir),
                "--models-file",
                str(self.models_file),
                *extra,
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_analyzes_all_batches_and_strips_think_blocks(self):
        proc = self._run_cli({"mode": "ok", "models": ["deepseek-v4.1-flash"]}, "--concurrency", "2")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        summary = json.loads(proc.stdout)
        self.assertEqual(summary["status"], "completed")
        self.assertEqual(len(summary["succeeded"]), 2)
        self.assertEqual(summary["failed"], [])

        out1 = (self.extract_dir / "analysis/batch_1.md").read_text(encoding="utf-8")
        self.assertNotIn("<think>", out1)
        self.assertIn("Observed finding in batch_1.", out1)
        out2 = (self.extract_dir / "analysis/batch_2.md").read_text(encoding="utf-8")
        self.assertIn("Observed finding in batch_2.", out2)

    def test_unavailable_local_model_returns_exit_2_for_native_fallback(self):
        proc = self._run_cli({"mode": "refused"}, "--probe-timeout", "1")
        self.assertEqual(proc.returncode, 2)
        summary = json.loads(proc.stdout)
        self.assertEqual(summary["status"], "unavailable")
        self.assertEqual(summary["fallback"], "native")
        self.assertIn("Fall back to native Step 3", proc.stderr)

    def test_partial_batch_failure_and_empty_think_only_response_return_exit_3(self):
        proc = self._run_cli(
            {"mode": "ok", "models": ["deepseek-v4.1-flash"], "fail_chat_containing": ["batch_2.md"]},
            "--concurrency",
            "2",
        )
        self.assertEqual(proc.returncode, 3)
        summary = json.loads(proc.stdout)
        self.assertEqual(summary["status"], "partial")
        self.assertEqual(summary["fallback"], "native_for_failed_batches")
        self.assertEqual(len(summary["succeeded"]), 1)
        self.assertEqual(len(summary["failed"]), 1)
        self.assertTrue(summary["failed"][0]["batch"].endswith("batch_2.md"))
        self.assertTrue((self.extract_dir / "analysis/batch_1.md").is_file())
        self.assertFalse((self.extract_dir / "analysis/batch_2.md").exists())
        self.assertIn("batch_2.md", proc.stderr)

        proc2 = self._run_cli(
            {"mode": "ok", "models": ["deepseek-v4.1-flash"], "empty_think_containing": ["batch_2.md"]},
            "--concurrency",
            "2",
        )
        self.assertEqual(proc2.returncode, 3)
        summary2 = json.loads(proc2.stdout)
        self.assertEqual(len(summary2["failed"]), 1)
        self.assertIn("empty response", summary2["failed"][0]["error"])


class AuditHarnessExtractSessionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="audit-extract-test-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.pi_dir = self.base / "pi-sessions"
        self.agy_dir = self.base / "agy-brain"
        self.out_dir = self.base / "out"
        self.pi_dir.mkdir()
        self.agy_dir.mkdir()

    def _write_pi_session(self, name: str, session_id: str, user_messages: list[str]) -> None:
        session_file = self.pi_dir / "repo" / f"{name}.jsonl"
        session_file.parent.mkdir(parents=True, exist_ok=True)
        events = [
            {"type": "session", "id": session_id, "cwd": "/tmp/demo-repo"},
        ]
        for msg in user_messages:
            events.append(
                {
                    "type": "message",
                    "timestamp": "2099-01-01T00:00:00Z",
                    "message": {"role": "user", "content": msg},
                }
            )
            events.append(
                {
                    "type": "message",
                    "timestamp": "2099-01-01T00:00:05Z",
                    "message": {"role": "assistant", "model": "deepseek-v4.1-flash", "content": "done"},
                }
            )
        session_file.write_text(
            "\n".join(json.dumps(ev) for ev in events) + "\n",
            encoding="utf-8",
        )

    def test_filters_repository_worker_prefix_and_caps_batch_size(self):
        self._write_pi_session(
            "auto-repo-review",
            "auto1111-0000-0000-0000-000000000001",
            ["Repository: /tmp/demo-repo\nKind: verification review of abc..def"],
        )
        self._write_pi_session(
            "auto-review-heading",
            "auto2222-0000-0000-0000-000000000002",
            ["# Review target\n- Repository: /tmp/demo-repo"],
        )
        # Create 5 interactive sessions (~900 bytes each) and cap batches at 2 KiB.
        payload = "x" * 700
        for idx in range(5):
            self._write_pi_session(
                f"interactive-{idx}",
                f"user{idx:04d}-0000-0000-0000-00000000000{idx}",
                [f"interactive prompt {idx}: {payload}"],
            )

        proc = subprocess.run(
            [
                sys.executable,
                str(EXTRACT_SESSIONS_PATH),
                "--days",
                "14",
                "--batches",
                "1",
                "--max-batch-kb",
                "2",
                "--pi-dir",
                str(self.pi_dir),
                "--agy-dir",
                str(self.agy_dir),
                "--out",
                str(self.out_dir),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        stats = json.loads(proc.stdout)
        self.assertEqual(stats["automated_sessions_skipped"], 2)
        self.assertEqual(stats["interactive_sessions"], 5)
        self.assertGreaterEqual(len(stats["batches"]), 3)
        for batch in stats["batches"]:
            self.assertLessEqual(batch["bytes"], 2048)


if __name__ == "__main__":
    unittest.main()
