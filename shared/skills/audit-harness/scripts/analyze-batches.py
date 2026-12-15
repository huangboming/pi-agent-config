#!/usr/bin/env python3
"""Delegate audit-harness Step 3 batch scanning to a local OpenAI-compatible model.

Exit codes:
  0: All batches analyzed cleanly; outputs written under <dir>/analysis/.
  1: Invalid arguments or missing input directory/chunks.
  2: Preferred local model is unavailable (caller should fall back to native Step 3).
  3: Partial or total mid-flight failure (caller should cover failed batches natively).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import re
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request

SHARED_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
if str(SHARED_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SHARED_SCRIPTS))

import local_model  # noqa: E402

DEFAULT_MODEL = "local-vllm/deepseek-v4.1-flash"

SYSTEM_PROMPT = """\
You are a read-only conversation log auditor extracting raw, cited evidence from one sanitized batch of Pi and Antigravity CLI (agy) interactive sessions.

Extract every concrete observation across these four lenses:
1. Repeated workflows / task patterns (multi-step cross-repo flows done manually -> candidate shared skills; note if project-specific).
2. User corrections, pushbacks, and behavioral steering (agent mistakes, over-engineering, unverified claims, silent test downgrades, unwanted docs/tests, wrong scope/rollout order, language mismatch -> candidate instruction refinements).
3. Existing skill friction & edge cases (concrete bugs, ID/state confusion, preview friction, missing paths/flags -> candidate targeted skill fixes).
4. Short repeated prompt patterns (high-frequency terse opening prompts with fixed constraints -> candidate prompt templates).

Rules:
- Ground every bullet strictly in the provided batch. Never invent turns, quotes, or file paths.
- Every bullet MUST cite: `[<harness>] <session_short_id> (<YYYY-MM-DD>) Turn #<idx>` plus a brief verbatim quote or concise paraphrase.
- Prefer high recall over aggressive filtering: keep subtle friction and recurring small annoyances; a downstream synthesizer will deduplicate against repository HEAD.
- Group clearly under the four Markdown headings (`## 1. ...` through `## 4. ...`). Write `None observed.` under any heading with no evidence in this batch.
- Keep output concise and factual. Do not propose speculative abstractions or repeat full transcripts.
"""

THINK_BLOCK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL)


def _natural_batch_key(path: Path) -> tuple[int, str]:
    match = re.search(r"(\d+)", path.stem)
    return (int(match.group(1)) if match else sys.maxsize, path.name)


def _extract_message_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        raise ValueError("response root is not a JSON object")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("response contains no choices")
    first = choices[0]
    if not isinstance(first, dict):
        raise ValueError("first choice is not an object")
    message = first.get("message")
    if not isinstance(message, dict):
        raise ValueError("choice contains no message object")
    content = message.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        parts = [
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        ]
        text = "\n".join(parts)
    else:
        raise ValueError("message content is missing")

    cleaned = THINK_BLOCK_RE.sub("", text).strip()
    if not cleaned:
        raise ValueError("empty response content after stripping thinking blocks")
    return cleaned


def analyze_single_batch(
    batch_path: Path,
    endpoint: local_model.EndpointConfig,
    *,
    request_timeout: float,
) -> str:
    batch_text = batch_path.read_text(encoding="utf-8")
    url = local_model.chat_completions_url(endpoint.base_url)
    headers = local_model.build_auth_headers(endpoint)
    headers["Content-Type"] = "application/json"
    headers.setdefault("Accept", "application/json")

    payload = {
        "model": endpoint.model_id,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Batch file: {batch_path.name}\n\n"
                    "Analyze the full batch below and return cited observations across all four lenses.\n\n"
                    f"{batch_text}"
                ),
            },
        ],
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(url, data=body, headers=headers, method="POST")
    opener = local_model.build_opener(url)

    try:
        with opener.open(request, timeout=request_timeout) as response:
            status = getattr(response, "status", 200)
            raw = response.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        code = exc.code
        detail = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace").strip()
            if err_body:
                detail = f": {err_body[:200]}"
        except OSError:
            pass
        finally:
            exc.close()
        raise RuntimeError(f"HTTP {code}{detail}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(local_model._describe_url_error(exc, request_timeout)) from exc

    if status < 200 or status >= 300:
        raise RuntimeError(f"HTTP {status}")

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"invalid JSON response ({exc})") from exc

    return _extract_message_text(data)


def run_batch_analysis(
    extract_dir: Path,
    *,
    model_spec: str = DEFAULT_MODEL,
    concurrency: int = 2,
    probe_timeout: float = 2.0,
    request_timeout: float = 180.0,
    models_file: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    chunks_dir = extract_dir / "chunks"
    if not chunks_dir.is_dir():
        raise FileNotFoundError(f"chunks directory not found: {chunks_dir}")

    batch_files = sorted(chunks_dir.glob("batch_*.md"), key=_natural_batch_key)
    analysis_dir = extract_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    summary_path = analysis_dir / "summary.json"

    if not batch_files:
        summary: dict[str, Any] = {
            "status": "completed",
            "model": model_spec,
            "reason": "no batches to analyze",
            "fallback": None,
            "succeeded": [],
            "failed": [],
        }
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 0, summary

    probe = local_model.probe_model(
        model_spec,
        timeout=probe_timeout,
        models_file=models_file,
    )
    if not probe.ok:
        summary = {
            "status": "unavailable",
            "model": model_spec,
            "reason": probe.reason,
            "fallback": "native",
            "succeeded": [],
            "failed": [{"batch": str(p), "error": probe.reason} for p in batch_files],
        }
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 2, summary

    endpoint = local_model.load_endpoint(model_spec, models_file=models_file)
    for old in analysis_dir.glob("batch_*.md"):
        old.unlink()

    succeeded: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    workers = max(1, min(concurrency, len(batch_files)))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {
            pool.submit(
                analyze_single_batch,
                batch_path,
                endpoint,
                request_timeout=request_timeout,
            ): batch_path
            for batch_path in batch_files
        }
        for future in as_completed(future_map):
            batch_path = future_map[future]
            try:
                content = future.result()
            except Exception as exc:
                failed.append({"batch": str(batch_path), "error": str(exc)})
                continue
            out_path = analysis_dir / batch_path.name
            header = (
                f"# Batch Analysis: {batch_path.name}\n\n"
                f"- **Model:** `{model_spec}`\n"
                f"- **Source:** `{batch_path}`\n\n"
            )
            out_path.write_text(header + content + "\n", encoding="utf-8")
            succeeded.append(
                {
                    "batch": str(batch_path),
                    "output": str(out_path),
                    "chars": len(content),
                }
            )

    succeeded.sort(key=lambda item: _natural_batch_key(Path(item["batch"])))
    failed.sort(key=lambda item: _natural_batch_key(Path(item["batch"])))

    status = "completed" if not failed else ("partial" if succeeded else "failed")
    summary = {
        "status": status,
        "model": model_spec,
        "reason": "all batches analyzed" if not failed else f"{len(failed)}/{len(batch_files)} batches failed",
        "fallback": None if not failed else "native_for_failed_batches",
        "succeeded": succeeded,
        "failed": failed,
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return (0 if not failed else 3), summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Analyze extracted audit-harness batches with a local OpenAI-compatible model."
    )
    parser.add_argument(
        "--dir",
        type=Path,
        required=True,
        help="Output directory produced by extract-sessions.py",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Local provider/model identifier (default: {DEFAULT_MODEL})",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=2,
        help="Max concurrent batch requests to the local server (default: 2)",
    )
    parser.add_argument(
        "--probe-timeout",
        type=float,
        default=2.0,
        help="Preflight /models probe timeout in seconds (default: 2.0)",
    )
    parser.add_argument(
        "--request-timeout",
        type=float,
        default=180.0,
        help="Per-batch /chat/completions timeout in seconds (default: 180.0)",
    )
    parser.add_argument(
        "--models-file",
        type=Path,
        default=None,
        help="Override Pi models.json path",
    )
    args = parser.parse_args(argv)

    if args.concurrency < 1:
        parser.error("--concurrency must be at least 1")
    if args.probe_timeout <= 0 or args.request_timeout <= 0:
        parser.error("timeouts must be positive")

    try:
        code, summary = run_batch_analysis(
            args.dir,
            model_spec=args.model,
            concurrency=args.concurrency,
            probe_timeout=args.probe_timeout,
            request_timeout=args.request_timeout,
            models_file=args.models_file,
        )
    except FileNotFoundError as exc:
        print(f"analyze-batches: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if code == 2:
        print(
            f"Status: unavailable ({summary['model']}: {summary['reason']}). "
            "Fall back to native Step 3 (agy: parallel read-only research subagents; "
            "pi: read chunks/batch_*.md directly).",
            file=sys.stderr,
        )
    elif code == 3:
        failed_names = ", ".join(Path(item["batch"]).name for item in summary["failed"])
        print(
            f"Status: {summary['status']} ({summary['reason']}). "
            f"Use succeeded analysis/batch_*.md files and cover failed batches natively: {failed_names}",
            file=sys.stderr,
        )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
