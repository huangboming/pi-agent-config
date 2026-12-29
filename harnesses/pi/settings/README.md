# Managed Pi Settings

This directory is the version-controlled source for the Pi preferences, keybindings, and non-secret extension configuration applied by [`scripts/setup.sh`](../../../scripts/setup.sh). You do not need to copy these files manually.

The non-`packages` entries in [`settings.json`](settings.json) are deeply merged into `~/.pi/agent/settings.json`. Unmanaged nested fields are preserved; managed arrays such as `enabledModels` replace their runtime values.

## Model and thinking defaults

| Setting | Managed value | Effect |
| --- | --- | --- |
| `defaultProvider` | `openai-codex` | Uses the ChatGPT subscription provider for new sessions. |
| `defaultModel` | `gpt-6.3-astra` | Selects GPT-6.3 Astra for new sessions. |
| `defaultThinkingLevel` | `medium` | Sets the default thinking level for new sessions. |
| `enabledModels` | `openai-codex/gpt-6.3-astra`, `local-vllm/deepseek-v4.1-flash` | Defines the startup candidates and `Ctrl+P` model-cycling scope. |

CLI options and project settings can override these defaults. Per-model `modelThinkingLevels` entries take precedence over `defaultThinkingLevel`. Resuming an existing session restores its saved model and thinking level.

Keep the default model in `enabledModels`; otherwise a new session starts with the first available scoped model. Other models remain selectable through `/model`.

## TUI preferences

| Setting | Managed value | Effect |
| --- | --- | --- |
| `theme` | `precision-cockpit-light/precision-cockpit-dark` | Uses the matching Precision Cockpit theme for the terminal's light or dark appearance. |
| `treeFilterMode` | `user-only` | Opens `/tree` showing user messages by default; other filters remain available in the tree view. |
| `hideThinkingBlock` | `true` | Collapses thinking blocks to a single `Thinking...` line by default. Clicking that line expands one block for the current view; `Ctrl+T` toggles all blocks and saves the new default. |
| `collapseChangelog` | `true` | Shows a condensed changelog after Pi updates. |
| `fullscreenExitOutput` | `resume-hint` | Prints only the resume hint when fullscreen mode exits instead of replaying the transcript into terminal scrollback. |
| `fullscreenWheelScrollLines` | `3` | Scrolls three transcript lines per mouse-wheel event in fullscreen mode. |
| `terminal.showTerminalProgress` | `true` | Shows a working indicator in the tab bar of terminals that support OSC 9;4. |

`quietStartup` is managed as an explicit removal so Pi uses its default startup display. First removal of an existing value requires takeover confirmation.

## Tool selection

| Setting | Managed value | Effect |
| --- | --- | --- |
| `defaultTools` | `["+codemode"]` | Enables `codemode` alongside Pi's default active tool set. |
| `codemode.mode` | `"only"` | Routes active built-in and extension tools (such as `read`, `bash`, `edit`, and `write`) through `codemode` scripts instead of exposing them directly, reducing sequential tool-call round-trips and raw context dumps. |

Model-only tools such as `todo` and `questionnaire` remain directly callable at the top level in `only` mode. Unmanaged sibling fields under `codemode` are preserved.

## Extensions

### Bundled extensions

`harnesses/pi/` is registered as a local private Pi package. Its manifest loads the following extensions through the existing `extensions` directory selection; no separate package installation or extra settings are needed. Setup removes the legacy checkout-root package registration after takeover confirmation.

| Extension | Purpose | Entry point and boundaries |
| --- | --- | --- |
| [`gpt-codex`](../extensions/gpt-codex/README.md) | Session-scoped ChatGPT account selection and subscription quota display. | `/gpt-codex` manages accounts and quota refresh. Only Pi's `openai-codex` subscription OAuth flow is supported; credentials stay outside the repository. |
| [`local-model-status`](../extensions/local-model-status/README.md) | Lightweight `local-vllm/deepseek-v4.1-flash` availability probe and footer indicator. | `/local` refreshes and reports status immediately; background probes run on startup, every 3 minutes, and when switching to/from `local-vllm`. Hidden while offline on non-local models. |
| [`precision-cockpit`](../extensions/precision-cockpit/README.md) | Compact editor, single-line footer (model/thinking, context, cache hit rate, output TPS, optional GPT quota, optional local-model indicator), recessed 1-line collapsed tool rendering (`codemode`, built-in, `todo`, and third-party/MCP tools), and empty hidden-thinking placeholder. | Automatic in TUI mode; owns the editor and footer slots and wraps tool rendering via `registerToolRenderer` (passing `questionnaire` through; `Ctrl+O` or click expands to each tool's native view; `Ctrl+T` expands thinking blocks). |
| [`todo`](../extensions/todo/README.md) | Branch-aware execution steps for the current task. | The `todo` model tool manages steps; `/todos` displays them. Vikunja remains the source of truth for backlog and delivery status. |
| [`questionnaire`](../extensions/questionnaire/README.md) | Interactive single-choice or free-text decision UI. | The `questionnaire` model tool batches 2–4 independent questions per call and asks dependent forks one at a time. TUI-only, top-level only (never via `codemode`), with no slash command. |

`todo` and `questionnaire` are adapted official Pi examples. Both run sequentially and are model-only, so they stay directly callable even when codemode is enabled. Run `/reload` after changing loaded extensions.

### Third-party packages

The `packages` array in [`settings.json`](settings.json) declares these extensions:

| Package source | Purpose | Entry points |
| --- | --- | --- |
| `npm:@cortexkit/pi-magic-context` | Long-session context management, searchable cross-session project memories, deferred notes, and background history/memory maintenance. | Agent tools such as `ctx_search`, `ctx_memory`, `ctx_note`, `ctx_expand`, and `ctx_reduce`; `/ctx-status` inspects current state. Managed defaults are in `extensions/magic-context.jsonc`. |
| `npm:pi-web-access` | Web search, source checking, and fetching pages, repositories, PDFs, images, and videos. | Agent tools `web_enable`, `web_search`, `source_check`, `fetch_content`, and `get_search_content`. Managed defaults are in `extensions/web-search.json`. |
| `npm:@narumitw/pi-btw` | Temporary side conversations without adding their exchanges to the main conversation by default. | `/btw` opens the manager; `/btw <question>` starts a side thread. TUI-only; selected results return to the main editor only on request, and side threads do not execute tools. |

Versions are deliberately omitted so the packages can track current releases alongside Pi. Setup installs missing packages, but does not proactively update installed ones. Run `pi update --extensions` to explicitly update them. Package-specific local settings, credentials, and conversation data remain outside the repository unless explicitly managed below.

## Bundled skills

`harnesses/pi/package.json` loads Pi-native skills from `harnesses/pi/skills/` alongside bundled extensions and themes:

- [`curate-memory`](../skills/curate-memory/SKILL.md): Audits, verifies, rewrites, deduplicates, and cleans up a project's Magic Context memories and notes against the live repository using a read-only SQLite inspector (`scripts/inspect_memories.py`) and `ctx_memory`/`ctx_note` mutations.

## Fullscreen keybindings

[`keybindings.json`](keybindings.json) adds four fullscreen navigation shortcuts:

| Action | Shortcut | Effect |
| --- | --- | --- |
| `tui.altScreen.halfPageUp` | `Ctrl+Alt+U` | Scrolls up half a page. |
| `tui.altScreen.halfPageDown` | `Ctrl+Alt+D` | Scrolls down half a page. |
| `tui.altScreen.lineUp` | `Alt+K` | Scrolls up one line. |
| `tui.altScreen.lineDown` | `Alt+J` | Scrolls down one line. |

Only these actions are overridden. Pi's other default keybindings remain unchanged.

## Managed extension configuration

[`extensions/web-search.json`](extensions/web-search.json) is deeply merged into `~/.pi/agent/web-search.json`. It allows the `198.18.0.0/15` synthetic range used by TUN/fake-IP proxies such as Surge, so `pi-web-access` can fetch public hosts resolved through that range, and sets `fetchContent.curl` to `curl_chrome146` so direct page fetches use browser-like TLS instead of Node's fetch. `curl-impersonate` is declared in the workbench manifest. Other local fields—including credentials and unrelated `ssrf` or `fetchContent` options—are preserved.

[`extensions/magic-context.jsonc`](extensions/magic-context.jsonc) is deeply merged into `~/.config/cortexkit/magic-context.jsonc`. It enables Magic Context, selects `openai/gpt-6.1-terra` for Pi's historian and dreamer with `local-vllm/deepseek-v4.1-flash` as their fallback when the primary model is unavailable, uses the local q8 `Xenova/paraphrase-multilingual-MiniLM-L12-v2` embedding model, and indexes up to 2,000 non-merge commits from each project's last 365 days. Host-specific OpenCode and OMP settings and other unrelated local fields are preserved; setup removes the obsolete `sidekick` block that Magic Context 0.47 no longer supports.

Only non-secret shared defaults belong in this directory. Keep credentials and machine-specific account data in the runtime file or environment variables.

## Applying changes

From the repository root, run:

```bash
./scripts/setup.sh --harness pi
```

Setup preserves unrelated runtime settings, keybindings, and extension configuration while synchronizing the entries managed here. First takeover requires confirmation; subsequently removed managed fields are retracted using local ownership records. Shared skill paths, MCP connection entries, and composed instructions are generated from `../resources.json` and `shared/`, not duplicated in this directory. Native MCP policy is declared in `mcp.json`. Run `/reload` in Pi afterward.
