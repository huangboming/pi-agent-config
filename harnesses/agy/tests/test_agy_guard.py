"""Unit tests for harnesses/agy/hooks/guard.py and harnesses/agy/statusline.sh."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

AGY_ROOT = Path(__file__).resolve().parent.parent
GUARD_PATH = AGY_ROOT / "hooks/guard.py"
STATUSLINE_PATH = AGY_ROOT / "statusline.sh"

spec = importlib.util.spec_from_file_location("agy_guard", GUARD_PATH)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


class AgyGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="agy-guard-test-")
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve()
        self.home = base / "home"
        self.workspace = base / "workspace"
        self.other = base / "other-project"
        self.artifacts = base / "artifacts"
        for directory in (self.home, self.workspace, self.other, self.artifacts):
            directory.mkdir(parents=True)

    def payload(self, name, args):
        return {
            "workspacePaths": [str(self.workspace)],
            "artifactDirectoryPath": str(self.artifacts),
            "cwd": str(self.workspace),
            "toolCall": {"name": name, "args": args},
        }

    def test_denies_sensitive_paths_on_read_and_write(self):
        sensitive_paths = [
            str(self.home / ".ssh/id_ed25519"),
            str(self.home / ".aws/credentials"),
            str(self.home / ".config/agent-environment/credentials/vikunja-mcp"),
            str(self.home / ".gemini/config/mcp_config.json"),
            str(self.home / ".pi/agent/auth.json"),
            str(self.home / ".pi/agent/gpt-accounts.json"),
            str(self.workspace / ".env"),
            str(self.workspace / ".env.local"),
            str(self.workspace / "keys/id_rsa"),
        ]
        for target in sensitive_paths:
            for tool in ("read_file", "view_file", "write_file", "edit_file"):
                with self.subTest(tool=tool, target=target):
                    result = guard.evaluate(self.payload(tool, {"Path": target}), home=self.home)
                    self.assertEqual(result["decision"], "deny")

    def test_allows_env_examples_and_public_keys(self):
        for target in (
            str(self.workspace / ".env.example"),
            str(self.workspace / ".env.sample"),
            str(self.workspace / "id_ed25519.pub"),
        ):
            with self.subTest(target=target):
                result = guard.evaluate(self.payload("write_file", {"Path": target}), home=self.home)
                self.assertEqual(result["decision"], "allow")

    def test_allows_cross_workspace_reads_but_force_asks_writes(self):
        other_file = str(self.other / "README.md")
        for tool in ("read_file", "view_file"):
            result = guard.evaluate(self.payload(tool, {"Path": other_file}), home=self.home)
            self.assertEqual(result["decision"], "allow")
        for tool, arg_key in (
            ("write_file", "Path"),
            ("edit_file", "Path"),
            ("write_to_file", "TargetFile"),
            ("replace_file_content", "TargetFile"),
        ):
            with self.subTest(tool=tool):
                result = guard.evaluate(self.payload(tool, {arg_key: other_file}), home=self.home)
                self.assertEqual(result["decision"], "force_ask")

    def test_allows_writes_in_workspace_and_artifacts(self):
        for target in (str(self.workspace / "src/app.py"), str(self.artifacts / "plan.md"), "relative.py"):
            with self.subTest(target=target):
                result = guard.evaluate(self.payload("write_file", {"Path": target}), home=self.home)
                self.assertEqual(result["decision"], "allow")

    def test_symlink_into_sensitive_dir_is_denied(self):
        ssh_dir = self.home / ".ssh"
        ssh_dir.mkdir()
        secret = ssh_dir / "config"
        secret.write_text("Host *")
        link = self.workspace / "innocent.txt"
        link.symlink_to(secret)
        result = guard.evaluate(self.payload("read_file", {"Path": str(link)}), home=self.home)
        self.assertEqual(result["decision"], "deny")

    def test_command_rules(self):
        cases = [
            ("security find-generic-password -s vikunja-mcp -w", "deny"),
            ("security -w find-internet-password -s example", "deny"),
            ("rg 'security find-generic-password -w' scripts/", "allow"),
            ("rm -rf /", "deny"),
            ("rm -fr ~", "deny"),
            ("rm -r -f $HOME/", "deny"),
            ("rm -rf /tmp/build-cache", "allow"),
            ("git push --force origin main", "deny"),
            ("git push origin master -f", "deny"),
            ("git push --force-with-lease origin feat/x", "force_ask"),
            ("git -C ../other push origin feat/x", "force_ask"),
            ("git --git-dir=/tmp/repo/.git reset --hard HEAD", "force_ask"),
            ("git status -sb", "allow"),
            ("git diff --check", "allow"),
        ]
        for command, expected in cases:
            with self.subTest(command=command):
                result = guard.evaluate(self.payload("run_command", {"CommandLine": command}), home=self.home)
                self.assertEqual(result["decision"], expected)

    def test_cli_fails_closed_on_invalid_json(self):
        proc = subprocess.run(
            ["python3", str(GUARD_PATH)],
            input="{not json",
            text=True,
            capture_output=True,
            check=True,
        )
        output = json.loads(proc.stdout)
        self.assertEqual(output["decision"], "deny")


class AgyStatuslineTests(unittest.TestCase):
    def run_statusline(self, payload):
        if not shutil.which("jq"):
            self.skipTest("jq is required for statusline tests")
        proc = subprocess.run(
            ["bash", str(STATUSLINE_PATH)],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            check=True,
        )
        return proc.stdout.strip()

    def test_renders_model_context_and_quotas(self):
        line = self.run_statusline({
            "model": {"display_name": "Gemini Pro"},
            "context_window": {"used_percentage": 23.6},
            "quota": {
                "gemini-5h": {"remaining_fraction": 0.804, "reset_in_seconds": 3900},
                "gemini-weekly": {"remaining_fraction": 0.954, "reset_in_seconds": 90000},
            },
            "terminal_width": 120,
        })
        self.assertEqual(line, "Gemini Pro │ CTX 23.6% │ CACHE -- │ TPS -- │ 5H 80% ↻ 1h 5m │ 7D 95% ↻ 1d 1h")

    def test_handles_missing_context_and_narrow_width(self):
        line = self.run_statusline({
            "model": {"display_name": "Very Long Model Name"},
            "quota": {
                "gemini-5h": {"remaining_fraction": 0.5},
                "gemini-weekly": {"remaining_fraction": 0.75},
            },
            "terminal_width": 28,
        })
        self.assertLessEqual(len(line), 28)
        self.assertIn("5H 50%", line)


if __name__ == "__main__":
    unittest.main()
