#!/usr/bin/env python3
"""Read-only extractor for recent Pi and Antigravity CLI (agy) conversation logs.

Reads only transcript/session JSONL files, redacts common secret patterns,
filters out automated child-worker sessions and pre-cutoff turns, and writes
balanced Markdown batches for full-coverage review.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SECRET_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{12,}", re.I),
    re.compile(r"\b(sk-[A-Za-z0-9_\-]{12,})\b"),
    re.compile(r"\b(gh[pousr]_[A-Za-z0-9_]{12,})\b"),
    re.compile(r"\b(tk_[A-Za-z0-9_\-]{12,})\b"),
    re.compile(r"\b(AIza[A-Za-z0-9_\-]{16,})\b"),
    re.compile(
        r"\b(eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})\b"
    ),
]

AUTO_WORKER_PREFIXES = (
    "# Review target",
    "# Test target",
    "# Red-team target",
    "# Stage",
    "# Task",
    "# Context",
    "You are ",
    "Review target",
    "Repository:",
)


def redact(text: str) -> str:
    if not text:
        return ""
    for pat in SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    return text


def normalize_timestamp(ts: Any) -> str:
    if ts is None or ts == "":
        return ""
    s = str(ts).strip()
    if s.isdigit():
        val = int(s)
        if val > 10_000_000_000:
            val = val / 1000.0
        return dt.datetime.fromtimestamp(val, tz=dt.timezone.utc).isoformat()
    return s


def clean_agy_user_content(content: str) -> str:
    if not content:
        return ""
    m = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", content, re.S)
    if m:
        return redact(m.group(1).strip())
    cleaned = re.sub(
        r"<ADDITIONAL_METADATA>.*?</ADDITIONAL_METADATA>", "", content, flags=re.S
    )
    cleaned = re.sub(
        r"<USER_SETTINGS_CHANGE>.*?</USER_SETTINGS_CHANGE>", "", cleaned, flags=re.S
    )
    return redact(cleaned.strip())


def extract_pi_text(content: Any) -> str:
    if isinstance(content, str):
        return redact(content.strip())
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                kind = item.get("type")
                if kind == "text" and isinstance(item.get("text"), str):
                    parts.append(item["text"])
                elif kind == "image":
                    parts.append("[image]")
        return redact("\n".join(p.strip() for p in parts if p and p.strip()))
    return ""


def parse_agy_session(conv_dir: Path, cutoff_epoch: float) -> dict[str, Any] | None:
    transcript = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
    if not transcript.is_file():
        return None
    st = transcript.stat()
    if st.st_mtime < cutoff_epoch:
        return None

    turns: list[dict[str, Any]] = []
    timestamps: list[str] = []
    project_candidates: Counter[str] = Counter()
    skills_used: Counter[str] = Counter()
    models: Counter[str] = Counter()

    last_assistant = ""
    pending_turn: dict[str, Any] | None = None

    with transcript.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue

            ts = normalize_timestamp(ev.get("created_at"))
            if ts:
                timestamps.append(ts)
            if ev.get("model"):
                models[str(ev["model"])] += 1

            for tc in ev.get("tool_calls") or []:
                args = tc.get("args") or {}
                if isinstance(args, dict):
                    for key in ("Path", "Cwd", "CommandLine"):
                        val = str(args.get(key, ""))
                        m = re.search(r"/GitHub/([^/\s\"']+)", val)
                        if m:
                            project_candidates[m.group(1)] += 1
                        m2 = re.search(r"/shared/skills/([A-Za-z0-9][A-Za-z0-9_-]*)/SKILL\.md", val)
                        if m2:
                            skills_used[m2.group(1)] += 1

            ev_type = ev.get("type")
            source = ev.get("source")
            if ev_type == "USER_INPUT" and source == "USER_EXPLICIT":
                text = clean_agy_user_content(ev.get("content", ""))
                if not text:
                    continue
                pending_turn = {
                    "harness": "agy",
                    "session_id": conv_dir.name,
                    "turn_idx": len(turns),
                    "timestamp": ts,
                    "text": text,
                    "prev_assistant": last_assistant[:240],
                    "next_assistant": "",
                    "next_tools": [],
                }
                turns.append(pending_turn)
            elif ev_type == "PLANNER_RESPONSE" and source == "MODEL":
                content = redact((ev.get("content") or "").strip())
                tool_names = [
                    str(tc.get("name"))
                    for tc in (ev.get("tool_calls") or [])
                    if tc.get("name")
                ]
                if pending_turn is not None:
                    if tool_names:
                        pending_turn["next_tools"].extend(tool_names)
                    if content:
                        joined = (
                            f"{pending_turn['next_assistant']} | {content}"
                            if pending_turn["next_assistant"]
                            else content
                        )
                        pending_turn["next_assistant"] = joined[:320]
                if content:
                    last_assistant = content

    if not turns:
        return None

    project = project_candidates.most_common(1)[0][0] if project_candidates else "unknown"
    for t in turns:
        t["project"] = project

    return {
        "meta": {
            "harness": "agy",
            "session_id": conv_dir.name,
            "project": project,
            "mtime": dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            "start_time": timestamps[0] if timestamps else "",
            "end_time": timestamps[-1] if timestamps else "",
            "user_turn_count": len(turns),
            "skills_used": dict(skills_used),
            "models": dict(models),
            "first_user_msg": turns[0]["text"][:240],
        },
        "turns": turns,
    }


def parse_pi_session(path: Path, pi_root: Path, cutoff_epoch: float) -> dict[str, Any] | None:
    st = path.stat()
    if st.st_mtime < cutoff_epoch:
        return None

    cwd = ""
    session_id = path.stem
    timestamps: list[str] = []
    turns: list[dict[str, Any]] = []
    skills_used: Counter[str] = Counter()
    models: Counter[str] = Counter()

    last_assistant = ""
    pending_turn: dict[str, Any] | None = None

    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue

            ts = normalize_timestamp(ev.get("timestamp") or ev.get("createdAt"))
            if ts:
                timestamps.append(ts)

            ev_type = ev.get("type")
            if ev_type == "session":
                if ev.get("cwd"):
                    cwd = str(ev["cwd"])
                if ev.get("id"):
                    session_id = str(ev["id"])
            elif ev_type == "model_change":
                m = ev.get("modelId") or ev.get("model")
                if m:
                    models[str(m)] += 1
            elif ev_type == "message":
                msg = ev.get("message") or {}
                role = msg.get("role")
                if msg.get("model"):
                    models[str(msg["model"])] += 1
                if role == "user":
                    text = extract_pi_text(msg.get("content"))
                    if not text:
                        continue
                    msg_ts = normalize_timestamp(ts or msg.get("timestamp"))
                    pending_turn = {
                        "harness": "pi",
                        "session_id": session_id,
                        "turn_idx": len(turns),
                        "timestamp": msg_ts,
                        "text": text,
                        "prev_assistant": last_assistant[:240],
                        "next_assistant": "",
                        "next_tools": [],
                    }
                    turns.append(pending_turn)
                elif role == "assistant":
                    content = msg.get("content")
                    text = extract_pi_text(content)
                    tool_names: list[str] = []
                    if isinstance(content, list):
                        for item in content:
                            if isinstance(item, dict) and item.get("type") in (
                                "toolCall",
                                "tool_use",
                                "tool-call",
                            ):
                                tn = item.get("name") or item.get("toolName") or ""
                                if tn:
                                    tool_names.append(str(tn))
                                args = item.get("arguments") or item.get("input") or {}
                                if isinstance(args, dict):
                                    arg_s = json.dumps(args, ensure_ascii=False)
                                    for sm in re.findall(
                                        r"/shared/skills/([A-Za-z0-9][A-Za-z0-9_-]*)/SKILL\.md", arg_s
                                    ):
                                        skills_used[sm] += 1
                    if pending_turn is not None:
                        if tool_names:
                            pending_turn["next_tools"].extend(tool_names)
                        if text:
                            joined = (
                                f"{pending_turn['next_assistant']} | {text}"
                                if pending_turn["next_assistant"]
                                else text
                            )
                            pending_turn["next_assistant"] = joined[:320]
                    if text:
                        last_assistant = text

    if not turns:
        return None

    project = Path(cwd).name if cwd else (path.parent.name or "unknown")
    for t in turns:
        t["project"] = project

    return {
        "meta": {
            "harness": "pi",
            "session_id": session_id,
            "file": str(path.relative_to(pi_root)),
            "project": project,
            "mtime": dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            "start_time": timestamps[0] if timestamps else "",
            "end_time": timestamps[-1] if timestamps else "",
            "user_turn_count": len(turns),
            "skills_used": dict(skills_used),
            "models": dict(models),
            "first_user_msg": turns[0]["text"][:240],
        },
        "turns": turns,
    }


def is_automated_session(meta: dict[str, Any]) -> bool:
    first = meta.get("first_user_msg", "").strip()
    return any(first.startswith(prefix) for prefix in AUTO_WORKER_PREFIXES)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract sanitized recent Pi and agy conversation batches."
    )
    parser.add_argument("--days", type=int, default=14, help="Lookback window in days (default: 14)")
    parser.add_argument("--batches", type=int, default=4, help="Minimum number of Markdown batches (default: 4)")
    parser.add_argument(
        "--max-batch-kb",
        type=int,
        default=96,
        help="Target maximum batch size in KiB before auto-splitting (default: 96; 0 disables size cap)",
    )
    parser.add_argument(
        "--harness",
        choices=("all", "pi", "agy"),
        default="all",
        help="Which harness logs to extract (default: all)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output directory (defaults to a fresh /tmp/audit-harness-* directory)",
    )
    parser.add_argument(
        "--exclude-session",
        action="append",
        default=[],
        help="Session or conversation ID to exclude (repeatable)",
    )
    parser.add_argument(
        "--agy-dir",
        type=Path,
        default=Path.home() / ".gemini/antigravity-cli/brain",
        help="Override agy brain directory",
    )
    parser.add_argument(
        "--pi-dir",
        type=Path,
        default=Path.home() / ".pi/agent/sessions",
        help="Override Pi sessions directory",
    )
    args = parser.parse_args()
    if args.batches < 1:
        parser.error("--batches must be at least 1")
    if args.max_batch_kb < 0:
        parser.error("--max-batch-kb must be >= 0")

    now = time.time()
    cutoff_epoch = now - args.days * 86400
    cutoff_iso = dt.datetime.fromtimestamp(cutoff_epoch, tz=dt.timezone.utc).isoformat()
    excluded = set(args.exclude_session)

    out_dir = (
        args.out
        if args.out is not None
        else Path(tempfile.mkdtemp(prefix="audit-harness-"))
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    chunks_dir = out_dir / "chunks"
    chunks_dir.mkdir(exist_ok=True)
    for old in chunks_dir.glob("*.md"):
        old.unlink()

    sessions_meta: list[dict[str, Any]] = []
    all_turns: list[dict[str, Any]] = []
    stats: dict[str, Any] = {
        "now": dt.datetime.fromtimestamp(now).isoformat(timespec="seconds"),
        "cutoff": dt.datetime.fromtimestamp(cutoff_epoch).isoformat(timespec="seconds"),
        "days": args.days,
        "agy_total_files": 0,
        "agy_recent_sessions": 0,
        "pi_total_files": 0,
        "pi_recent_sessions": 0,
        "automated_sessions_skipped": 0,
        "dropped_pre_cutoff_turns": 0,
        "interactive_sessions": 0,
        "interactive_turns": 0,
        "out_dir": str(out_dir),
    }

    if args.harness in ("all", "agy") and args.agy_dir.is_dir():
        for conv_dir in sorted(args.agy_dir.iterdir()):
            if not conv_dir.is_dir() or conv_dir.name in excluded:
                continue
            tr = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
            if not tr.is_file():
                continue
            stats["agy_total_files"] += 1
            parsed = parse_agy_session(conv_dir, cutoff_epoch)
            if parsed:
                stats["agy_recent_sessions"] += 1
                sessions_meta.append(parsed["meta"])
                all_turns.extend(parsed["turns"])

    if args.harness in ("all", "pi") and args.pi_dir.is_dir():
        for path in sorted(args.pi_dir.rglob("*.jsonl")):
            if not path.is_file():
                continue
            stats["pi_total_files"] += 1
            parsed = parse_pi_session(path, args.pi_dir, cutoff_epoch)
            if parsed and parsed["meta"]["session_id"] not in excluded:
                stats["pi_recent_sessions"] += 1
                sessions_meta.append(parsed["meta"])
                all_turns.extend(parsed["turns"])

    meta_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    auto_keys: set[tuple[str, str]] = set()
    for m in sessions_meta:
        key = (m["harness"], m["session_id"])
        meta_by_key[key] = m
        if is_automated_session(m):
            auto_keys.add(key)

    stats["automated_sessions_skipped"] = len(auto_keys)

    by_session: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for t in all_turns:
        key = (t["harness"], t["session_id"])
        if key in auto_keys:
            continue
        ts = t.get("timestamp", "")
        if ts and ts < cutoff_iso:
            stats["dropped_pre_cutoff_turns"] += 1
            continue
        by_session[key].append(t)

    ordered_keys = sorted(
        by_session.keys(), key=lambda k: meta_by_key[k]["mtime"], reverse=True
    )
    stats["interactive_sessions"] = len(ordered_keys)
    stats["interactive_turns"] = sum(len(by_session[k]) for k in ordered_keys)
    stats["interactive_by_harness"] = dict(Counter(k[0] for k in ordered_keys))
    stats["interactive_by_project"] = dict(
        Counter(meta_by_key[k]["project"] for k in ordered_keys)
    )

    rendered: list[str] = []
    for k in ordered_keys:
        m = meta_by_key[k]
        sturns = by_session[k]
        lines = [
            "====================================================================",
            (
                f"SESSION [{m['harness']}] {m['session_id'][:8]} | {m['mtime']} | "
                f"project={m['project']} | turns={len(sturns)}/{m['user_turn_count']} | "
                f"models={m['models']} | skills={m['skills_used']}"
            ),
            "====================================================================",
        ]
        for t in sturns:
            ts = t["timestamp"][:16] if t["timestamp"] else ""
            text = t["text"]
            if len(text) > 1200:
                text = (
                    text[:800]
                    + f"\n... [TRUNCATED {len(text) - 1000} chars] ...\n"
                    + text[-200:]
                )
            tools = ",".join(dict.fromkeys(t["next_tools"]))[:100]
            next_a = (t["next_assistant"] or "").replace("\n", " ")[:180]
            lines.append(f"--- Turn #{t['turn_idx']} ({ts}) ---")
            lines.append(text)
            if tools or next_a:
                lines.append(f"  [agent -> tools=({tools}) | reply={next_a}]")
        rendered.append("\n".join(lines))

    max_batch_bytes = args.max_batch_kb * 1024 if args.max_batch_kb > 0 else 0
    total_bytes = sum(len(s.encode("utf-8")) for s in rendered)
    if rendered:
        desired = args.batches
        if max_batch_bytes > 0:
            desired = max(desired, (total_bytes + max_batch_bytes - 1) // max_batch_bytes)
        num_batches = min(desired, len(rendered))
    else:
        num_batches = 1
    target = total_bytes / num_batches if num_batches else 1

    batches: list[list[str]] = [[]]
    cur = 0
    for idx, block in enumerate(rendered):
        sz = len(block.encode("utf-8"))
        remaining_blocks = len(rendered) - idx
        remaining_needed = num_batches - len(batches)
        exceeds_cap = max_batch_bytes > 0 and cur + sz > max_batch_bytes
        exceeds_target = len(batches) < num_batches and cur + sz > target * 1.15
        must_split_for_count = remaining_needed >= remaining_blocks
        if batches[-1] and (exceeds_cap or exceeds_target or must_split_for_count):
            batches.append([])
            cur = 0
        batches[-1].append(block)
        cur += sz

    batch_info = []
    for i, b in enumerate(batches, 1):
        if not b:
            continue
        out = chunks_dir / f"batch_{i}.md"
        content = "\n\n".join(b) + "\n"
        out.write_text(content, encoding="utf-8")
        batch_info.append(
            {
                "file": str(out),
                "sessions": len(b),
                "lines": content.count("\n"),
                "bytes": len(content.encode("utf-8")),
            }
        )
    stats["batches"] = batch_info

    sessions_meta.sort(key=lambda x: x["mtime"], reverse=True)
    (out_dir / "stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "index.json").write_text(
        json.dumps(sessions_meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
