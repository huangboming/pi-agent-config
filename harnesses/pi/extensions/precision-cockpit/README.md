# precision-cockpit

A compact editor, footer, and 1-line tool-call renderer for Pi's interactive TUI.

## Features

- Embeds Pi's working status in the editor.
- Shows project/branch, model/thinking level, and optional local-model availability on the left, with context, cache hit rate, output TPS (`t/s`), and GPT quota right-aligned in one footer line separated by muted vertical dividers (`│`).
- Uses subdued labels and values, with semantic thinking-level colors (`dim` for off/minimal/low/medium, `accent` for high, and `thinkingXhigh`/`thinkingMax` for elevated levels) and context warnings above 70% (error above 90%). GPT quota and local-model status keep the upstream extension styling.
- Adapts to narrow terminals by dropping project/branch, then local-model status, then model, then quota; context/cache/TPS has the highest priority and is truncated only when it cannot fit alone.
- Compacts all non-interactive tools (`codemode`, built-in tools, `todo`, and third-party/MCP tools such as `ctx_*` and `web_*`) into indented single-line rows behind a quiet left rail (`│`) without outer padding boxes when collapsed (`renderShell: "self"`), keeping flush-left assistant messages visually prominent. Failed calls surface a compact 2–3 line error preview underneath, and pressing `Ctrl+O` (or clicking a row) expands to each tool's native renderer.
- Omits the collapsed thinking placeholder line (empty hidden-thinking label) when `hideThinkingBlock` is enabled; `Ctrl+T` still toggles expanding thinking blocks.

## Runtime contracts

- Runs only in TUI mode and owns Pi's editor and footer slots; do not combine it with another extension that expects to own either slot.
- Registers a `registerToolRenderer` resolver that passes `questionnaire` through untouched and delegates to each compacted tool's original renderer when expanded, without altering tool execution or schemas.
- Reads the optional `gpt-rate-limits` status published by `gpt-codex` and the optional `local-model` status published by `local-model-status`; it works without either extension.
- Cache hit rate reflects the latest assistant usage after cache activity is observed and is reconstructed from the current session on startup.
- Output TPS is the latest assistant response’s `usage.output / (durationMs / 1000)`, including reasoning tokens reported in output and the full request duration (including time to first token), not a pure decode rate. It updates only when a response ends and is reconstructed from session messages on startup/reload.
- Only `stop`, `length`, and `toolUse` responses with finite positive output tokens and duration produce TPS. An aborted/error response, zero usage, or legacy message without duration clears the value rather than retaining a stale rate. Tool results and compaction usage do not change TPS.
- It exposes no commands, performs no network requests, and persists no state.
