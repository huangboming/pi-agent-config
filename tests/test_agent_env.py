"""Behavior checks use a temporary checkout, HOME, and fake native executables."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("agent_env", ROOT / "scripts/agent_env.py")
env = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = env
spec.loader.exec_module(env)

STUB = r'''
import hashlib, json, os, pathlib, sys
home = pathlib.Path(os.environ["HOME"])
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
with (home / "calls").open("a") as log:
    log.write(json.dumps([name, *args]) + "\n")
if name == "pi" and args and args[0] == "list":
    settings = home / ".pi/agent/settings.json"
    data = json.loads(settings.read_text()) if settings.exists() else {}
    print("User packages:")
    for item in data.get("packages", []):
        source = item["source"] if isinstance(item, dict) else item
        if source.startswith("/"):
            # Real pi prints user-scope local sources relative to the agent directory.
            display = os.path.relpath(source, home / ".pi/agent")
            location = pathlib.Path(source)
        elif source.startswith("."):
            display = source
            location = (home / ".pi/agent" / source).resolve()
        else:
            display = source
            location = home / "package-cache" / hashlib.sha256(source.encode()).hexdigest()
        print("  " + display + (" (filtered)" if isinstance(item, dict) else ""))
        if location.exists(): print("    " + str(location))
elif name == "pi" and args and args[0] == "install":
    source = args[1]
    if os.environ.get("FAIL_PACKAGE") == source: sys.exit(7)
    location = home / "package-cache" / hashlib.sha256(source.encode()).hexdigest()
    location.mkdir(parents=True, exist_ok=True)
    settings = home / ".pi/agent/settings.json"
    data = json.loads(settings.read_text()) if settings.exists() else {}
    items = data.setdefault("packages", [])
    if source not in [p.get("source") if isinstance(p, dict) else p for p in items]: items.append(source)
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps(data))
else:
    print("1.0.0")
'''


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="agent-env-test-")
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name).resolve()
        self.root = base / "checkout with spaces"
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns(".git", ".agents", "__pycache__", "node_modules"))
        self.home = base / "home with spaces"
        self.bin = base / "bin"
        self.home.mkdir()
        self.bin.mkdir()
        for name in (
            "pi",
            "agy",
            "tmux",
            "jq",
            "brew",
            "pnpm",
            "lazygit",
            "delta",
            "difit",
            "winc",
            "curl-impersonate",
            "fresh",
            "gitleaks",
            "osv-scanner",
            "semgrep",
            "govulncheck",
            "cargo-audit",
        ):
            path = self.bin / name
            path.write_text(f"#!{sys.executable}\n" + STUB)
            path.chmod(0o755)
        self.environment = dict(os.environ, HOME=str(self.home), PATH=str(self.bin) + os.pathsep + os.environ["PATH"])
        self.environment.pop("PI_CODING_AGENT_DIR", None)
        self.environment.pop("PI_MANAGED_INSTALL_ROOT", None)
        self.patch = patch.dict(os.environ, self.environment, clear=True)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.addCleanup(setattr, env, "ROOT", ROOT)
        env.ROOT = self.root
        self.write_credential()

    def write_credential(self, name="vikunja-mcp", value="test-only-secret", *, dir_mode=0o700, file_mode=0o600):
        directory = self.home / env.CREDENTIAL_DIR
        directory.mkdir(parents=True, exist_ok=True)
        directory.chmod(dir_mode)
        path = directory / name
        path.write_text(value + "\n" if value else "", encoding="utf-8")
        path.chmod(file_mode)
        return path

    def write(self, relative, value):
        path = self.home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))
        return path

    def read(self, relative):
        return json.loads((self.home / relative).read_text())

    def source_json(self, relative):
        return json.loads((self.root / relative).read_text())

    def calls(self):
        path = self.home / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def run_setup(self, *args, expected=0):
        output = io.StringIO()
        with patch("platform.system", return_value="Darwin"), patch("sys.stdin.isatty", return_value=False), contextlib.redirect_stdout(output):
            try:
                result = env.main(list(args))
            except env.EnvError as error:
                if expected != "error":
                    self.fail(f"Unexpected error: {error}")
                return str(error), output.getvalue()
        self.assertEqual(result, expected, output.getvalue())
        return output.getvalue()

    def selected(self, harness, **changes):
        path = self.root / "harnesses" / harness / "resources.json"
        data = json.loads(path.read_text())
        data.update(changes)
        path.write_text(json.dumps(data))

    def test_preview_is_read_only_and_does_not_retrieve_secrets(self):
        cred_path = self.home / env.CREDENTIAL_DIR / "vikunja-mcp"
        # Invalid UTF-8 bytes would raise if preview/check opened and decoded the secret file.
        cred_path.write_bytes(b"\xff\xfe")
        cred_path.chmod(0o600)
        output = self.run_setup("--check", expected=1)
        self.assertIn("INSTALL Pi package", output)
        self.assertFalse((self.home / env.STATE_PATH).exists())
        self.assertFalse((self.home / ".pi").exists())
        self.assertFalse(any(call[1:2] == ["install"] for call in self.calls()))
        error, _ = self.run_setup("--harness", "agy", "--yes", expected="error")
        self.assertIn("Invalid UTF-8 credential", error)
        self.write_credential()
        self.assertNotIn("test-only-secret", self.run_setup("--check", expected=1))

    def test_package_detection_uses_resolved_local_paths(self):
        self.run_setup("--harness", "pi", "--yes")
        installs = [call for call in self.calls() if call[0] == "pi" and call[1:2] == ["install"]]
        self.assertIn(["pi", "install", str(self.root / "harnesses/pi"), "--no-approve"], installs)
        output = self.run_setup("--harness", "pi", "--check")
        self.assertNotIn("INSTALL Pi package", output)
        self.assertEqual(len([call for call in self.calls() if call[0] == "pi" and call[1:2] == ["install"]]), len(installs))

    def test_apply_prompts_before_changes_and_cancel_is_read_only(self):
        self.run_setup("--harness", "agy", "--yes")
        settings = self.read(".gemini/antigravity-cli/settings.json")
        settings["statusLine"]["enabled"] = False
        self.write(".gemini/antigravity-cli/settings.json", settings)
        error, output = self.run_setup("--harness", "agy", expected="error")
        self.assertIn("Apply the listed configuration changes?", error)
        self.assertIn("UPDATE .gemini/antigravity-cli/settings.json", output)
        self.assertFalse(self.read(".gemini/antigravity-cli/settings.json")["statusLine"]["enabled"])
        interactive_output = io.StringIO()
        with patch("platform.system", return_value="Darwin"), \
             patch("sys.stdin.isatty", return_value=True), \
             patch("builtins.input", return_value="n") as prompt, \
             contextlib.redirect_stdout(interactive_output):
            with self.assertRaisesRegex(env.EnvError, "Cancelled"):
                env.main(["--harness", "agy"])
        prompt.assert_called_once()
        self.assertIn("UPDATE .gemini/antigravity-cli/settings.json", interactive_output.getvalue())
        self.assertFalse(self.read(".gemini/antigravity-cli/settings.json")["statusLine"]["enabled"])
        # Idempotent re-run without visible changes does not prompt.
        self.run_setup("--harness", "agy", "--yes")
        self.run_setup("--harness", "agy")

    def test_fresh_restore_native_outputs_and_idempotence(self):
        self.run_setup("--yes")
        pi_settings_decl = self.source_json("harnesses/pi/settings/settings.json")
        pi_res = self.source_json("harnesses/pi/resources.json")
        agy_res = self.source_json("harnesses/agy/resources.json")
        pi_mcp_policy = self.source_json("harnesses/pi/settings/mcp.json")["vikunja"]
        agy_mcp_policy = self.source_json("harnesses/agy/settings/mcp.json")["vikunja"]
        shared_vikunja = self.source_json("shared/mcp/vikunja.json")
        pi = self.read(".pi/agent/settings.json")
        self.assertEqual(pi["defaultModel"], pi_settings_decl["defaultModel"])
        self.assertEqual(pi["packages"], pi_settings_decl["packages"] + [str(self.root / "harnesses/pi")])
        self.assertEqual(pi["skills"], [str(self.root / "shared/skills" / name) for name in pi_res["skills"]])
        self.assertFalse((self.home / ".pi/agent/skills").exists())
        agy_skills = self.read(".gemini/config/skills.json")["entries"]
        expected_agy_skills = (
            [{"path": str(p.parent)} for p in sorted((self.root / "harnesses/agy/skills").glob("*/SKILL.md"))]
            + [{"path": str(self.root / "shared/skills" / name)} for name in agy_res["skills"]]
        )
        self.assertEqual(agy_skills, expected_agy_skills)
        pi_parts = [(self.root / "shared/instructions" / f"{n}.md").read_text().strip() for n in pi_res["instructions"]]
        if (self.root / "harnesses/pi/instructions.md").exists():
            pi_parts.append((self.root / "harnesses/pi/instructions.md").read_text().strip())
        self.assertEqual((self.home / ".pi/agent/APPEND_SYSTEM.md").read_text(),
                         "\n\n".join(p for p in pi_parts if p) + "\n")
        agy_parts = [(self.root / "shared/instructions" / f"{n}.md").read_text().strip() for n in agy_res["instructions"]]
        if (self.root / "harnesses/agy/instructions.md").exists():
            agy_parts.append((self.root / "harnesses/agy/instructions.md").read_text().strip())
        self.assertEqual((self.home / ".gemini/config/rules/agent-environment.md").read_text(),
                         "---\ntrigger: always_on\n---\n\n" + "\n\n".join(p for p in agy_parts if p) + "\n")
        pi_mcp = self.read(".pi/agent/mcp.json")["mcpServers"]["vikunja"]
        for key, value in pi_mcp_policy.items():
            self.assertEqual(pi_mcp[key], value)
        self.assertIn(f"$HOME/{env.CREDENTIAL_DIR}/vikunja-mcp", pi_mcp["headers"]["Authorization"])
        self.assertNotIn("test-only-secret", pi_mcp["headers"]["Authorization"])
        agy_mcp = self.read(".gemini/config/mcp_config.json")["mcpServers"]["vikunja"]
        self.assertEqual(agy_mcp["headers"]["Authorization"], "Bearer test-only-secret")
        for key, value in agy_mcp_policy.items():
            self.assertEqual(agy_mcp[key], value)
        self.assertEqual(agy_mcp["url"], shared_vikunja["url"])
        self.assertNotIn("serverUrl", agy_mcp)
        state = (self.home / env.STATE_PATH).read_text()
        self.assertNotIn("test-only-secret", state)
        self.assertNotIn("Bearer", state)
        self.assertEqual((self.home / ".gemini/config/mcp_config.json").stat().st_mode & 0o777, 0o600)
        installed = len([c for c in self.calls() if c[0:2] == ["pi", "install"]])
        before = {str(p): p.stat().st_mtime_ns for p in self.home.rglob("*") if p.is_file() and not p.is_symlink()}
        self.run_setup("--yes")
        self.assertEqual(len([c for c in self.calls() if c[0:2] == ["pi", "install"]]), installed)
        # Configuration is not rewritten when unchanged.
        for path, modified in before.items():
            if path.endswith(("settings.json", "mcp.json", "mcp_config.json", "APPEND_SYSTEM.md")):
                self.assertEqual(Path(path).stat().st_mtime_ns, modified)
        output = self.run_setup("--check")
        self.assertIn("Configuration ready", output)
        self.assertIn("NOT verified", output)
        self.assertFalse(any(c[1:2] == ["update"] for c in self.calls()))

    def test_empty_runtime_configuration_is_initialized(self):
        targets = (".pi/agent/mcp.json", ".gemini/config/mcp_config.json",
                   ".gemini/config/skills.json", ".gemini/antigravity-cli/settings.json")
        for content in ("", " \n\t", "\ufeff\n"):
            with self.subTest(content=repr(content)):
                for relative in targets:
                    path = self.home / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(content)
                self.run_setup("--check", expected=1)
                for relative in targets:
                    self.assertEqual((self.home / relative).read_text(), content)
                self.run_setup("--yes")
                for relative in targets[:2]:
                    self.assertIn("vikunja", self.read(relative)["mcpServers"])
                self.assertTrue(self.read(targets[-1])["statusLine"]["enabled"])
                self.run_setup("--check")

    def test_empty_source_or_management_state_remains_an_error(self):
        source = self.root / "shared/mcp/vikunja.json"
        original = source.read_text()
        source.write_text("")
        error, _ = self.run_setup("--yes", expected="error")
        self.assertIn("line 1, column 1", error)
        self.assertFalse((self.home / ".pi").exists())
        source.write_text(original)
        state = self.home / env.STATE_PATH
        state.parent.mkdir(parents=True)
        state.write_text("")
        self.run_setup("--yes", expected="error")
        self.assertEqual(state.read_text(), "")
        self.assertFalse((self.home / ".pi").exists())

    def test_malformed_runtime_json_still_fails_without_exposing_values(self):
        path = self.home / ".gemini/config/mcp_config.json"
        path.parent.mkdir(parents=True)
        malformed = '{"headers": "private-test-value",\n invalid}'
        path.write_text(malformed)
        error, output = self.run_setup("--harness", "agy", "--yes", expected="error")
        self.assertIn("line 2, column", error)
        self.assertNotIn("private-test-value", error + output)
        self.assertEqual(path.read_text(), malformed)
        self.assertFalse((self.home / env.STATE_PATH).exists())

    def test_first_takeover_is_separate_from_installation_approval(self):
        path = self.write(".pi/agent/settings.json", {"defaultModel": "local", "secret": "preserve"})
        error, _ = self.run_setup("--harness", "pi", "--yes", expected="error")
        self.assertIn("Take over", error)
        self.assertEqual(json.loads(path.read_text())["defaultModel"], "local")
        self.assertFalse((self.home / env.STATE_PATH).exists())
        self.assertFalse(any(c[1:2] == ["install"] for c in self.calls()))
        self.run_setup("--harness", "pi", "--yes", "--take-over")
        self.assertEqual(self.read(".pi/agent/settings.json")["secret"], "preserve")

    def test_deep_merge_arrays_jsonc_and_unmanaged_content(self):
        self.write(".pi/agent/settings.json", {
            "terminal": {"showTerminalProgress": False, "showImages": False},
            "enabledModels": ["local/model"], "packages": [{"source": "npm:unmanaged", "skills": []}],
            "skills": ["~/personal-skills"], "quietStartup": True, "local": {"keep": True},
        })
        self.write(".pi/agent/keybindings.json", {"other.action": "ctrl+x"})
        path = self.home / ".config/cortexkit/magic-context.jsonc"
        path.parent.mkdir(parents=True)
        path.write_text('{ // local\n "credential": "keep://secret", "sidekick": {}, "historian": {"omp": {"model": "keep",},}, }')
        self.run_setup("--harness", "pi", "--take-over", "--yes")
        pi_settings_decl = self.source_json("harnesses/pi/settings/settings.json")
        data = self.read(".pi/agent/settings.json")
        self.assertFalse(data["terminal"]["showImages"])
        self.assertEqual(data["terminal"]["showTerminalProgress"], pi_settings_decl["terminal"]["showTerminalProgress"])
        self.assertEqual(data["enabledModels"], pi_settings_decl["enabledModels"])
        self.assertIn({"source": "npm:unmanaged", "skills": []}, data["packages"])
        self.assertIn("~/personal-skills", data["skills"])
        self.assertNotIn("quietStartup", data)
        magic = self.read(".config/cortexkit/magic-context.jsonc")
        self.assertEqual(magic["credential"], "keep://secret")
        self.assertIn("omp", magic["historian"])
        self.assertNotIn("sidekick", magic)
        self.assertEqual(self.read(".pi/agent/keybindings.json")["other.action"], "ctrl+x")

    def test_managed_drift_is_overwritten_and_new_fields_need_takeover(self):
        self.run_setup("--harness", "pi", "--yes")
        data = self.read(".pi/agent/settings.json")
        data["defaultModel"] = "changed locally"
        data["terminal"]["newSetting"] = "local"
        self.write(".pi/agent/settings.json", data)
        expected_model = self.source_json("harnesses/pi/settings/settings.json")["defaultModel"]
        self.run_setup("--harness", "pi", "--yes")
        self.assertEqual(self.read(".pi/agent/settings.json")["defaultModel"], expected_model)
        path = self.root / "harnesses/pi/settings/settings.json"
        managed = json.loads(path.read_text())
        managed["terminal"]["newSetting"] = "repository"
        path.write_text(json.dumps(managed))
        error, _ = self.run_setup("--harness", "pi", "--yes", expected="error")
        self.assertIn("Take over", error)

    def test_remove_selections_retracts_only_previously_managed_items(self):
        self.run_setup("--yes")
        for harness in ("pi", "agy"):
            self.selected(harness, skills=[], mcp=[], instructions=[])
        pi = self.read(".pi/agent/settings.json")
        pi["skills"].append("~/unmanaged")
        self.write(".pi/agent/settings.json", pi)
        mcp = self.read(".pi/agent/mcp.json")
        mcp["mcpServers"]["unmanaged"] = {"command": "keep"}
        self.write(".pi/agent/mcp.json", mcp)
        self.run_setup("--yes")
        self.assertEqual(self.read(".pi/agent/settings.json")["skills"], ["~/unmanaged"])
        self.assertEqual(self.read(".pi/agent/mcp.json")["mcpServers"], {"unmanaged": {"command": "keep"}})
        self.assertEqual(self.read(".gemini/config/skills.json")["entries"], [])
        self.assertEqual((self.home / ".pi/agent/APPEND_SYSTEM.md").read_text(),
                         (self.root / "harnesses/pi/instructions.md").read_text().strip() + "\n")
        (self.root / "harnesses/pi/instructions.md").unlink()
        (self.root / "harnesses/agy/instructions.md").unlink(missing_ok=True)
        self.run_setup("--yes")
        self.assertFalse((self.home / ".pi/agent/APPEND_SYSTEM.md").exists())
        self.assertFalse((self.home / ".gemini/config/rules/agent-environment.md").exists())
        self.assertTrue((self.root / "shared/skills/commit/SKILL.md").exists())
        self.assertTrue((self.home / "package-cache").exists())

    def test_removed_managed_field_preserves_unmanaged_siblings(self):
        self.run_setup("--harness", "pi", "--yes")
        data = self.read(".pi/agent/settings.json")
        data["terminal"]["unmanaged"] = 1
        self.write(".pi/agent/settings.json", data)
        path = self.root / "harnesses/pi/settings/settings.json"
        managed = json.loads(path.read_text())
        del managed["terminal"]
        path.write_text(json.dumps(managed))
        self.run_setup("--harness", "pi", "--yes")
        self.assertEqual(self.read(".pi/agent/settings.json")["terminal"], {"unmanaged": 1})

    def test_harness_selection_is_independent(self):
        self.selected("agy", skills=["missing"])
        self.run_setup("--harness", "pi", "--yes")
        self.assertFalse((self.home / ".gemini").exists())
        self.assertEqual(set(self.read(env.STATE_PATH)["harnesses"]), {"pi"})
        self.run_setup("--harness", "agy", "--yes", expected="error")
        self.assertEqual(set(self.read(env.STATE_PATH)["harnesses"]), {"pi"})

    def test_missing_or_unsafe_credentials_disable_only_that_service_and_recover(self):
        cred = self.home / env.CREDENTIAL_DIR / "vikunja-mcp"
        cred.unlink()
        output = self.run_setup("--yes")
        self.assertIn("MANUAL", output)
        self.assertFalse(self.read(".pi/agent/mcp.json")["mcpServers"]["vikunja"]["enabled"])
        self.assertTrue(self.read(".gemini/config/mcp_config.json")["mcpServers"]["vikunja"]["disabled"])
        self.run_setup("--check", expected=1)
        # Unsafe file or directory permissions refuse secret extraction and stay disabled.
        self.write_credential(file_mode=0o644)
        output = self.run_setup("--yes")
        self.assertIn("chmod", output)
        self.assertTrue(self.read(".gemini/config/mcp_config.json")["mcpServers"]["vikunja"]["disabled"])
        self.assertEqual(self.read(".gemini/config/mcp_config.json")["mcpServers"]["vikunja"]["headers"]["Authorization"], "")
        self.write_credential(dir_mode=0o755, file_mode=0o600)
        self.run_setup("--check", expected=1)
        # Valid 0700 dir + 0600 file recovers cleanly.
        self.write_credential(dir_mode=0o700, file_mode=0o600)
        self.run_setup("--yes")
        self.assertNotIn("enabled", self.read(".pi/agent/mcp.json")["mcpServers"]["vikunja"])
        self.assertNotIn("disabled", self.read(".gemini/config/mcp_config.json")["mcpServers"]["vikunja"])
        self.run_setup("--check")

    def test_symlink_or_multiline_credential_is_rejected(self):
        cred = self.home / env.CREDENTIAL_DIR / "vikunja-mcp"
        cred.unlink()
        outside = self.home / "outside-secret"
        outside.write_text("secret\n")
        outside.chmod(0o600)
        cred.symlink_to(outside)
        error, _ = self.run_setup("--yes", expected="error")
        self.assertIn("regular file", error)
        cred.unlink()
        cred.write_text("line1\nline2\n")
        cred.chmod(0o600)
        error, _ = self.run_setup("--harness", "agy", "--yes", expected="error")
        self.assertIn("single non-empty line", error)
        self.write_credential()
        vikunja = self.root / "shared/mcp/vikunja.json"
        vikunja.write_text(json.dumps({
            "url": "https://vikunja.example/mcp",
            "headers": {"Authorization": {"keychain": "vikunja-mcp", "prefix": "Bearer "}},
        }))
        error, _ = self.run_setup("--yes", expected="error")
        self.assertIn("invalid credential reference", error)

    def test_old_package_registration_and_broken_instruction_link_migrate(self):
        self.write(".pi/agent/settings.json", {"packages": [str(self.root), "npm:unmanaged"]})
        link = self.home / ".pi/agent/APPEND_SYSTEM.md"
        link.symlink_to(self.root / "APPEND_SYSTEM.md")
        self.run_setup("--harness", "pi", "--yes", "--take-over")
        packages = self.read(".pi/agent/settings.json")["packages"]
        self.assertNotIn(str(self.root), packages)
        self.assertIn(str(self.root / "harnesses/pi"), packages)
        self.assertIn("npm:unmanaged", packages)
        self.assertFalse(link.is_symlink())
        self.assertTrue(link.is_file() and link.read_text().strip())

    def test_invalid_declaration_fails_before_mutating_runtime(self):
        self.selected("agy", mcp=["../escape"])
        self.run_setup("--yes", expected="error")
        self.assertFalse((self.home / ".pi").exists())
        self.assertFalse((self.home / env.STATE_PATH).exists())
        self.assertFalse(any(c[1:2] == ["install"] or "-w" in c for c in self.calls()))

    def test_lost_state_requires_takeover_and_does_not_guess_cleanup(self):
        self.run_setup("--harness", "pi", "--yes")
        (self.home / env.STATE_PATH).unlink()
        self.selected("pi", mcp=[])
        self.run_setup("--harness", "pi", "--yes", expected="error")
        self.assertIn("vikunja", self.read(".pi/agent/mcp.json")["mcpServers"])

    def test_scalar_parent_conflict_needs_confirmation(self):
        self.write(".pi/agent/settings.json", {"terminal": "local"})
        self.run_setup("--harness", "pi", "--yes", expected="error")
        self.assertEqual(self.read(".pi/agent/settings.json")["terminal"], "local")

    def test_external_symlink_parent_is_not_followed(self):
        external = self.home.parent / "external"
        external.mkdir()
        (self.home / ".gemini").symlink_to(external, target_is_directory=True)
        self.run_setup("--harness", "agy", "--yes", "--take-over", expected="error")
        self.assertEqual(list(external.iterdir()), [])

    def test_real_directory_collision_is_never_recursively_deleted(self):
        path = self.home / ".gemini/antigravity-cli/statusline.sh"
        path.mkdir(parents=True)
        (path / "personal.txt").write_text("keep")
        self.run_setup("--harness", "agy", "--yes", "--take-over", expected="error")
        self.assertEqual((path / "personal.txt").read_text(), "keep")

    def test_invalid_state_does_not_authorize_deletion(self):
        self.write(env.STATE_PATH, {"version": 1, "harnesses": {"pi": {"json": {}, "files": ["../escape"], "links": []}}})
        self.run_setup("--harness", "pi", "--yes", expected="error")
        self.assertFalse((self.home / ".pi").exists())

    def test_failed_package_install_is_not_recorded_as_success_and_retries(self):
        failing = self.source_json("harnesses/pi/settings/settings.json")["packages"][0]
        os.environ["FAIL_PACKAGE"] = failing
        self.run_setup("--harness", "pi", "--yes", expected="error")
        self.assertFalse((self.home / env.STATE_PATH).exists())
        del os.environ["FAIL_PACKAGE"]
        self.run_setup("--harness", "pi", "--yes", "--take-over")
        self.assertTrue((self.home / env.STATE_PATH).exists())
        self.assertEqual(len([c for c in self.calls() if c[0:3] == ["pi", "install", failing]]), 2)

    def test_shell_entry_point_with_mock_pi_and_isolated_home(self):
        if sys.platform != "darwin":
            self.skipTest("production entry point intentionally only supports macOS")
        result = subprocess.run([str(self.root / "scripts/setup.sh"), "--harness", "pi", "--yes"],
                                env=dict(os.environ), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Configuration applied", result.stdout)
        self.assertNotIn("test-only-secret", result.stdout + result.stderr)
        self.assertTrue((self.home / env.STATE_PATH).exists())

    def test_install_only_does_not_apply_configuration(self):
        self.run_setup("--harness", "agy", "--install-only", "--yes")
        self.assertFalse((self.home / ".gemini").exists())
        self.assertFalse((self.home / env.STATE_PATH).exists())

    def test_installs_only_missing_selected_harness(self):
        self.selected("agy", skills=["commit"])
        (self.bin / "agy").unlink()
        (self.bin / "pi").unlink()
        curl = self.bin / "curl"
        curl.write_text(
            f"#!{sys.executable}\n"
            "import json, os, pathlib, sys\n"
            "home = pathlib.Path(os.environ['HOME'])\n"
            "args = sys.argv[1:]\n"
            "with (home / 'calls').open('a') as log:\n"
            "    log.write(json.dumps(['curl', *args]) + '\\n')\n"
            "out = pathlib.Path(args[args.index('-o') + 1])\n"
            "out.write_text(\n"
            "    'mkdir -p \"$HOME/.local/bin\" && '\n"
            "    'printf \"#!/bin/sh\\\\necho 1.0.0\\\\n\" > \"$HOME/.local/bin/agy\" && '\n"
            "    'chmod 755 \"$HOME/.local/bin/agy\"\\n'\n"
            ")\n"
        )
        curl.chmod(0o755)
        with patch.dict(os.environ, {"PATH": f"{self.bin}:/usr/bin:/bin"}):
            self.run_setup("--harness", "agy", "--install-only", "--yes")
            self.run_setup("--harness", "agy", "--install-only", "--yes")
        curl_urls = [c[2] for c in self.calls() if c[0] == "curl"]
        self.assertEqual(curl_urls, ["https://antigravity.google/cli/install.sh"])
        self.assertTrue((self.home / ".local/bin/agy").is_file())
        self.assertFalse((self.home / ".gemini").exists())

    def test_same_content_with_unsafe_permissions_is_repaired(self):
        self.run_setup("--yes")
        path = self.home / ".gemini/config/mcp_config.json"
        path.chmod(0o644)
        self.run_setup("--check", expected=1)
        self.run_setup("--yes")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_legacy_git_registration_is_retracted_but_other_repositories_survive(self):
        legacy = "git:github.com/huangboming/pi-agent-config@main"
        self.write(".pi/agent/settings.json", {"packages": [legacy, "git:github.com/other/config"]})
        self.run_setup("--harness", "pi", "--yes", "--take-over")
        packages = self.read(".pi/agent/settings.json")["packages"]
        self.assertNotIn(legacy, packages)
        self.assertIn("git:github.com/other/config", packages)

    def test_existing_package_filters_and_login_state_are_preserved(self):
        self.run_setup("--harness", "pi", "--yes")
        data = self.read(".pi/agent/settings.json")
        source = data["packages"][0]
        data["packages"][0] = {"source": source, "skills": []}
        self.write(".pi/agent/settings.json", data)
        auth = self.write(".pi/agent/auth.json", {"local": "do not touch"})
        accounts = self.write(".pi/agent/gpt-accounts.json", {"accounts": ["do not touch"]})
        self.run_setup("--harness", "pi", "--yes")
        self.assertIn({"source": source, "skills": []}, self.read(".pi/agent/settings.json")["packages"])
        self.assertEqual(json.loads(auth.read_text()), {"local": "do not touch"})
        self.assertEqual(json.loads(accounts.read_text()), {"accounts": ["do not touch"]})

    def test_removed_package_is_deregistered_without_uninstalling_cache(self):
        self.run_setup("--harness", "pi", "--yes")
        path = self.root / "harnesses/pi/settings/settings.json"
        settings = json.loads(path.read_text())
        removed = settings["packages"].pop()
        path.write_text(json.dumps(settings))
        cached = sorted(p.name for p in (self.home / "package-cache").iterdir())
        self.run_setup("--harness", "pi", "--yes")
        self.assertNotIn(removed, self.read(".pi/agent/settings.json")["packages"])
        self.assertEqual(sorted(p.name for p in (self.home / "package-cache").iterdir()), cached)
        self.assertFalse(any(c[1:2] in (["remove"], ["uninstall"]) for c in self.calls()))

    def test_partial_failure_does_not_erase_completed_harness_ownership(self):
        # Preview inspects credential metadata only; multi-line content fails when agy materializes after pi succeeds.
        self.write_credential(value="line1\nline2")
        self.run_setup("--yes", expected="error")
        self.assertEqual(set(self.read(env.STATE_PATH)["harnesses"]), {"pi"})
        self.write_credential()
        self.run_setup("--yes")
        self.assertEqual(set(self.read(env.STATE_PATH)["harnesses"]), {"pi", "agy"})

    def test_credential_rotation_never_enters_state_or_output(self):
        self.run_setup("--yes")
        self.write_credential(value="rotated-test-secret")
        dynamic = self.read(".pi/agent/mcp.json")["mcpServers"]["vikunja"]["headers"]["Authorization"]
        resolved = subprocess.run(["sh", "-c", dynamic[1:]], env=dict(os.environ), capture_output=True, text=True)
        self.assertEqual(resolved.returncode, 0)
        self.assertEqual(resolved.stdout, "Bearer rotated-test-secret")
        output = self.run_setup("--yes")
        self.assertNotIn("rotated-test-secret", output)
        self.assertNotIn("rotated-test-secret", (self.home / env.STATE_PATH).read_text())
        self.assertEqual(self.read(".gemini/config/mcp_config.json")["mcpServers"]["vikunja"]["headers"]["Authorization"], "Bearer rotated-test-secret")
        self.assertIn("Configuration ready", self.run_setup("--check"))

    def test_agy_settings_and_permissions_preserve_unmanaged_rules_and_retract(self):
        source = self.source_json("harnesses/agy/settings/settings.json")
        existing_deny = source["permissions"]["deny"][0]
        self.write(".gemini/antigravity-cli/settings.json", {
            "trustedWorkspaces": ["/Users/example/project"],
            "permissions": {
                "allow": ["command(local-allow)"],
                "ask": ["command(local-ask)"],
                "deny": [existing_deny, "command(local-deny)"],
            },
        })
        error, output = self.run_setup("--harness", "agy", "--yes", expected="error")
        self.assertIn("Take over", error)
        self.assertIn(f"permissions.deny[{existing_deny}]", output)
        self.run_setup("--harness", "agy", "--yes", "--take-over")
        data = self.read(".gemini/antigravity-cli/settings.json")
        for key, value in source.items():
            if key != "permissions":
                self.assertEqual(data[key], value)
        self.assertEqual(data["trustedWorkspaces"], ["/Users/example/project"])
        self.assertEqual(data["permissions"]["allow"], ["command(local-allow)"] + source["permissions"]["allow"])
        self.assertEqual(data["permissions"]["ask"], ["command(local-ask)"] + source["permissions"]["ask"])
        self.assertEqual(data["permissions"]["deny"], ["command(local-deny)"] + source["permissions"]["deny"])
        settings_path = self.root / "harnesses/agy/settings/settings.json"
        managed = json.loads(settings_path.read_text())
        del managed["permissions"]["ask"]
        settings_path.write_text(json.dumps(managed))
        self.run_setup("--harness", "agy", "--yes")
        updated = self.read(".gemini/antigravity-cli/settings.json")
        self.assertEqual(updated["permissions"]["ask"], ["command(local-ask)"])
        self.assertEqual(updated["permissions"]["allow"], ["command(local-allow)"] + source["permissions"]["allow"])
        self.assertEqual(updated["permissions"]["deny"], data["permissions"]["deny"])

    def test_agy_hooks_preserve_unmanaged_hooks_and_retract(self):
        self.write(".gemini/config/hooks.json", {
            "local-lint": {"PostToolUse": [{"matcher": "write_file", "hooks": [{"command": "true"}]}]},
            "agent-environment-guard": {"enabled": False},
        })
        error, output = self.run_setup("--harness", "agy", "--yes", expected="error")
        self.assertIn("Take over", error)
        self.assertIn(".gemini/config/hooks.json: agent-environment-guard", output)
        self.run_setup("--harness", "agy", "--yes", "--take-over")
        hooks = self.read(".gemini/config/hooks.json")
        self.assertIn("local-lint", hooks)
        self.assertIn("PreToolUse", hooks["agent-environment-guard"])
        self.assertEqual(set(hooks["agent-environment-statusline"]), {"PreInvocation", "PostInvocation"})
        guard_link = self.home / ".gemini/config/hooks/guard.py"
        metrics_link = self.home / ".gemini/config/hooks/statusline_metrics.py"
        self.assertTrue(guard_link.is_symlink())
        self.assertEqual(os.readlink(guard_link), str(self.root / "harnesses/agy/hooks/guard.py"))
        self.assertEqual(os.readlink(metrics_link), str(self.root / "harnesses/agy/hooks/statusline_metrics.py"))
        (self.root / "harnesses/agy/settings/hooks.json").write_text("{}\n")
        (self.root / "harnesses/agy/hooks/guard.py").unlink()
        (self.root / "harnesses/agy/hooks/statusline_metrics.py").unlink()
        self.run_setup("--harness", "agy", "--yes")
        updated = self.read(".gemini/config/hooks.json")
        self.assertEqual(list(updated), ["local-lint"])
        self.assertFalse(guard_link.exists() or guard_link.is_symlink())
        self.assertFalse(metrics_link.exists() or metrics_link.is_symlink())

    def test_agy_manifest_preserves_unmanaged_entries_and_supports_native_skills(self):
        native = self.root / "harnesses/agy/skills/agy-only"
        native.mkdir(parents=True)
        (native / "SKILL.md").write_text("---\nname: agy-only\ndescription: Native workflow.\n---\nNative.\n")
        unmanaged = {"path": str(self.home / "personal-skills"), "include_only": ["mine"]}
        self.write(".gemini/config/skills.json", {"entries": [unmanaged], "exclude": ["unrelated"]})
        self.run_setup("--harness", "agy", "--yes")
        data = self.read(".gemini/config/skills.json")
        self.assertIn(unmanaged, data["entries"])
        self.assertIn({"path": str(native)}, data["entries"])
        self.assertEqual(data["exclude"], ["unrelated"])
        self.selected("agy", skills=[])
        self.run_setup("--harness", "agy", "--yes")
        self.assertEqual(self.read(".gemini/config/skills.json")["entries"], [unmanaged, {"path": str(native)}])

    def test_agy_is_independent_of_a_custom_pi_agent_directory(self):
        os.environ["PI_CODING_AGENT_DIR"] = str(self.home / "unmanaged-pi")
        self.run_setup("--harness", "agy", "--yes")
        self.assertFalse((self.home / ".pi").exists())
        self.assertEqual(set(self.read(env.STATE_PATH)["harnesses"]), {"agy"})
        self.run_setup("--harness", "pi", "--yes", expected="error")

    def test_existing_relative_discovery_reference_requires_takeover_not_duplication(self):
        agy_skills = self.source_json("harnesses/agy/resources.json")["skills"]
        native_count = len(list((self.root / "harnesses/agy/skills").glob("*/SKILL.md")))
        config = self.home / ".gemini/config"
        config.mkdir(parents=True)
        (config / "checkout").symlink_to(self.root, target_is_directory=True)
        entry = {"path": f"checkout/shared/skills/{agy_skills[0]}"}
        self.write(".gemini/config/skills.json", {"entries": [entry]})
        self.run_setup("--harness", "agy", "--yes", expected="error")
        self.run_setup("--harness", "agy", "--yes", "--take-over")
        entries = self.read(".gemini/config/skills.json")["entries"]
        self.assertEqual(len(entries), native_count + len(agy_skills))
        self.assertIn(entry, entries)

    def test_external_native_instructions_symlink_is_rejected(self):
        outside = self.home.parent / "outside.md"
        outside.write_text("external")
        target = self.root / "harnesses/agy/instructions.md"
        target.unlink(missing_ok=True)
        target.symlink_to(outside)
        self.run_setup("--harness", "agy", "--yes", expected="error")
        self.assertFalse((self.home / ".gemini").exists())

    def test_native_policy_cannot_override_shared_connection(self):
        path = self.root / "harnesses/agy/settings/mcp.json"
        path.write_text(json.dumps({"vikunja": {"url": "https://wrong.invalid"}}))
        self.run_setup("--yes", expected="error")
        self.assertFalse((self.home / ".pi").exists())

    def test_concurrent_application_is_rejected(self):
        with env.state_lock(self.home):
            with self.assertRaisesRegex(env.EnvError, "Another environment"):
                with env.state_lock(self.home):
                    self.fail("second writer acquired the lock")

    def test_unsupported_platform_fails_without_writes(self):
        with patch("platform.system", return_value="Linux"):
            with self.assertRaisesRegex(env.EnvError, "Only macOS"):
                env.main(["--yes"])
        self.assertFalse((self.home / env.STATE_PATH).exists())

    def test_skill_frontmatter_has_valid_scalars_and_matching_names(self):
        skills = sorted(ROOT.glob("shared/skills/*/SKILL.md")) + sorted(ROOT.glob("harnesses/*/skills/*/SKILL.md"))
        self.assertTrue(skills)
        for path in skills:
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), f"{path}: missing opening frontmatter")
            parts = text.split("\n---\n", 1)
            self.assertEqual(len(parts), 2, f"{path}: missing closing frontmatter")
            frontmatter = parts[0].splitlines()[1:]
            keys = {}
            current = None
            for line in frontmatter:
                if not line.strip():
                    continue
                if line[0].isspace():
                    self.assertIsNotNone(current, f"{path}: unexpected indented line")
                    keys[current] = (keys[current] + " " + line.strip()).strip()
                    continue
                self.assertIn(":", line, f"{path}: invalid frontmatter line: {line}")
                key, value = line.split(":", 1)
                value = value.strip()
                if value in (">", ">-", "|", "|-"):
                    keys[key] = ""
                else:
                    if not (len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"')):
                        self.assertNotIn(": ", value, f"{path}: unquoted ': ' breaks YAML mapping in {key}")
                        self.assertFalse(value.endswith(":"), f"{path}: trailing ':' breaks YAML mapping in {key}")
                    keys[key] = value
                current = key
            self.assertEqual(keys.get("name"), path.parent.name, f"{path}: name must match directory")
            self.assertTrue(keys.get("description"), f"{path}: description must be non-empty")

    def test_workbench_restore_preserves_gitconfig_identity_and_retracts(self):
        gitconfig = self.home / ".gitconfig"
        gitconfig.write_text(
            "[user]\n\tname = Example User\n\temail = user@example.test\n"
            "[include]\n\tpath = ~/local.gitconfig\n",
            encoding="utf-8",
        )
        preview = self.run_setup("--workbench", "only", "--check", expected=1)
        self.assertIn("[workbench]", preview)
        self.assertIn("WRITE Library/Application Support/lazygit/config.yml", preview)
        self.assertIn("WRITE Library/Application Support/winc/config.json", preview)
        self.assertIn("WRITE .config/fresh/config.json", preview)
        self.assertIn("ADD .gitconfig: include.path[~/.config/agent-environment/git-delta.gitconfig]", preview)
        self.assertFalse((self.home / env.STATE_PATH).exists())

        self.run_setup("--workbench", "only", "--yes")
        lazygit_cfg = self.home / "Library/Application Support/lazygit/config.yml"
        delta_cfg = self.home / ".config/agent-environment/git-delta.gitconfig"
        rex_cfg = self.home / ".config/rex/init.lua"
        winc_cfg = self.home / "Library/Application Support/winc/config.json"
        fresh_cfg = self.home / ".config/fresh/config.json"
        self.assertEqual(lazygit_cfg.read_text(), (self.root / "workbench/lazygit/config.yml").read_text())
        self.assertEqual(delta_cfg.read_text(), (self.root / "workbench/git/delta.gitconfig").read_text())
        self.assertEqual(rex_cfg.read_text(), (self.root / "workbench/rex/init.lua").read_text())
        self.assertEqual(winc_cfg.read_text(), (self.root / "workbench/winc/config.json").read_text())
        self.assertEqual(fresh_cfg.read_text(), (self.root / "workbench/fresh/config.json").read_text())
        git_env = dict(os.environ, HOME=str(self.home))
        resolved_pager = subprocess.check_output(
            ["git", "config", "--file", str(gitconfig), "--includes", "--get", "core.pager"],
            env=git_env, text=True,
        ).strip()
        self.assertEqual(resolved_pager, "delta")
        resolved_user = subprocess.check_output(
            ["git", "config", "--file", str(gitconfig), "--get", "user.email"],
            env=git_env, text=True,
        ).strip()
        self.assertEqual(resolved_user, "user@example.test")
        includes = subprocess.check_output(
            ["git", "config", "--file", str(gitconfig), "--get-all", "include.path"],
            env=git_env, text=True,
        ).splitlines()
        self.assertEqual(includes, ["~/local.gitconfig", "~/.config/agent-environment/git-delta.gitconfig"])
        self.assertIn("Configuration ready.", self.run_setup("--workbench", "only", "--check"))
        # Idempotent re-run without --yes does not prompt.
        self.run_setup("--workbench", "only")

        # Retract removed git_includes and files while preserving unmanaged config.
        manifest_path = self.root / "workbench/manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["git_includes"] = []
        manifest["files"] = [entry for entry in manifest["files"] if entry["source"] != "git/delta.gitconfig"]
        manifest_path.write_text(json.dumps(manifest))
        self.run_setup("--workbench", "only", "--yes")
        self.assertFalse(delta_cfg.exists())
        self.assertTrue(lazygit_cfg.exists())
        includes_after = subprocess.check_output(
            ["git", "config", "--file", str(gitconfig), "--get-all", "include.path"],
            env=git_env, text=True,
        ).splitlines()
        self.assertEqual(includes_after, ["~/local.gitconfig"])

    def test_workbench_takeover_for_existing_files_and_git_include(self):
        lazygit_cfg = self.home / "Library/Application Support/lazygit/config.yml"
        lazygit_cfg.parent.mkdir(parents=True, exist_ok=True)
        lazygit_cfg.write_text("gui:\n  theme: {}\n", encoding="utf-8")
        gitconfig = self.home / ".gitconfig"
        gitconfig.write_text("[include]\n\tpath = ~/.config/agent-environment/git-delta.gitconfig\n", encoding="utf-8")
        error, output = self.run_setup("--workbench", "only", "--yes", expected="error")
        self.assertIn("Take over", error)
        self.assertIn("Library/Application Support/lazygit/config.yml", output)
        self.assertIn(".gitconfig: include.path[~/.config/agent-environment/git-delta.gitconfig]", output)
        self.run_setup("--workbench", "only", "--yes", "--take-over")
        includes = subprocess.check_output(
            ["git", "config", "--file", str(gitconfig), "--get-all", "include.path"],
            env=dict(os.environ, HOME=str(self.home)), text=True,
        ).splitlines()
        self.assertEqual(includes, ["~/.config/agent-environment/git-delta.gitconfig"])

    def test_workbench_installs_brew_formula_cask_and_pnpm_global_dependencies(self):
        manifest_path = self.root / "workbench/manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["dependencies"] = [
            {"binary": "mock-delta-bin", "manager": "brew", "package": "mock-delta-pkg"},
            {"binary": "mock-winc-bin", "manager": "brew-cask", "package": "mock-winc-pkg"},
            {"binary": "mock-difit-bin", "manager": "pnpm", "package": "mock-difit-pkg"},
        ]
        manifest_path.write_text(json.dumps(manifest))
        brew = self.bin / "brew"
        brew.write_text(
            f"#!{sys.executable}\n"
            "import json, os, pathlib, sys\n"
            "home = pathlib.Path(os.environ['HOME'])\n"
            "args = sys.argv[1:]\n"
            "with (home / 'calls').open('a') as log:\n"
            "    log.write(json.dumps(['brew', *args]) + '\\n')\n"
            "if args[:1] == ['install'] and 'mock-delta-pkg' in args[1:]:\n"
            "    target = home / '.local/bin/mock-delta-bin'\n"
            "    target.parent.mkdir(parents=True, exist_ok=True)\n"
            "    target.write_text('#!/bin/sh\\necho 1.0.0\\n')\n"
            "    target.chmod(0o755)\n"
            "if args[:2] == ['install', '--cask'] and 'mock-winc-pkg' in args[2:]:\n"
            "    target = home / '.local/bin/mock-winc-bin'\n"
            "    target.parent.mkdir(parents=True, exist_ok=True)\n"
            "    target.write_text('#!/bin/sh')\n"
            "    target.chmod(0o755)\n"
        )
        brew.chmod(0o755)
        pnpm = self.bin / "pnpm"
        pnpm.write_text(
            f"#!{sys.executable}\n"
            "import json, os, pathlib, sys\n"
            "home = pathlib.Path(os.environ['HOME'])\n"
            "args = sys.argv[1:]\n"
            "with (home / 'calls').open('a') as log:\n"
            "    log.write(json.dumps(['pnpm', *args]) + '\\n')\n"
            "if args[:2] == ['add', '-g'] and 'mock-difit-pkg' in args[2:]:\n"
            "    pnpm_bin = pathlib.Path(os.environ['PNPM_HOME']) / 'bin'\n"
            "    pnpm_bin.mkdir(parents=True, exist_ok=True)\n"
            "    target = pnpm_bin / 'mock-difit-bin'\n"
            "    target.write_text('#!/bin/sh\\necho 1.0.0\\n')\n"
            "    target.chmod(0o755)\n"
        )
        pnpm.chmod(0o755)
        with patch.dict(os.environ, {"PATH": f"{self.bin}:/usr/bin:/bin"}):
            preview = self.run_setup("--workbench", "only", "--check", expected=1)
            self.assertIn("INSTALL dependency: mock-delta-bin (brew: mock-delta-pkg)", preview)
            self.assertIn("INSTALL dependency: mock-winc-bin (brew-cask: mock-winc-pkg)", preview)
            self.assertIn("INSTALL dependency: mock-difit-bin (pnpm: mock-difit-pkg)", preview)
            self.run_setup("--workbench", "only", "--install-only", "--yes")
        self.assertIn(["brew", "install", "mock-delta-pkg"], self.calls())
        self.assertIn(["brew", "install", "--cask", "mock-winc-pkg"], self.calls())
        self.assertIn(["pnpm", "add", "-g", "mock-difit-pkg"], self.calls())
        self.assertTrue((self.home / ".local/bin/mock-delta-bin").is_file())
        self.assertTrue((self.home / ".local/bin/mock-winc-bin").is_file())
        self.assertTrue((self.home / "Library/pnpm/bin/mock-difit-bin").is_file())
        self.assertFalse((self.home / env.STATE_PATH).exists())

    def test_workbench_cli_validation_and_external_source_rejection(self):
        error, _ = self.run_setup("--harness", "pi", "--workbench", "only", "--yes", expected="error")
        self.assertIn("--workbench only", error)
        self.run_setup("--harness", "pi", "--yes")
        state = self.read(env.STATE_PATH)
        self.assertNotIn("workbench", state)
        self.run_setup("--workbench", "only", "--yes")
        state_after = self.read(env.STATE_PATH)
        self.assertEqual(set(state_after["harnesses"]), {"pi"})
        self.assertIn("workbench", state_after)

        outside = self.home.parent / "outside.yml"
        outside.write_text("bad: true\n")
        target = self.root / "workbench/lazygit/config.yml"
        target.unlink()
        target.symlink_to(outside)
        self.run_setup("--workbench", "only", "--yes", expected="error")


if __name__ == "__main__":
    unittest.main()
