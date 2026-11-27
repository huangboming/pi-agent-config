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
        self.conversation_id = "12345678-abcd-ef01-2345-6789abcdef01"
        self.transcript = (self.home / ".gemini/antigravity-cli/brain" / self.conversation_id
                           / ".system_generated/logs/transcript.jsonl")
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
            capture_output=True, check=True, env={**os.environ, "HOME": str(self.home)},
        )
        self.assertEqual(proc.stderr, "")
        return proc.stdout.strip()

    def test_renders_measured_tps_and_cache_without_saving_content(self):
        self.finish_invocation()
        self.assertEqual(self.render(), "Gemini Pro │ CTX 24% │ CACHE 75.0% │ TPS 40.1 │ 5H -- │ 7D --")
        state = json.loads(self.state.read_text())
        self.assertEqual(set(state), {"usage", "tps"})
        self.assertNotIn("private", self.state.read_text())
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)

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

    def test_tps_requires_current_usage_to_match_the_measured_response(self):
        self.finish_invocation()
        for field in ("input_tokens", "output_tokens", "cache_read_input_tokens"):
            with self.subTest(field=field):
                self.assertIn("TPS --", self.render({**self.usage, field: self.usage[field] + 1}))
        self.assertIn("TPS --", self.render(conversation_id="87654321-abcd-ef01-2345-6789abcdef01"))

    def test_next_invocation_invalidates_tps_and_mismatched_post_is_ignored(self):
        self.finish_invocation()
        next_call = {**self.payload, "invocationNum": 4, "initialNumSteps": 11}
        self.record("pre", 120, next_call)
        self.assertIn("TPS --", self.render())
        self.record("post", 130)
        self.assertEqual(json.loads(self.state.read_text())["invocation"], 4)
        self.assertIn("TPS --", self.render())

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
                self.record("pre", 100)
                self.transcript.write_text(json.dumps({**self.response, **changes}) + "\n")
                self.record("post", end)
                self.assertNotIn("tps", json.loads(self.state.read_text()))
                self.assertIn("TPS --", self.render())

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

    def test_missing_or_corrupt_state_does_not_hide_other_metrics(self):
        for contents in (None, "{not json", "[]", ""):
            with self.subTest(contents=contents):
                if contents is not None:
                    self.state.write_text(contents)
                line = self.render()
                self.assertIn("TPS --", line)
                self.assertIn("CACHE 75.0%", line)
                self.assertIn("CTX 24%", line)

    def test_ignores_app_and_unsafe_conversation_paths(self):
        for changes in (
            {"conversationId": "../escape"},
            {"transcriptPath": str(self.home / ".gemini/antigravity/brain/transcript.jsonl")},
        ):
            self.record("pre", 100, {**self.payload, **changes})
            self.assertFalse(self.state.exists())
        self.assertIn("TPS --", self.render(conversation_id="../escape"))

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
