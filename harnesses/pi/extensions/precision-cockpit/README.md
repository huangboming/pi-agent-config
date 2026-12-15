# precision-cockpit

A compact editor and footer for Pi's interactive TUI.

## Features

- Embeds Pi's working status in the editor.
- Shows project/branch, model/thinking level, and optional local-model availability on the left, with context, cache hit rate, output TPS, and GPT quota right-aligned in one footer line.
- Uses subdued labels and values, with accent-colored thinking levels and context warnings above 70% (error above 90%). GPT quota and local-model status keep the upstream extension styling.
- Adapts to narrow terminals by dropping project/branch, then local-model status, then model, then quota; context/cache/TPS has the highest priority and is truncated only when it cannot fit alone.

## Runtime contracts

- Runs only in TUI mode and owns Pi's editor and footer slots; do not combine it with another extension that expects to own either slot.
- Reads the optional `gpt-rate-limits` status published by `gpt-codex` and the optional `local-model` status published by `local-model-status`; it works without either extension.
- Cache hit rate reflects the latest assistant usage after cache activity is observed and is reconstructed from the current session on startup.
- Output TPS is the latest assistant response’s `usage.output / (durationMs / 1000)`, including reasoning tokens reported in output and the full request duration (including time to first token), not a pure decode rate. It updates only when a response ends and is reconstructed from session messages on startup/reload.
- Only `stop`, `length`, and `toolUse` responses with finite positive output tokens and duration produce TPS. An aborted/error response, zero usage, or legacy message without duration clears the value rather than retaining a stale rate. Tool results and compaction usage do not change TPS.
- It exposes no commands, performs no network requests, and persists no state.
