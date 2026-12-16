# Personal Agent Workbench

The configuration source for my **macOS, user-level** agent workbench: [Pi](https://pi.dev), [Antigravity CLI (`agy`)](https://antigravity.google/docs/getting-started?tab=cli), and their terminal/review companion tools (`lazygit`, `delta`, `difit`).

This repository installs missing harnesses and declared workbench tools, applies personal configuration, and restores explicitly selected shared capabilities. It does not manage project configuration, general shell dotfiles, personal Git identities, login sessions, or the rest of a development machine.

## Layout

```text
shared/
  instructions/          # Common collaboration and engineering guidance
  skills/                # Complete reusable skill bundles
  mcp/                   # Connection definitions and credential references
harnesses/
  pi/                    # Private Pi package, native settings and resources
  agy/                   # Native agy settings and quota statusline
workbench/               # Agent-workflow terminal/review tool declarations and configs
scripts/                 # Preview, installation, application, checks, and helpers
```

Each `harnesses/<name>/resources.json` explicitly selects shared skills, MCP servers, and instruction fragments. Unselected resources are not loaded. Harness-specific resources remain native; sharing does not imply identical tool interfaces.

## Restore a machine

Prerequisites: macOS, Git, and **Python 3.9+** (available with Xcode Command Line Tools or a separate Python installation). Install the Command Line Tools with `xcode-select --install` if needed, then clone:

```bash
git clone https://github.com/huangboming/pi-agent-config.git
cd pi-agent-config
./scripts/setup.sh
```

`setup.sh` previews the full plan first and prompts for confirmation before installing software or modifying configuration. The default selects both harnesses and the workbench. To restore only one scope:

```bash
./scripts/setup.sh --harness pi
./scripts/setup.sh --harness agy
./scripts/setup.sh --workbench only
```

Installation uses the official [Pi](https://pi.dev/install.sh) and [agy](https://antigravity.google/cli/install.sh) installers. Missing Homebrew tool dependencies (`tmux`, `jq`, `lazygit`, `git-delta`, etc.) are installed through Homebrew; missing global pnpm tools (`difit`) are installed through `pnpm add -g` (installing `pnpm` via Homebrew first if needed). If Homebrew is missing, setup offers the official Homebrew installer. Native installers may request macOS authorization, install Node.js for Pi, and configure shell PATH. Start a new terminal afterward and complete any PATH instructions printed by the installer. Unattended Pi installation requires a supported Node.js/npm already available if its native installer cannot open a terminal.

**Preview (`--check` or the pre-confirmation plan) does not install or write configuration and never reads credential file contents.** It may inspect credential availability/permissions and run `pi list --no-approve` to identify missing packages. Config values are not printed.

### Confirmation and ownership

First takeover approval is separate from regular apply/installation approval:

- `--yes` approves the listed installations and configuration changes; it does **not** approve first takeover.
- Existing items require interactive confirmation before first takeover, even when their value already matches the repository.
- `--take-over` explicitly approves first takeover of the listed existing items. Review with `--check` first before using it unattended.
- Subsequent applications overwrite managed fields/entries, preserve unmanaged content, and retract previously managed deployments removed from the declarations.
- Mixed JSON files are managed by field or entry. Package/skill arrays preserve unmanaged members. A selected MCP server entry is managed as a whole.
- Empty native MCP files are treated as unconfigured. Malformed nonempty JSON is rejected with line/column diagnostics without printing values; repository declarations and ownership records must not be empty.
- Real directory collisions and symlinked JSON files/parent directories are refused rather than recursively deleted or followed. Relocate such existing resources manually before applying.

Ownership records live in `~/Library/Application Support/agent-environment/state.json`, outside Git, and contain no configuration values. If they are lost, existing configuration requires takeover again; cleanup is never guessed. Failed application is reported, not marked as a successful restoration. Already completed harnesses remain recorded; retry after correcting the failure.

### Commands

| Command | Purpose |
| --- | --- |
| `make install` | Install missing harnesses and declared tool dependencies only. |
| `make setup` | Preview changes, confirm, install missing software, and synchronize managed harnesses and workbench configuration. |
| `make check` | Read-only preview and local configuration, installation, and credential-reference checks. |
| `make workbench` | Preview, confirm, and synchronize only `workbench/` tools and configs. |
| `make workbench-check` | Read-only preview and check for `workbench/` only. |
| `make update` | Explicitly update Pi/packages and agy using their native commands. |
| `make test` | Run isolated restoration tests (`tests/`), shared skill tests (`shared/tests/`), and agy tests (`harnesses/agy/tests/`); no real credentials or network installation. |

Use `HARNESS=pi` or `HARNESS=agy` to select one harness, `WORKBENCH=only` or `WORKBENCH=skip` to control workbench inclusion, and `ARGS='--yes --take-over'` to pass setup options. `--check` and `--install-only` are mutually exclusive. Applying configuration does not proactively update installed harnesses, workbench tools, or Pi packages. New installations follow current stable sources, not historical version locks. Removing a selection does not uninstall shared dependencies or delete login/session data. See [workbench documentation](workbench/README.md) for managed workbench tools and manual items (such as Rex and Tailscale).

## Shared resources

A selection file contains three ordered, explicit lists:

```json
{
  "skills": ["commit", "grill-me"],
  "mcp": ["vikunja"],
  "instructions": ["collaboration", "coding", "env"]
}
```

- Skills use `shared/skills/<name>/SKILL.md` and include their supporting files. Pi references only selected directories through runtime settings; agy references only selected bundles in its native `~/.gemini/config/skills.json` discovery manifest. Neither loads the entire shared library. Native agy skills under `harnesses/agy/skills/` are also registered there.
- Instructions use `shared/instructions/<name>.md` and compose in listed order, followed by optional harness-native `harnesses/<name>/instructions.md`. Pi receives `APPEND_SYSTEM.md`; agy receives a named, always-on global rule without replacing unrelated global instructions.
- MCP definitions use `shared/mcp/<name>.json`: common `url` or `command` connection fields. Native policy belongs in each harness's `settings/mcp.json`, keyed by server name. It must not duplicate shared connection fields.
- Missing/invalid resource references fail before configuration application. This is not a tool-call translator: the shared Vikunja workflow skills (`vikunja`, `refine-task`, `run-task`, `finish-task`) describe MCP operations and schema discovery independently of the client, and are selected by both Pi and agy. `pi-stage-execute`, `pi-adversarial-review`, `pi-real-test`, and `run-task` are selected by both Pi and agy; all four require `tmux`, `jq`, and a Pi executable.

### Credentials and readiness

Secrets never belong in Git. Shared MCP headers can use a reference instead of a secret:

```json
{
  "Authorization": {"credential": "vikunja-mcp", "prefix": "Bearer "}
}
```

An `env` reference (environment variable name) is also supported. Store file-backed credentials as single-line regular `0600` files inside a `0700` `~/.config/agent-environment/credentials/` directory (for example `~/.config/agent-environment/credentials/vikunja-mcp`); do not put token values in source files or shell history.

#### Vikunja Bot User token helper

[`scripts/create-vikunja-bot-token.mjs`](scripts/create-vikunja-bot-token.mjs) (requires Node.js, no external dependencies) mints a least-privilege Vikunja MCP API token for a Bot User and writes it atomically to the `0600` credential file declared in [`shared/mcp/vikunja.json`](shared/mcp/vikunja.json) without echoing the token to stdout.

Before running it, create a Bot User in Vikunja and share only the target project (for example `Work`) with **Read & Write** access (not Admin).

```bash
# Interactive owner login (prompts for password, and TOTP if 412 is returned)
./scripts/create-vikunja-bot-token.mjs

# Preview matched bot and permission payload without creating a token
./scripts/create-vikunja-bot-token.mjs --dry-run

# Reuse an existing owner JWT (for example from an OIDC browser session)
pbpaste | ./scripts/create-vikunja-bot-token.mjs --jwt-stdin --bot bot-agent --expires-days 365
```

- Derives the Vikunja origin and default credential path (`~/.config/agent-environment/credentials/vikunja-mcp`) from [`shared/mcp/vikunja.json`](shared/mcp/vikunja.json); override with `--base-url` or `--output`.
- Queries `/api/v2/routes` dynamically and selects only `mcp:access`, read-only project/view/bucket access, task bucket moves, task read/create/update (no delete), label read/create with task-label attach/detach, and append-only comment read/create (no comment update/delete).
- Supports `--username`, `--jwt` (hidden prompt), `--jwt-stdin` / `VIKUNJA_JWT`, `--bot <username>` (auto-selected when only one bot exists), `--title`, `--expires-days` (default `365`), and `--no-write` (print token to stdout instead of writing a file).
- After rotating the credential, reapply `./scripts/setup.sh --harness agy` and restart `agy` (Pi reads the credential file dynamically).

Pi keeps dynamic file/environment references for requests. agy receives a resolved header in its **0600 local runtime file**, never in ownership records or output. Reapply after rotating agy credentials. When a reference is missing or has unsafe permissions, the corresponding MCP entry is disabled and setup prints a manual action; other resources can still be restored. Reapply after supplying the credential to enable the entry.

`make check` returns nonzero for drift, missing ownership, software, or credential references. A successful local check means **configuration ready**, not **environment fully verified**: it never claims model login or live MCP connectivity. Complete native login (`/login` in Pi, agy's sign-in flow), then verify MCP with `pi mcp list` and agy's `/mcp`. These may make network requests. Reload Pi with `/reload`; restart agy or use `/skills reload` for skill-only changes.

agy's native skills discovery manifest, MCP, and global rule locations under `~/.gemini/config/` are also consumed by the Antigravity App. The repository does not install or otherwise manage that App. Existing unmanaged discovery entries and exclusions are preserved; use `/skills` and `/mcp` to inspect effective native discovery.

## Existing Pi installations

The Pi package has moved from the checkout root to `harnesses/pi/`. Setup replaces this checkout's old local registration and recognized legacy Git registrations for this repository, registers the new subdirectory, and replaces the legacy `APPEND_SYSTEM.md` link after explicit takeover confirmation. Unrelated package registrations are preserved. Old agy statusline links are likewise repointed on confirmed takeover.

The checkout root is **no longer a Pi package**: do not use the old `pi install git:github.com/huangboming/pi-agent-config` shortcut. Clone the repository and use setup. See [managed Pi settings](harnesses/pi/settings/README.md), [Codex accounts](harnesses/pi/extensions/gpt-codex/README.md), and [agy settings](harnesses/agy/README.md).

[MIT License](LICENSE)
