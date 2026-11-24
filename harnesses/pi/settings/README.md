# Managed Pi Settings

This directory is the version-controlled source for the Pi preferences, keybindings, and non-secret extension configuration applied by [`scripts/setup.sh`](../../../scripts/setup.sh). You do not need to copy these files manually.

The non-`packages` entries in [`settings.json`](settings.json) are deeply merged into `~/.pi/agent/settings.json`. Unmanaged nested fields are preserved; managed arrays such as `enabledModels` replace their runtime values.

## Model and thinking defaults

| Setting | Managed value | Effect |
| --- | --- | --- |
| `defaultProvider` | `openai-codex` | Uses the ChatGPT subscription provider for new sessions. |
| `defaultModel` | `gpt-6.1-sol` | Selects GPT-6.1 Sol for new sessions. |
| `defaultThinkingLevel` | `xhigh` | Sets the default thinking level for new sessions. |
| `enabledModels` | `openai-codex/gpt-6.1-sol`, `local-vllm/deepseek-v4.1-flash` | Defines the startup candidates and `Ctrl+P` model-cycling scope. |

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

`defaultTools` is managed as `["+codemode"]`, enabling codemode alongside Pi's default tools rather than replacing them.

`codemode.mode` is intentionally not managed. Its default `on` mode keeps `read`, `bash`, `edit`, and `write` directly callable; tools are not forced through codemode as they would be in `only` mode.

## Fullscreen keybindings

[`keybindings.json`](keybindings.json) adds four fullscreen navigation shortcuts:

| Action | Shortcut | Effect |
| --- | --- | --- |
| `tui.altScreen.halfPageUp` | `Ctrl+Alt+U` | Scrolls up half a page. |
| `tui.altScreen.halfPageDown` | `Ctrl+Alt+D` | Scrolls down half a page. |
| `tui.altScreen.lineUp` | `Alt+K` | Scrolls up one line. |
| `tui.altScreen.lineDown` | `Alt+J` | Scrolls down one line. |

Only these actions are overridden. Pi's other default keybindings remain unchanged.

## Managed packages

The `packages` array in `settings.json` declares the third-party packages installed by setup:

- `npm:@cortexkit/pi-magic-context`
- `npm:pi-web-access`
- `npm:@narumitw/pi-btw`

Versions are deliberately omitted so the packages can track current releases alongside Pi. Setup installs missing packages, but does not proactively update installed ones. Run `pi update --extensions` to explicitly update them. `harnesses/pi/` is registered separately as a local private Pi package; the legacy checkout-root registration is removed after takeover confirmation.

## Managed extension configuration

[`extensions/web-search.json`](extensions/web-search.json) is deeply merged into `~/.pi/agent/web-search.json`. It allows the `198.18.0.0/15` synthetic range used by TUN/fake-IP proxies such as Surge, so `pi-web-access` can fetch public hosts resolved through that range. Other local fields—including credentials and unrelated `ssrf` options—are preserved.

[`extensions/magic-context.jsonc`](extensions/magic-context.jsonc) is deeply merged into `~/.config/cortexkit/magic-context.jsonc`. It enables Magic Context, selects `openai/gpt-6-luna` for Pi's historian and dreamer, uses the local q8 `Xenova/paraphrase-multilingual-MiniLM-L12-v2` embedding model, and indexes up to 2,000 non-merge commits from each project's last 365 days. Host-specific OpenCode and OMP settings and other unrelated local fields are preserved; setup removes the obsolete `sidekick` block that Magic Context 0.47 no longer supports.

Only non-secret shared defaults belong in this directory. Keep credentials and machine-specific account data in the runtime file or environment variables.

## Applying changes

From the repository root, run:

```bash
./scripts/setup.sh --harness pi
```

Setup preserves unrelated runtime settings, keybindings, and extension configuration while synchronizing the entries managed here. First takeover requires confirmation; subsequently removed managed fields are retracted using local ownership records. Shared skill paths, MCP connection entries, and composed instructions are generated from `../resources.json` and `shared/`, not duplicated in this directory. Native MCP policy is declared in `mcp.json`. Run `/reload` in Pi afterward.
