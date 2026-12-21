"""Tests for the read-only Magic Context memory inspector."""

from __future__ import annotations

import datetime as dt
import importlib.util
import io
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "inspect_memories.py"


def load_module():
    spec = importlib.util.spec_from_file_location("inspect_memories", SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MOD = load_module()


def init_sample_db(db_path: Path, project_path: str, now_ms: int) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.executescript(
            """
            CREATE TABLE memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_path TEXT NOT NULL,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                normalized_hash TEXT NOT NULL,
                importance INTEGER,
                scope TEXT NOT NULL DEFAULT 'project',
                shareable INTEGER NOT NULL DEFAULT 0,
                source_type TEXT DEFAULT 'historian',
                seen_count INTEGER DEFAULT 1,
                retrieval_count INTEGER DEFAULT 0,
                first_seen_at INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                last_seen_at INTEGER NOT NULL,
                status TEXT DEFAULT 'active',
                verification_status TEXT DEFAULT 'unverified'
            );
            CREATE TABLE notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL DEFAULT 'session',
                status TEXT NOT NULL DEFAULT 'active',
                content TEXT NOT NULL,
                project_path TEXT,
                surface_condition TEXT,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE primers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_path TEXT NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                total_support INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE user_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                promoted_at INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE workspaces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                share_categories TEXT NOT NULL DEFAULT '["CONSTRAINTS"]'
            );
            CREATE TABLE workspace_members (
                workspace_id INTEGER NOT NULL,
                project_path TEXT NOT NULL,
                display_name TEXT NOT NULL,
                display_path TEXT NOT NULL,
                added_at INTEGER NOT NULL,
                PRIMARY KEY (workspace_id, project_path)
            );
            """
        )
        old_ms = now_ms - 45 * 86400 * 1000
        rows = [
            # 1: defensive + missing path + version + zombie
            (
                project_path,
                "PROJECT_RULES",
                "Do not edit docs/missing.md merely for v0.4.0 compatibility; see PR #12.",
                "h1",
                "project",
                0,
                "historian",
                1,
                0,
                old_ms,
                "active",
                "unverified",
            ),
            # 2: valid path, HTML entity corruption, long/mapped
            (
                project_path,
                "ARCHITECTURE",
                "Core errors redact keys as &quot;&lt;redacted&gt;&quot; in docs/existing.md. Mapped files: (none mapped yet) "
                + ("x" * 420),
                "h2",
                "project",
                0,
                "dreamer",
                1,
                3,
                now_ms,
                "active",
                "verified",
            ),
            # 3 & 4: near duplicates across different categories
            (
                project_path,
                "ARCHITECTURE",
                "SigningContext represents an immutable signing domain byte sequence compared across Rust Python Go runtimes.",
                "h3",
                "project",
                0,
                "agent",
                2,
                2,
                now_ms,
                "active",
                "verified",
            ),
            (
                project_path,
                "PROJECT_RULES",
                "SigningContext represents an immutable signing domain byte sequence compared across Rust Python Go bindings.",
                "h4",
                "project",
                0,
                "agent",
                1,
                1,
                now_ms,
                "active",
                "verified",
            ),
            # 5: ecosystem shared memory + minority Chinese language
            (
                project_path,
                "CONSTRAINTS",
                "跨仓库共享约束：不要直接修改其他仓库的配置文件。",
                "h5",
                "ecosystem",
                1,
                "agent",
                1,
                1,
                now_ms,
                "active",
                "verified",
            ),
            # 6: archived memory (should only show in status counts)
            (
                project_path,
                "CONFIG_VALUES",
                "Old archived entry.",
                "h6",
                "project",
                0,
                "historian",
                1,
                0,
                old_ms,
                "archived",
                "unverified",
            ),
        ]
        for r in rows:
            con.execute(
                """
                INSERT INTO memories (
                    project_path, category, content, normalized_hash, scope, shareable,
                    source_type, seen_count, retrieval_count, first_seen_at, created_at,
                    updated_at, last_seen_at, status, verification_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[9], r[9], r[9], r[10], r[11]),
            )

        con.execute(
            "INSERT INTO notes (type, status, content, project_path, surface_condition, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("session", "active", "Follow up on kernel cleanup\ndetails here", project_path, None, old_ms, old_ms),
        )
        con.execute(
            "INSERT INTO notes (type, status, content, project_path, surface_condition, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("session", "dismissed", "Already dismissed", project_path, None, old_ms, old_ms),
        )
        con.execute(
            "INSERT INTO primers (project_path, question, answer, status, total_support, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (project_path, "How are Go kernel archives rebuilt?", "Run build-all-archives.sh", "active", 4, now_ms, now_ms),
        )
        con.execute(
            "INSERT INTO user_memories (content, status, promoted_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            ("User prefers concise Chinese replies.", "active", now_ms, now_ms, now_ms),
        )
        con.execute(
            "INSERT INTO workspaces (id, name, created_at, updated_at, share_categories) VALUES (1, 'vgraph', ?, ?, '[\"CONSTRAINTS\"]')",
            (now_ms, now_ms),
        )
        con.execute(
            "INSERT INTO workspace_members (workspace_id, project_path, display_name, display_path, added_at) VALUES (1, ?, 'sdk', '/tmp/sdk', ?)",
            (project_path, now_ms),
        )
        con.execute(
            "INSERT INTO workspace_members (workspace_id, project_path, display_name, display_path, added_at) VALUES (1, 'git:other', 'node', '/tmp/node', ?)",
            (now_ms,),
        )
        con.commit()
    finally:
        con.close()


class InspectMemoriesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.repo = root / "repo"
        self.repo.mkdir()
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "existing.md").write_text("# Existing\n", encoding="utf-8")
        (self.repo / "AGENTS.md").write_text("# Repo Guide\n\n## Rules\nKeep it clean.\n", encoding="utf-8")

        self.storage = root / "magic-context"
        (self.storage / "project-identities").mkdir(parents=True)
        self.project_path = "git:abc123"
        (self.storage / "project-identities" / "repo.json").write_text(
            json.dumps({"directory": str(self.repo), "identity": self.project_path}),
            encoding="utf-8",
        )
        now_ms = int(dt.datetime.now(tz=dt.timezone.utc).timestamp() * 1000)
        self.db_path = self.storage / "context.db"
        init_sample_db(self.db_path, self.project_path, now_ms)

    def run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = MOD.main(["--repo", str(self.repo), "--storage-dir", str(self.storage), *args])
        return code, buf.getvalue()

    def test_full_inspection_flags_companions_and_workspace(self):
        before_mtime = self.db_path.stat().st_mtime_ns
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertEqual(self.db_path.stat().st_mtime_ns, before_mtime)

        self.assertIn("active=5, archived=1", out)
        self.assertIn("Workspace **vgraph**", out)
        self.assertIn("node (`git:other`)", out)
        self.assertIn("## Rules", out)
        self.assertIn("**defensive** (2): #1, #5", out)
        self.assertIn("**missing_path** (1): #1", out)
        self.assertIn("**version_or_milestone** (1): #1", out)
        self.assertIn("**zombie** (1): #1", out)
        self.assertIn("**format_or_lang** (2): #2, #5", out)
        self.assertIn("**long_or_mapped** (1): #2", out)
        self.assertIn("#3 (ARCHITECTURE) <-> #4 (PROJECT_RULES)", out)
        self.assertIn("[cross-category]", out)
        self.assertIn("[STALE >=30d]", out)
        self.assertIn("Follow up on kernel cleanup", out)
        self.assertNotIn("Already dismissed", out)
        self.assertIn("primer #1", out)
        self.assertIn("user_memory #1", out)

    def test_filters_and_out_directory(self):
        out_dir = Path(self.tmp.name) / "export"
        code, msg = self.run_cli("--scope", "ecosystem", "--out", str(out_dir))
        self.assertEqual(code, 0)
        self.assertIn("summary.md", msg)
        summary = (out_dir / "summary.md").read_text(encoding="utf-8")
        memories = (out_dir / "memories.md").read_text(encoding="utf-8")
        self.assertIn("Active memories inspected: 5 (shown: 1)", summary)
        self.assertIn("### #5 [CONSTRAINTS/ecosystem shareable=1]", memories)
        self.assertNotIn("### #1 ", memories)

    def test_summary_only_omits_memory_bodies(self):
        code, out = self.run_cli("--summary-only")
        self.assertEqual(code, 0)
        self.assertIn("Active memories inspected: 5", out)
        self.assertNotIn("# Active Memories", out)

    def test_linked_worktree_resolves_main_repo_identity(self):
        with mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}):
            subprocess.run(["git", "-C", str(self.repo), "init", "-q"], check=True)
            subprocess.run(["git", "-C", str(self.repo), "config", "user.name", "Test"], check=True)
            subprocess.run(["git", "-C", str(self.repo), "config", "user.email", "t@example.test"], check=True)
            subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "-m", "init"], check=True)
            wt = Path(self.tmp.name) / "worktree"
            subprocess.run(["git", "-C", str(self.repo), "worktree", "add", "-q", "-b", "wt", str(wt)], check=True)

            buf = io.StringIO()
            with redirect_stdout(buf):
                code = MOD.main(["--repo", str(wt), "--storage-dir", str(self.storage), "--summary-only"])
        self.assertEqual(code, 0)
        self.assertIn(f"Project identity: `{self.project_path}`", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
