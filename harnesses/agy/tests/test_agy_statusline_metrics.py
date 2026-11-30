"""Invocation timing and statusline rendering with an isolated native CLI HOME."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

AGY_ROOT = Path(__file__).resolve().parent.parent
HOOK = AGY_ROOT / "hooks/statusline_metrics.py"
STATUSLINE = AGY_ROOT / "statusline.sh"
spec = importlib.util.spec_from_file_location("statusline_metrics", HOOK)
metrics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(metrics)


class AgyStatuslineMetricsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="agy-statusline-test-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        self.env = {
            **os.environ, "HOME": str(self.home),
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        }
        self.conversation_id = "12345678-abcd-ef01-2345-6789abcdef01"
        self.transcript = (self.home / ".gemini/antigravity-cli/brain" / self.conversation_id
                           / ".system_generated/logs/transcript_full.jsonl")
        self.transcript.parent.mkdir(parents=True)
        self.state = self.transcript.with_name("statusline-metrics.json")
        self.payload = {
            "conversationId": self.conversation_id,
            "transcriptPath": str(self.transcript),
            "invocationNum": 3,
            "initialNumSteps": 10,
        }
        self.response = {
            "type": "PLANNER_RESPONSE", "status": "DONE", "step_index": 10,
            "input_tokens": 100, "cache_read_tokens": 300, "output_tokens": 401,
            "thinking": "private thinking", "content": "private response",
        }
        self.usage = {
            "input_tokens": 100, "cache_read_input_tokens": 300,
            "cache_creation_input_tokens": 0, "output_tokens": 401,
        }

    def record(self, event, now, payload=None):
        metrics.record(self.payload if payload is None else payload, event, home=self.home, now=now)

    def finish_invocation(self):
        self.record("pre", 100)
        self.transcript.write_text(json.dumps(self.response) + "\n")
        self.record("post", 110)

    def render(self, usage=None, width=120, **extra):
        if not shutil.which("jq"):
            self.skipTest("jq is required for statusline tests")
        payload = {
            "conversation_id": self.conversation_id,
            "model": {"display_name": "Gemini Pro"},
            "context_window": {"used_percentage": 24, "current_usage": self.usage if usage is None else usage},
            "terminal_width": width,
            **extra,
        }
        proc = subprocess.run(
            ["bash", str(STATUSLINE)], input=json.dumps(payload), text=True,
            capture_output=True, check=True, env=self.env, cwd=self.home,
        )
        self.assertEqual(proc.stderr, "")
        return proc.stdout.strip()

    def git(self, directory, *args):
        if not shutil.which("git"):
            self.skipTest("git is required for branch tests")
        subprocess.run(
            ["git", "-C", str(directory), *args], check=True,
            capture_output=True, text=True, env=self.env,
        )

    def test_project_uses_current_directory_then_startup_directory(self):
        project = self.home / "workspace project"
        project.mkdir()
        startup = self.home / "startup"
        startup.mkdir()
        baseline = self.render()
        for extra, name in (
            ({"workspace": {"current_dir": str(project) + "/"}, "cwd": str(startup)}, "workspace project"),
            ({"workspace": {"current_dir": None}, "cwd": str(startup)}, "startup"),
            ({"cwd": str(startup)}, "startup"),
            ({"cwd": "/"}, "/"),
        ):
            with self.subTest(extra=extra):
                self.assertEqual(self.render(**extra), name + " │ " + baseline)
        unusual = self.home / "line\nbreak\tproject"
        unusual.mkdir()
        self.assertEqual(self.render(cwd=str(unusual)), "line break project │ " + baseline)

    def test_branch_follows_workspace_checkout_and_handles_detached_head(self):
        project = self.home / "project"
        project.mkdir()
        self.git(project, "init", "-b", "main")
        baseline = self.render()
        extra = {"workspace": {"current_dir": str(project)}, "cwd": str(self.home)}
        self.assertEqual(self.render(**extra), "project(main) │ " + baseline)
        self.git(
            project, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-m", "Initial",
        )
        self.git(project, "checkout", "-b", "feature/statusline")
        self.assertEqual(self.render(**extra), "project(feature/statusline) │ " + baseline)
        self.git(project, "checkout", "--detach")
        self.assertEqual(self.render(**extra), "project │ " + baseline)
        worktree = self.home / "linked-worktree"
        self.git(project, "worktree", "add", "-b", "worktree-branch", str(worktree))
        self.assertEqual(self.render(cwd=str(worktree)), "linked-worktree(worktree-branch) │ " + baseline)

    def test_project_is_hidden_before_model_or_metrics(self):
        self.finish_invocation()
        project = self.home / "project"
        project.mkdir()
        baseline = self.render()
        full = "project │ " + baseline
        self.assertEqual(self.render(width=len(full), cwd=str(project)), full)
        for width in (1, 15, 28, 45, 60, len(baseline), len(full) - 1):
            with self.subTest(width=width):
                self.assertEqual(self.render(width=width, cwd=str(project)), self.render(width=width))

    def test_renders_native_transcripts_without_saving_content(self):
        for name in ("transcript_full.jsonl", "transcript.jsonl"):
            with self.subTest(name=name):
                self.transcript = self.transcript.with_name(name)
                self.payload["transcriptPath"] = str(self.transcript)
                self.finish_invocation()
                self.assertEqual(self.render(), "Gemini Pro │ CTX 24.0% │ CACHE 75.0% │ TPS 40.1 │ 5H -- │ 7D --")
                self.assertEqual(json.loads(self.state.read_text()), {"tps": 40.1})
                self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)

    def test_context_percentage_uses_one_decimal(self):
        for context, expected in (
            ({"used_percentage": 23.64}, "CTX 23.6%"),
            ({"used_percentage": 23.65}, "CTX 23.7%"),
            ({"used_percentage": 24}, "CTX 24.0%"),
            ({"used_percentage": -1}, "CTX 0.0%"),
            ({"used_percentage": 101}, "CTX 100.0%"),
            ({"total_input_tokens": 237, "context_window_size": 1000}, "CTX 23.7%"),
            ({"total_input_tokens": 240, "context_window_size": 1000}, "CTX 24.0%"),
            ({"total_input_tokens": 240, "context_window_size": 0}, "CTX --"),
        ):
            with self.subTest(context=context):
                self.assertIn(expected, self.render(context_window=context))

    def test_cache_denominator_includes_creation_and_read_tokens(self):
        cases = [
            ({"cache_creation_input_tokens": 100}, "CACHE 60.0%"),
            ({"cache_creation_input_tokens": 1}, "CACHE 74.8%"),
            ({"input_tokens": 16, "cache_read_input_tokens": 1}, "CACHE 5.9%"),
            ({"input_tokens": 1, "cache_read_input_tokens": 999}, "CACHE 99.9%"),
            ({"input_tokens": 399, "cache_read_input_tokens": 1}, "CACHE 0.3%"),
            ({"cache_read_input_tokens": 0}, "CACHE 0.0%"),
            ({"input_tokens": 0}, "CACHE 100.0%"),
            ({"input_tokens": 0, "cache_read_input_tokens": 0}, "CACHE --"),
            ({"cache_read_input_tokens": None}, "CACHE --"),
            ({"input_tokens": -1}, "CACHE --"),
        ]
        for changes, expected in cases:
            with self.subTest(changes=changes):
                self.assertIn(expected, self.render({**self.usage, **changes}))
        no_creation = {key: value for key, value in self.usage.items() if key != "cache_creation_input_tokens"}
        self.assertIn("CACHE 75.0%", self.render(no_creation))

    def test_tps_is_independent_of_live_usage_but_stays_with_its_session(self):
        self.finish_invocation()
        changed_usage = {key: value + 1 for key, value in self.usage.items()}
        self.assertIn("TPS 40.1", self.render(changed_usage))
        self.assertIn("TPS 40.1", self.render(context_window={}))
        self.assertIn("TPS --", self.render(conversation_id="87654321-abcd-ef01-2345-6789abcdef01"))

    def test_tps_survives_tools_and_generation_until_matching_completion(self):
        self.finish_invocation()
        self.assertIn("TPS 40.1", self.render(agent_state="tool_use"))
        next_call = {**self.payload, "invocationNum": 4, "initialNumSteps": 11}
        self.record("pre", 120, next_call)
        self.assertIn("TPS 40.1", self.render(agent_state="working"))
        self.record("post", 130)
        self.assertEqual(json.loads(self.state.read_text())["invocation"], 4)
        self.assertIn("TPS 40.1", self.render(agent_state="working"))
        self.transcript.write_text(json.dumps({**self.response, "step_index": 11, "output_tokens": 202}) + "\n")
        self.record("post", 130, next_call)
        self.assertIn("TPS 20.2", self.render(agent_state="idle"))

    def test_unusable_response_or_duration_cannot_produce_tps(self):
        cases = [
            ({"step_index": 9}, 110),
            ({"status": "ERROR"}, 110),
            ({"output_tokens": 0}, 110),
            ({"output_tokens": True}, 110),
            ({"output_tokens": None}, 110),
            ({}, 100),
            ({}, 99),
        ]
        for changes, end in cases:
            with self.subTest(changes=changes, end=end):
                self.finish_invocation()
                self.record("pre", 100)
                self.transcript.write_text(json.dumps({**self.response, **changes}) + "\n")
                self.record("post", end)
                self.assertNotIn("tps", json.loads(self.state.read_text()))
                self.assertIn("TPS --", self.render())

    def test_unreadable_transcript_clears_previous_tps(self):
        self.finish_invocation()
        self.record("pre", 120)
        self.transcript.unlink()
        self.record("post", 130)
        self.assertIn("TPS --", self.render())

    def test_missing_or_corrupt_state_recovers_without_hiding_other_metrics(self):
        for contents in (None, "{not json", "[]", ""):
            with self.subTest(contents=contents):
                if contents is None:
                    self.state.unlink(missing_ok=True)
                else:
                    self.state.write_text(contents)
                line = self.render()
                self.assertIn("TPS --", line)
                self.assertIn("CACHE 75.0%", line)
                self.assertIn("CTX 24.0%", line)
                self.finish_invocation()
                self.assertIn("TPS 40.1", self.render())

    def test_skips_unrelated_steps_and_incomplete_jsonl_lines(self):
        self.record("pre", 100)
        self.transcript.write_text(
            json.dumps({**self.response, "step_index": 9, "output_tokens": 999}) + "\n"
            + json.dumps(self.response) + "\n"
            + json.dumps({"type": "GENERIC", "step_index": 11, "status": "DONE"}) + "\n"
            + '{"type":'
        )
        self.record("post", 110)
        self.assertIn("TPS 40.1", self.render())

    def test_ignores_app_and_unsafe_conversation_paths(self):
        for changes in (
            {"conversationId": "../escape"},
            {"transcriptPath": str(self.home / ".gemini/antigravity/brain/transcript_full.jsonl")},
            {"transcriptPath": str(self.transcript.with_name("unrelated.jsonl"))},
            {"transcriptPath": str(self.transcript.parent / "../logs/transcript_full.jsonl")},
            {"transcriptPath": None},
        ):
            self.record("pre", 100, {**self.payload, **changes})
            self.assertFalse(self.state.exists())
        self.assertIn("TPS --", self.render(conversation_id="../escape"))

    def test_registered_invocation_commands_collect_renderable_tps(self):
        hooks = json.loads((AGY_ROOT / "settings/hooks.json").read_text())["agent-environment-statusline"]
        hook_path = self.home / ".gemini/config/hooks/statusline_metrics.py"
        hook_path.parent.mkdir(parents=True)
        hook_path.symlink_to(HOOK)
        for event in ("PreInvocation", "PostInvocation"):
            if event == "PostInvocation":
                self.transcript.write_text(json.dumps(self.response) + "\n")
            handler, = hooks[event]
            proc = subprocess.run(
                ["sh", "-c", handler["command"]], input=json.dumps(self.payload),
                text=True, capture_output=True, check=True, timeout=handler["timeout"],
                env=self.env, cwd=self.home,
            )
            self.assertEqual(json.loads(proc.stdout), {})
            self.assertEqual(proc.stderr, "")
            if event == "PreInvocation":
                self.assertEqual(json.loads(self.state.read_text())["invocation"], self.payload["invocationNum"])
                self.assertIn("TPS --", self.render())
        state = json.loads(self.state.read_text())
        self.assertGreater(state["tps"], 0)
        self.assertNotIn("TPS --", self.render())

    def test_hook_cli_errors_are_nonblocking(self):
        for payload in ("{not json", "null", "{}", json.dumps(self.payload)):
            with self.subTest(payload=payload):
                proc = subprocess.run(
                    [str(HOOK), "post"], input=payload, text=True, capture_output=True,
                    check=True, env={**os.environ, "HOME": str(self.home)},
                )
                self.assertEqual(json.loads(proc.stdout), {})
                self.assertEqual(proc.stderr, "")

    def test_layout_remains_within_terminal_width(self):
        self.finish_invocation()
        for width in (1, 15, 28, 45, 60, 80, 100, 120):
            with self.subTest(width=width):
                line = self.render(width=width, quota={
                    "gemini-5h": {"remaining_fraction": 0.8, "reset_in_seconds": 3900},
                    "gemini-weekly": {"remaining_fraction": 0.95, "reset_in_seconds": 90000},
                })
                self.assertLessEqual(len(line), width)
                if width >= 80:
                    self.assertIn("CACHE 75.0%", line)
                    self.assertIn("TPS 40.1", line)


if __name__ == "__main__":
    unittest.main()
