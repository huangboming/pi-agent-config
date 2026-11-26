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
    transcript = home / ".gemini/antigravity-cli/brain" / conversation_id / ".system_generated/logs/transcript.jsonl"
    # Hooks are shared with the App; only CLI invocations belong to this statusline.
    if payload.get("transcriptPath") != str(transcript):
        return
    invocation = payload.get("invocationNum")
    initial_steps = payload.get("initialNumSteps")
    if type(invocation) is not int or invocation < 0 or type(initial_steps) is not int or initial_steps < 0:
        return
    path = transcript.with_name("statusline-metrics.json")
    if event == "pre":
        write_state(path, {"invocation": invocation, "initial_steps": initial_steps, "started_at": now})
        return

    state = json.loads(path.read_text())
    if state.get("invocation") != invocation or state.get("initial_steps") != initial_steps or "started_at" not in state:
        return
    elapsed = now - state["started_at"]
    response = latest_response(transcript, initial_steps)
    metrics = {}
    if elapsed > 0 and response and response.get("status") == "DONE":
        usage = {
            "input_tokens": response.get("input_tokens"),
            "output_tokens": response.get("output_tokens"),
            "cache_read_input_tokens": response.get("cache_read_tokens"),
        }
        if all(type(value) is int and value >= 0 for value in usage.values()) and usage["output_tokens"] > 0:
            metrics = {"usage": usage, "tps": usage["output_tokens"] / elapsed}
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
