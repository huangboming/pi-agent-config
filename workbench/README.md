# Agent Workbench

Terminal, Git worktree, code-review, and project-overview workflow paired with the Pi and `agy` harnesses.

## Daily Workflow Loop

1. **Organize Rex by project and worktree**
   - Use **one Rex Session per project** and **one Window (tab) per worktree** (main checkout + `.agents/worktrees/<slug>`).
   - Within a worktree window, split into **left `lazygit` + right Agent (`pi` / `agy`)**.
2. **Track Agent progress live**
   - While an Agent runs (`Doing`), leave `lazygit` open on the left: `[2] Files` shows live working-tree edits and `[4] Commits` shows stage commits as they land.
   - Switch to `[2] Files` -> `]` (`Worktrees`) to inspect or jump across active worktrees.
3. **Review the full branch / PR in `difit`**
   - From any `lazygit` panel (`Files`, `Commits`, `Status`, `SubCommits`), press **`V`** to start `difit . <default-base> --merge-base` and print its URL (the browser is not opened automatically). This shows **both committed branch changes and uncommitted working-tree edits** with live reload.
   - From `Worktrees`, press **`V`** to pick between full branch + working-tree diff or uncommitted-only diff (`.`) for the highlighted worktree without `cd`-ing into it.
   - From `Local branches`, press **`V`** to review any branch against the default base branch.
   - Add inline review comments in `difit`, copy the generated prompt back to the Agent in Rex, and press `Ctrl+C` in the `lazygit` pane to return when done.
   - When project overview, previews, LSP navigation, or manual edits are needed, press **`E`** in `lazygit` (or run `winc .`) to open the current or selected worktree in a single reused Winc window.
4. **Steer remotely over Tailscale**
   - Run the Rex server with Tailscale pairing on the host Mac (keep external-power sleep disabled, or use `caffeinate -s`).
   - Connect from another Mac or iOS/iPadOS device on the same tailnet to attach directly to the same Rex sessions; `lazygit` + `delta` provides the same in-terminal review workflow remotely.

## Keybinding Reference

### Rex ([`rex/init.lua`](rex/init.lua))

| Shortcut | Action |
| --- | --- |
| `Cmd+K` | Switch Session (project) |
| `Shift+Cmd+[` / `Shift+Cmd+]` | Previous / next Session |
| `Cmd+P` | Toggle Command Palette |
| `Cmd+T` | New Window (worktree tab) |
| `Ctrl+A` then `Shift+\` (`\|`) | Split pane right |
| `Ctrl+A` then `-` | Split pane down |
| `Ctrl+A` then `r` | Reload Rex config |
| `Ctrl+A` then `d` | Disconnect Host… |
| `Ctrl+A` then `c` | Connect Host… |
| `Ctrl+A` then `Ctrl+A` | Send literal `Ctrl+A` to pane |
| `Delete` | Send `Ctrl+D` |

### Lazygit ([`lazygit/config.yml`](lazygit/config.yml))

| Key | Scope | Action |
| --- | --- | --- |
| `2` / `3` / `4` | Global | Focus `Files` / `Local branches` / `Commits` |
| `2` then `]` | Files | Switch to `Worktrees` sub-tab |
| `\|` | Diff view | Cycle `delta` unified <-> side-by-side renderer |
| `+` / `_` | Global | Expand / restore main diff pane |
| `V` | `Files`, `Commits`, `Status`, `SubCommits` | Open `difit` for current worktree (branch + working tree vs default base) |
| `V` | `Worktrees` | Choose branch + working tree or uncommitted-only `difit` for selected worktree |
| `V` | `Local branches` | Open `difit` for selected branch vs default base |
| `E` | `Worktrees` | Open selected worktree folder in Winc (`winc <path>`) |
| `E` | `Files`, `Commits`, `Status`, `SubCommits`, `Local branches` | Open current worktree folder in Winc (`winc .`) |

## Managed Components

Declared in [`manifest.json`](manifest.json):

- **Dependencies**
  - `lazygit` (Homebrew: `lazygit`) — terminal Git & worktree cockpit
  - `delta` (Homebrew: `git-delta`) — syntax-highlighted diff renderer
  - `difit` (pnpm global: `difit`) — local GitHub-style diff viewer with live reload
  - `winc` (Homebrew cask: `winc`) — lightweight project overview, previews, and LSP-aware editing
  - `curl-impersonate` (Homebrew: `curl-impersonate`) — browser-like TLS fetcher for `pi-web-access` direct page retrieval (`curl_chrome146`)
  - `fresh` (Homebrew: `fresh-editor`) — desktop-keybinding terminal text/Markdown editor for in-Rex notes and journaling
- **Configuration files**
  - [`lazygit/config.yml`](lazygit/config.yml) -> `~/Library/Application Support/lazygit/config.yml`
  - [`git/delta.gitconfig`](git/delta.gitconfig) -> `~/.config/agent-environment/git-delta.gitconfig`, attached via a single managed `include.path` entry in `~/.gitconfig` so personal `user.*` and SSH `url.*.insteadOf` settings remain untouched
  - [`rex/init.lua`](rex/init.lua) -> `~/.config/rex/init.lua` (reload with `Ctrl+A` then `r`, or `rex config reload`)
  - [`winc/config.json`](winc/config.json) -> `~/Library/Application Support/winc/config.json` (font size 13, single-window reuse for folders and files, click-to-preview file tree, 8-tab cap, offline Markdown images, Git module disabled, and VS Code keymap)
  - [`fresh/config.json`](fresh/config.json) -> `~/.config/fresh/config.json` (light theme, 5s auto-save, centered Markdown page view, file explorer tracking active buffer, and Homebrew-friendly `self_update: false`)

## Commands

```bash
# Restore harnesses and workbench together
make setup

# Check or apply only the workbench
make workbench-check
make workbench

# Install missing workbench tools without writing configuration
WORKBENCH=only make install
```

## Manual Setup

- **Rex terminal**: install the macOS app from Superlogical, run `rex skill setup` for agent integration, and enable Tailscale pairing (`rex server --help`) for remote access.
- **Shell PATH for pnpm**: ensure `~/Library/pnpm/bin` is on your shell `PATH` (for example via `pnpm setup`) so `difit` is directly invocable in interactive shells and `lazygit` custom commands.
- **Host power**: keep external-power sleep disabled on the host Mac when steering agents remotely, and verify lock-screen remote agent execution does not block on login Keychain prompts.
