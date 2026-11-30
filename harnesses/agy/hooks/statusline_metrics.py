#!/usr/bin/env python3
"""Measure the latest CLI model invocation without retaining transcript content."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

CONVERSATION_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def write_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
            temporary = stream.name
            json.dump(state, stream)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def latest_response(path, initial_num_steps):
    response = None
    with path.open() as stream:
        for line in stream:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if (isinstance(entry, dict) and entry.get("type") == "PLANNER_RESPONSE"
                    and type(entry.get("step_index")) is int
                    and entry["step_index"] >= initial_num_steps):
                response = entry
    return response


def record(payload, event, *, home, now):
    conversation_id = payload.get("conversationId", "")
    if not isinstance(conversation_id, str) or not CONVERSATION_ID.fullmatch(conversation_id):
        return
    logs = home / ".gemini/antigravity-cli/brain" / conversation_id / ".system_generated/logs"
    transcript_path = payload.get("transcriptPath")
    # Hooks are shared with the App; only CLI session transcripts belong to this statusline.
    if transcript_path not in (str(logs / "transcript.jsonl"), str(logs / "transcript_full.jsonl")):
        return
    transcript = Path(transcript_path)
    invocation = payload.get("invocationNum")
    initial_steps = payload.get("initialNumSteps")
    if type(invocation) is not int or invocation < 0 or type(initial_steps) is not int or initial_steps < 0:
        return
    path = transcript.with_name("statusline-metrics.json")
    try:
        state = json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        state = {}
    if not isinstance(state, dict):
        state = {}
    if event == "pre":
        state.update({"invocation": invocation, "initial_steps": initial_steps, "started_at": now})
        write_state(path, state)
        return

    if state.get("invocation") != invocation or state.get("initial_steps") != initial_steps or "started_at" not in state:
        return
    elapsed = now - state["started_at"]
    try:
        response = latest_response(transcript, initial_steps)
    except OSError:
        response = None
    metrics = {}
    if elapsed > 0 and response and response.get("status") == "DONE":
        output_tokens = response.get("output_tokens")
        if type(output_tokens) is int and output_tokens > 0:
            metrics = {"tps": output_tokens / elapsed}
    write_state(path, metrics)


def main():
    try:
        event = sys.argv[1]
        if event in {"pre", "post"}:
            record(json.load(sys.stdin), event, home=Path.home(), now=time.monotonic())
    except (IndexError, AttributeError, OSError, TypeError, ValueError):
        pass
    # Telemetry must never inject steps, gate execution, or fail a hook.
    print("{}")


if __name__ == "__main__":
    main()
