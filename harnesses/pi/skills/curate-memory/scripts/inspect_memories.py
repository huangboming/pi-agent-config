#!/usr/bin/env python3
"""Read-only inspector for Magic Context project memories and companion stores.

Opens Magic Context's SQLite database strictly in read-only mode (URI mode=ro),
resolves the target repository's project_path identity, summarizes workspace
sharing blast radius, checks repo AGENTS.md, and flags heuristic audit signals
for agent verification. Never mutates context.db.
"""

from __future__ import annotations

import argparse
import datetime as dt
import itertools
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

DEFENSIVE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "prohibition",
        re.compile(
            r"\b(?:must\s+not|do\s+not|don't|never|forbid(?:den)?|prohibit(?:ed)?|"
            r"avoid\s+\w+ing|excluded\s+from|stop\s+for\s+review|remains?\s+excluded|"
            r"unless\s+the\s+user\s+explicitly)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "rhetoric",
        re.compile(
            r"\b(?:merely|solely|speculative|false[- ]green|intentionally\s+deleted|"
            r"must\s+not\s+be\s+sacrificed|not\s+a\s+supported\s+security\s+boundary)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "zh_prohibition",
        re.compile(r"(?:不要|禁止|严禁|绝不|切勿|不得)"),
    ),
]

HTML_ENTITY_RE = re.compile(r"&(?:quot|lt|gt|amp|apos|#\d+|#x[0-9a-fA-F]+);")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
VERSION_MILESTONE_RE = re.compile(
    r"(?:\b(?:v\d+\.\d+(?:\.\d+)?(?:-[A-Za-z0-9.]+)?|"
    r"PR\s*#\d+|Phase\s+\d+|Vikunja\s*#\d+|milestone\s+\d+)\b)",
    re.IGNORECASE,
)
PATH_CANDIDATE_RE = re.compile(
    r"(?<![A-Za-z0-9_@:/.-])"
    r"([A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)+)"
    r"(?![A-Za-z0-9_.-])"
)
PLACEHOLDER_RE = re.compile(r"(?:X\.Y\.Z|[*<>\{\}\$]|^https?://)")
NON_REPO_PATH_PREFIXES = (
    "usr/",
    "etc/",
    "var/",
    "tmp/",
    "opt/",
    "dev/",
    "proc/",
    "Users/",
    "Library/",
    "System/",
    "Applications/",
    "home/",
    "darwin/",
    "linux/",
    "windows/",
    "openai/",
    "openai-codex/",
    "anthropic/",
    "local-vllm/",
    "Xenova/",
    "actions/",
    "github/",
    "virtualeconomy/",
    "cortexkit/",
)
STOPWORDS = {
    "the", "and", "for", "that", "with", "from", "this", "are", "not", "use", "uses",
    "only", "into", "when", "must", "can", "all", "its", "their", "via", "than",
    "have", "has", "was", "were", "will", "should", "may", "also", "other", "more",
    "each", "same", "does", "non", "per", "any", "but", "set", "run",
}


def resolve_storage_dir(override: str | None) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    env_dir = os.environ.get("MAGIC_CONTEXT_STORAGE_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    xdg_data = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data).expanduser() if xdg_data else Path.home() / ".local" / "share"
    return (base / "cortexkit" / "magic-context").resolve()


def git_output(repo: Path, args: list[str]) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    out = proc.stdout.strip()
    return out or None


def candidate_repo_dirs(repo: Path) -> tuple[Path, list[Path]]:
    resolved = repo.expanduser().resolve()
    toplevel = git_output(resolved, ["rev-parse", "--show-toplevel"])
    root = Path(toplevel).resolve() if toplevel else resolved
    candidates: list[Path] = []
    for item in (root, resolved):
        if item not in candidates:
            candidates.append(item)
    common_dir = git_output(resolved, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    if common_dir:
        common_path = Path(common_dir).resolve()
        if common_path.name == ".git":
            main_root = common_path.parent
            if main_root not in candidates:
                candidates.append(main_root)
    return root, candidates


def load_identity_map(storage_dir: Path) -> list[tuple[Path, str]]:
    ident_dir = storage_dir / "project-identities"
    if not ident_dir.is_dir():
        return []
    entries: list[tuple[Path, str]] = []
    for path in sorted(ident_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        directory = data.get("directory")
        identity = data.get("identity")
        if isinstance(directory, str) and isinstance(identity, str) and directory and identity:
            entries.append((Path(directory).expanduser().resolve(), identity))
    return entries


def resolve_project_identity(
    storage_dir: Path,
    candidates: list[Path],
    explicit_project_path: str | None,
) -> tuple[str | None, str | None]:
    if explicit_project_path:
        return explicit_project_path, None
    entries = load_identity_map(storage_dir)
    for cand in candidates:
        for directory, identity in entries:
            if directory == cand:
                return identity, str(directory)
    for cand in candidates:
        for directory, identity in entries:
            try:
                cand.relative_to(directory)
                return identity, str(directory)
            except ValueError:
                continue
    return None, None


def table_exists(con: sqlite3.Connection, name: str) -> bool:
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (name,),
    ).fetchone()
    return row is not None


def table_columns(con: sqlite3.Connection, name: str) -> set[str]:
    return {row[1] for row in con.execute(f"PRAGMA table_info({name})").fetchall()}


def ms_to_date(value: Any) -> str:
    if not isinstance(value, (int, float)) or value <= 0:
        return "unknown"
    return dt.datetime.fromtimestamp(value / 1000.0, tz=dt.timezone.utc).strftime("%Y-%m-%d")


def age_days(value: Any, now_ms: int) -> int | None:
    if not isinstance(value, (int, float)) or value <= 0:
        return None
    return max(0, int((now_ms - value) / (1000 * 86400)))


def top_level_repo_entries(repo_root: Path) -> set[str]:
    try:
        return {entry.name for entry in repo_root.iterdir()}
    except OSError:
        return set()


def find_missing_repo_paths(content: str, repo_root: Path, top_entries: set[str]) -> list[str]:
    missing: list[str] = []
    seen: set[str] = set()
    for match in PATH_CANDIDATE_RE.finditer(content):
        token = match.group(1).strip(".,:;()[]`\"'")
        if not token or token in seen:
            continue
        if PLACEHOLDER_RE.search(token):
            continue
        if any(token.startswith(prefix) for prefix in NON_REPO_PATH_PREFIXES):
            continue
        if token.startswith("./"):
            token = token[2:]
        first = token.split("/", 1)[0]
        if first not in top_entries:
            continue
        # Skip package-qualified symbol references like go/rpc.VGraphClient or go/crypto.Error
        last = token.rsplit("/", 1)[-1]
        if "." in last:
            stem, ext = last.rsplit(".", 1)
            if ext[:1].isupper() and stem:
                continue
        candidate = repo_root / token
        if not candidate.exists():
            seen.add(token)
            missing.append(token)
    return missing


def content_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9_]{3,}", text.lower())
    return {w for w in words if w not in STOPWORDS}


def find_near_duplicates(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tokenized = [(row, content_tokens(row["content"])) for row in rows]
    pairs: list[dict[str, Any]] = []
    for (a, ta), (b, tb) in itertools.combinations(tokenized, 2):
        if len(ta) < 5 or len(tb) < 5:
            continue
        inter = len(ta & tb)
        if inter < 4:
            continue
        smaller = min(len(ta), len(tb))
        union = len(ta | tb)
        containment = inter / smaller
        jaccard = inter / union
        if jaccard >= 0.42 or (containment >= 0.72 and inter >= 6):
            pairs.append(
                {
                    "a": a["id"],
                    "b": b["id"],
                    "cat_a": a["category"],
                    "cat_b": b["category"],
                    "cross_category": a["category"] != b["category"],
                    "jaccard": round(jaccard, 2),
                    "containment": round(containment, 2),
                }
            )
    pairs.sort(key=lambda item: (item["jaccard"], item["containment"]), reverse=True)
    return pairs[:30]


def inspect_agents_md(repo_root: Path) -> dict[str, Any]:
    path = repo_root / "AGENTS.md"
    if not path.is_file():
        return {"exists": False}
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    headings = [line.strip() for line in lines if line.startswith("#")]
    return {
        "exists": True,
        "path": str(path),
        "lines": len(lines),
        "headings": headings[:20],
    }


def inspect_workspaces(con: sqlite3.Connection, project_path: str) -> dict[str, Any]:
    if not (table_exists(con, "workspaces") and table_exists(con, "workspace_members")):
        return {"supported": False, "workspaces": []}
    ws_rows = con.execute(
        """
        SELECT w.id, w.name, w.share_categories
        FROM workspaces w
        JOIN workspace_members m ON m.workspace_id = w.id
        WHERE m.project_path = ?
        ORDER BY w.id
        """,
        (project_path,),
    ).fetchall()
    result = []
    for ws_id, name, share_categories in ws_rows:
        members = con.execute(
            """
            SELECT project_path, display_name, display_path
            FROM workspace_members
            WHERE workspace_id = ?
            ORDER BY display_name
            """,
            (ws_id,),
        ).fetchall()
        result.append(
            {
                "name": name,
                "share_categories": share_categories,
                "members": [
                    {"project_path": r[0], "display_name": r[1], "display_path": r[2]}
                    for r in members
                ],
            }
        )
    return {"supported": True, "workspaces": result}


def fetch_memories(con: sqlite3.Connection, project_path: str) -> tuple[dict[str, int], list[dict[str, Any]]]:
    cols = table_columns(con, "memories")
    status_counts = dict(
        con.execute(
            "SELECT COALESCE(status, 'unknown'), count(*) FROM memories WHERE project_path = ? GROUP BY status",
            (project_path,),
        ).fetchall()
    )
    select_fields = [
        "id",
        "category",
        "content",
        "scope" if "scope" in cols else "'project' AS scope",
        "shareable" if "shareable" in cols else "0 AS shareable",
        "importance" if "importance" in cols else "NULL AS importance",
        "source_type" if "source_type" in cols else "'unknown' AS source_type",
        "verification_status" if "verification_status" in cols else "'unverified' AS verification_status",
        "seen_count" if "seen_count" in cols else "0 AS seen_count",
        "retrieval_count" if "retrieval_count" in cols else "0 AS retrieval_count",
        "first_seen_at" if "first_seen_at" in cols else "created_at AS first_seen_at",
        "created_at",
        "updated_at" if "updated_at" in cols else "created_at AS updated_at",
    ]
    rows = con.execute(
        f"SELECT {', '.join(select_fields)} FROM memories WHERE project_path = ? AND status = 'active' ORDER BY id",
        (project_path,),
    ).fetchall()
    keys = [
        "id",
        "category",
        "content",
        "scope",
        "shareable",
        "importance",
        "source_type",
        "verification_status",
        "seen_count",
        "retrieval_count",
        "first_seen_at",
        "created_at",
        "updated_at",
    ]
    return status_counts, [dict(zip(keys, row)) for row in rows]


def fetch_notes(con: sqlite3.Connection, project_path: str, now_ms: int) -> list[dict[str, Any]]:
    if not table_exists(con, "notes"):
        return []
    cols = table_columns(con, "notes")
    if "project_path" not in cols:
        return []
    rows = con.execute(
        """
        SELECT id, type, status, content, surface_condition, created_at, updated_at
        FROM notes
        WHERE project_path = ? AND status != 'dismissed'
        ORDER BY updated_at DESC
        """,
        (project_path,),
    ).fetchall()
    notes = []
    for row in rows:
        title = (row[3] or "").splitlines()[0][:100] if row[3] else ""
        notes.append(
            {
                "id": row[0],
                "type": row[1],
                "status": row[2],
                "title": title,
                "surface_condition": row[4],
                "created": ms_to_date(row[5]),
                "updated": ms_to_date(row[6]),
                "age_days": age_days(row[6], now_ms),
            }
        )
    return notes


def fetch_primers(con: sqlite3.Connection, project_path: str) -> list[dict[str, Any]]:
    if not table_exists(con, "primers"):
        return []
    rows = con.execute(
        """
        SELECT id, question, answer, total_support, updated_at
        FROM primers
        WHERE project_path = ? AND status = 'active'
        ORDER BY id
        """,
        (project_path,),
    ).fetchall()
    return [
        {
            "id": r[0],
            "question": (r[1] or "").replace("\n", " ")[:140],
            "answer_len": len(r[2] or ""),
            "support": r[3],
            "updated": ms_to_date(r[4]),
        }
        for r in rows
    ]


def fetch_user_memories(con: sqlite3.Connection) -> list[dict[str, Any]]:
    if not table_exists(con, "user_memories"):
        return []
    rows = con.execute(
        """
        SELECT id, content, updated_at
        FROM user_memories
        WHERE status = 'active'
        ORDER BY id
        """
    ).fetchall()
    return [
        {
            "id": r[0],
            "content": (r[1] or "").replace("\n", " "),
            "updated": ms_to_date(r[2]),
        }
        for r in rows
    ]


def analyze_memories(
    rows: list[dict[str, Any]],
    repo_root: Path,
    now_ms: int,
    zombie_days: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, list[int]]]:
    top_entries = top_level_repo_entries(repo_root)
    cjk_count = sum(1 for row in rows if CJK_RE.search(row["content"]))
    majority_cjk = len(rows) > 0 and (cjk_count / len(rows)) >= 0.5
    flag_index: dict[str, list[int]] = {
        "defensive": [],
        "missing_path": [],
        "version_or_milestone": [],
        "zombie": [],
        "format_or_lang": [],
        "long_or_mapped": [],
    }
    analyzed: list[dict[str, Any]] = []
    for row in rows:
        content = row["content"] or ""
        flags: list[str] = []
        details: dict[str, Any] = {}

        defensive_hits = [name for name, pat in DEFENSIVE_PATTERNS if pat.search(content)]
        if defensive_hits:
            flags.append("defensive")
            details["defensive"] = defensive_hits
            flag_index["defensive"].append(row["id"])

        missing_paths = find_missing_repo_paths(content, repo_root, top_entries)
        if missing_paths:
            flags.append("missing_path")
            details["missing_paths"] = missing_paths
            flag_index["missing_path"].append(row["id"])

        versions = sorted(set(VERSION_MILESTONE_RE.findall(content)))
        if versions:
            flags.append("version_or_milestone")
            details["versions"] = versions
            flag_index["version_or_milestone"].append(row["id"])

        age = age_days(row["first_seen_at"] or row["created_at"], now_ms)
        if (
            (row["retrieval_count"] or 0) == 0
            and row["verification_status"] != "verified"
            and age is not None
            and age >= zombie_days
        ):
            flags.append("zombie")
            details["age_days"] = age
            flag_index["zombie"].append(row["id"])

        fmt_issues: list[str] = []
        if HTML_ENTITY_RE.search(content):
            fmt_issues.append("html_entity")
        if "(none mapped yet)" in content:
            fmt_issues.append("empty_mapped_placeholder")
        has_cjk = bool(CJK_RE.search(content))
        if len(rows) >= 5 and has_cjk != majority_cjk:
            fmt_issues.append("minority_lang")
        if fmt_issues:
            flags.append("format_or_lang")
            details["format_or_lang"] = fmt_issues
            flag_index["format_or_lang"].append(row["id"])

        if len(content) >= 450 or "Mapped files:" in content:
            flags.append("long_or_mapped")
            details["length"] = len(content)
            flag_index["long_or_mapped"].append(row["id"])

        enriched = dict(row)
        enriched["flags"] = flags
        enriched["flag_details"] = details
        enriched["created_date"] = ms_to_date(row["first_seen_at"] or row["created_at"])
        analyzed.append(enriched)

    near_dupes = find_near_duplicates(analyzed)
    dupe_ids = {pair["a"] for pair in near_dupes} | {pair["b"] for pair in near_dupes}
    for row in analyzed:
        if row["id"] in dupe_ids:
            row["flags"].append("near_duplicate")
    return analyzed, near_dupes, flag_index


def format_report(
    *,
    db_path: Path,
    repo_root: Path,
    project_path: str,
    matched_dir: str | None,
    status_counts: dict[str, int],
    all_active: list[dict[str, Any]],
    filtered: list[dict[str, Any]],
    near_dupes: list[dict[str, Any]],
    flag_index: dict[str, list[int]],
    workspace_info: dict[str, Any],
    agents_info: dict[str, Any],
    notes: list[dict[str, Any]],
    primers: list[dict[str, Any]],
    user_memories: list[dict[str, Any]],
    summary_only: bool,
    filters_desc: str,
) -> tuple[str, str]:
    lines: list[str] = []
    lines.append("# Magic Context Memory Inspection (Read-Only)")
    lines.append("")
    lines.append(f"- Database: `{db_path}`")
    lines.append(f"- Repo root: `{repo_root}`")
    lines.append(f"- Project identity: `{project_path}`" + (f" (matched `{matched_dir}`)" if matched_dir else ""))
    if filters_desc:
        lines.append(f"- Filters: {filters_desc}")
    lines.append(
        "- Status counts: "
        + ", ".join(f"{k}={v}" for k, v in sorted(status_counts.items()))
    )
    lines.append(f"- Active memories inspected: {len(all_active)} (shown: {len(filtered)})")

    scope_counts = Counter(r["scope"] for r in all_active)
    cat_counts = Counter(r["category"] for r in all_active)
    src_counts = Counter(f"{r['source_type']}/{r['verification_status']}" for r in all_active)
    lines.append("- Active by scope: " + ", ".join(f"{k}={v}" for k, v in scope_counts.most_common()))
    lines.append("- Active by category: " + ", ".join(f"{k}={v}" for k, v in cat_counts.most_common()))
    lines.append("- Active by source/verify: " + ", ".join(f"{k}={v}" for k, v in src_counts.most_common()))

    lines.append("")
    lines.append("## Workspace & Cross-Project Visibility")
    if not workspace_info["supported"]:
        lines.append("- `workspaces` tables absent in this DB version.")
    elif not workspace_info["workspaces"]:
        lines.append(
            "- Project is not in any configured workspace (`workspaces` empty or unmatched); "
            "`shareable=1` entries currently have no cross-project visibility."
        )
    else:
        for ws in workspace_info["workspaces"]:
            members = ", ".join(f"{m['display_name']} (`{m['project_path']}`)" for m in ws["members"])
            lines.append(
                f"- Workspace **{ws['name']}** (share_categories={ws['share_categories']}): {members}"
            )

    lines.append("")
    lines.append("## Repository AGENTS.md")
    if agents_info["exists"]:
        lines.append(f"- Present: `{agents_info['path']}` ({agents_info['lines']} lines)")
        if agents_info["headings"]:
            lines.append("- Headings: " + " | ".join(agents_info["headings"]))
    else:
        lines.append("- No `AGENTS.md` at repository root.")

    lines.append("")
    lines.append("## Heuristic Pre-Scan Flags (Verify Before Acting)")
    for flag_name, ids in flag_index.items():
        preview = ", ".join(f"#{i}" for i in ids[:40])
        suffix = f" ... (+{len(ids) - 40} more)" if len(ids) > 40 else ""
        lines.append(f"- **{flag_name}** ({len(ids)}): {preview}{suffix}" if ids else f"- **{flag_name}** (0)")

    if near_dupes:
        lines.append(f"- **near_duplicate** ({len(near_dupes)} pairs):")
        for pair in near_dupes:
            cross = " [cross-category]" if pair["cross_category"] else ""
            lines.append(
                f"  - #{pair['a']} ({pair['cat_a']}) <-> #{pair['b']} ({pair['cat_b']}) "
                f"jaccard={pair['jaccard']} containment={pair['containment']}{cross}"
            )
    else:
        lines.append("- **near_duplicate** (0 pairs)")

    lines.append("")
    lines.append("## Companion Stores (Read-Only)")
    if notes:
        lines.append(f"- Project non-dismissed notes ({len(notes)}; also run `ctx_note` read for session notes):")
        for note in notes:
            stale = " [STALE >=30d]" if (note["age_days"] or 0) >= 30 else ""
            cond = f" cond={note['surface_condition']!r}" if note["surface_condition"] else ""
            lines.append(
                f"  - #{note['id']} [{note['type']}/{note['status']}] upd={note['updated']}{stale}{cond}: {note['title']}"
            )
    else:
        lines.append("- Project non-dismissed notes in DB: 0 (still verify via `ctx_note` read).")

    if primers:
        lines.append(f"- Active primers ({len(primers)}, read-only — cannot edit via `ctx_memory`):")
        for p in primers:
            lines.append(f"  - primer #{p['id']} (support={p['support']}, upd={p['updated']}): {p['question']}")
    else:
        lines.append("- Active primers: 0")

    if user_memories:
        lines.append(f"- Active cross-project `user_memories` ({len(user_memories)}, read-only — cannot edit via `ctx_memory`):")
        for um in user_memories:
            lines.append(f"  - user_memory #{um['id']} (upd={um['updated']}): {um['content']}")
    else:
        lines.append("- Active cross-project `user_memories`: 0")

    mem_lines: list[str] = []
    if not summary_only:
        mem_lines.append("# Active Memories")
        mem_lines.append("")
        for row in filtered:
            flags_str = f" flags=[{','.join(row['flags'])}]" if row["flags"] else ""
            share_str = " shareable=1" if row["shareable"] else ""
            header = (
                f"### #{row['id']} [{row['category']}/{row['scope']}{share_str}] "
                f"src={row['source_type']} verify={row['verification_status']} "
                f"seen={row['seen_count']} retr={row['retrieval_count']} "
                f"first={row['created_date']}{flags_str}"
            )
            mem_lines.append(header)
            if row["flag_details"]:
                mem_lines.append(f"signals: {json.dumps(row['flag_details'], ensure_ascii=False)}")
            mem_lines.append(row["content"])
            mem_lines.append("")

    report_text = "\n".join(lines).rstrip() + "\n"
    memories_text = "\n".join(mem_lines).rstrip() + ("\n" if mem_lines else "")
    return report_text, memories_text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only inspection and heuristic pre-scan of Magic Context memories."
    )
    parser.add_argument("--repo", default=".", help="Repository path (default: current directory)")
    parser.add_argument("--project-path", help="Explicit Magic Context project_path override (e.g. git:...)")
    parser.add_argument("--storage-dir", help="Explicit Magic Context storage directory override")
    parser.add_argument("--scope", choices=["project", "ecosystem", "universe"], help="Filter listed memories by scope")
    parser.add_argument(
        "--category",
        choices=["PROJECT_RULES", "ARCHITECTURE", "CONSTRAINTS", "CONFIG_VALUES", "NAMING"],
        help="Filter listed memories by category",
    )
    parser.add_argument("--only-flagged", action="store_true", help="List only memories with heuristic flags")
    parser.add_argument("--summary-only", action="store_true", help="Emit summary and flags without full memory bodies")
    parser.add_argument("--zombie-days", type=int, default=30, help="Min age in days for zombie flag (default: 30)")
    parser.add_argument("--out", help="Write summary.md and memories.md into this directory instead of stdout")
    args = parser.parse_args(argv)

    storage_dir = resolve_storage_dir(args.storage_dir)
    db_path = storage_dir / "context.db"
    if not db_path.is_file():
        print(f"Magic Context database not found: {db_path}", file=sys.stderr)
        return 1

    repo_root, candidates = candidate_repo_dirs(Path(args.repo))
    project_path, matched_dir = resolve_project_identity(storage_dir, candidates, args.project_path)

    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        if not project_path:
            known = con.execute(
                "SELECT project_path, count(*) FROM memories WHERE status='active' GROUP BY project_path ORDER BY count(*) DESC LIMIT 20"
            ).fetchall()
            print(
                f"Could not match {repo_root} in {storage_dir / 'project-identities'}. "
                "Re-run with --project-path <id>. Active projects in DB:",
                file=sys.stderr,
            )
            for pp, count in known:
                print(f"  {pp} ({count} active)", file=sys.stderr)
            return 2

        now_ms = int(dt.datetime.now(tz=dt.timezone.utc).timestamp() * 1000)
        status_counts, active_rows = fetch_memories(con, project_path)
        analyzed, near_dupes, flag_index = analyze_memories(
            active_rows, repo_root, now_ms, args.zombie_days
        )
        workspace_info = inspect_workspaces(con, project_path)
        agents_info = inspect_agents_md(repo_root)
        notes = fetch_notes(con, project_path, now_ms)
        primers = fetch_primers(con, project_path)
        user_memories = fetch_user_memories(con)
    finally:
        con.close()

    filtered = analyzed
    filter_parts: list[str] = []
    if args.scope:
        filtered = [r for r in filtered if r["scope"] == args.scope]
        filter_parts.append(f"scope={args.scope}")
    if args.category:
        filtered = [r for r in filtered if r["category"] == args.category]
        filter_parts.append(f"category={args.category}")
    if args.only_flagged:
        filtered = [r for r in filtered if r["flags"]]
        filter_parts.append("only_flagged=true")

    report_text, memories_text = format_report(
        db_path=db_path,
        repo_root=repo_root,
        project_path=project_path,
        matched_dir=matched_dir,
        status_counts=status_counts,
        all_active=analyzed,
        filtered=filtered,
        near_dupes=near_dupes,
        flag_index=flag_index,
        workspace_info=workspace_info,
        agents_info=agents_info,
        notes=notes,
        primers=primers,
        user_memories=user_memories,
        summary_only=args.summary_only,
        filters_desc=", ".join(filter_parts),
    )

    if args.out:
        out_dir = Path(args.out).expanduser().resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "summary.md").write_text(report_text, encoding="utf-8")
        if memories_text:
            (out_dir / "memories.md").write_text(memories_text, encoding="utf-8")
        print(f"Wrote {out_dir / 'summary.md'}" + (f" and {out_dir / 'memories.md'}" if memories_text else ""))
    else:
        sys.stdout.write(report_text)
        if memories_text:
            sys.stdout.write("\n" + memories_text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
