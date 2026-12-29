# Managed agy Settings

This directory is the version-controlled source for Antigravity CLI (`agy`) preferences and per-service MCP policy applied by [`scripts/setup.sh`](../../../scripts/setup.sh). Do not copy these files manually.

Scalar and nested object fields in [`settings.json`](settings.json) are deeply merged into `~/.gemini/antigravity-cli/settings.json`. Unmanaged local fields—such as `trustedWorkspaces` and runtime state—are preserved. `permissions.*` arrays are merged by member so interactively approved local rules (for example, "Always Allow" entries in `permissions.allow`) are never overwritten.

## Execution & sandbox

| Setting | Managed value | Effect |
| --- | --- | --- |
| `agentMode` | `"auto"` | Automatically approves workspace edits and runs sandboxed commands without prompting. |
| `enableTerminalSandbox` | `true` | Runs agent shell commands inside macOS Seatbelt sandboxing by default. |
| `allowNonWorkspaceAccess` | `true` | Allows file inspection/editing outside the current workspace root without extra prompts. |

## TUI & interaction

| Setting | Managed value | Effect |
| --- | --- | --- |
| `colorScheme` | `"terminal"` | Inherits the terminal's color palette. |
| `altScreenMode` | `"default"` | Uses the CLI's default terminal screen buffer mode. |
| `editorMode` | `"default"` | Uses standard prompt editing keybindings. |
| `notifications` | `false` | Disables desktop/terminal completion notifications. |
| `pickerGrouping` | `"grouped"` | Groups `/resume` sessions by workspace/project. |
| `showTips` | `true` | Keeps CLI tips enabled. |
| `showFeedbackSurvey` | `false` | Disables periodic feedback survey prompts. |
| `statusLine` | `~/.gemini/antigravity-cli/statusline.sh` (`enabled: true`) | Displays project/branch, active model, context window usage (`CTX`), latest-response cache hit rate (`CACHE`), output tokens/second (`TPS`), and 5H/7D quota status. |

### Statusline

- **Project/branch:** `project(branch)` from `workspace.current_dir` (fallback: `cwd`). Non-Git directories and detached HEAD show only the directory name; missing paths omit the group.
- **`CTX`:** Used context percentage with one decimal place, matching Pi. Unknown usage displays `--`; quota percentages remain integers.
- **`CACHE`:** `cache_read_input_tokens / (input_tokens + cache_creation_input_tokens + cache_read_input_tokens)` from `context_window.current_usage`, rounded to one decimal place. Unknown usage or a zero denominator displays `--`.
- **`TPS`:** The latest completed invocation's native output tokens (including reported thinking/tool-call tokens) divided by elapsed time, including time to first token but excluding tool execution. Like Pi, it remains visible during generation and tools, then updates on completion. Failed/invalid measurements or no completed sample display `--`; no token estimation is used.

Narrow terminals hide project/branch first, then shorten/drop the model, then hide CTX/CACHE/TPS if necessary; quota has highest priority.

## Permission guardrails

`permissions` rules follow `Deny > Ask > Allow` precedence and are merged by member:

| List | Managed rules | Purpose |
| --- | --- | --- |
| `permissions.deny` | `command(sudo)`, `command(rm -rf /)` | Hard-block privilege escalation and root deletion even in `auto` mode. |
| `permissions.ask` | `command(git push)`, `command(git reset --hard)`, `command(git clean)`, `command(git checkout --)`, `command(git restore)`, `command(git branch -D)`, `command(gh pr merge)` | Always require explicit confirmation for remote pushes, destructive Git worktree operations, forced branch deletion, and GitHub PR merges. |
| `permissions.allow` | `mcp(vikunja/*)` | Auto-allow calls to the `vikunja` MCP server without per-call prompts; `enabledTools` in [`mcp.json`](mcp.json) limits directly exposed tools, while `do_action` permissions are enforced server-side by the scoped Bot User token ([`create-vikunja-bot-token.mjs`](../../../scripts/create-vikunja-bot-token.mjs)). |

Unmanaged local "Always Allow" approvals accumulated via the CLI stay intact because `permissions.*` arrays are merged by member.

## Lifecycle hooks

[`hooks.json`](hooks.json) declares named lifecycle hooks merged by top-level hook key into `~/.gemini/config/hooks.json` (preserving unrelated local hooks); executable scripts under [`../hooks/`](../hooks/) are linked into `~/.gemini/config/hooks/`.

[Native hook schema](https://antigravity.google/docs/hooks?tab=cli): tool events use matcher groups with nested `hooks`; invocation events contain command handlers directly.

| Hook | Script | Guardrails |
| --- | --- | --- |
| `agent-environment-guard` (`PreToolUse`) | [`../hooks/guard.py`](../hooks/guard.py) | Hard-denies reading/writing sensitive credential paths (`~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.kube`, `~/.config/agent-environment/credentials`, `~/.netrc`, `~/.npmrc`, `~/.pypirc`, `~/.git-credentials`, `~/.gemini/config/mcp_config.json`, `~/.pi/agent/auth.json`, `~/.pi/agent/gpt-accounts.json`, `.env*` excluding examples, private keys), Keychain `-w` extraction, recursive forced deletion of `/` or `~`, and force-pushes to `main`/`master`; forces interactive confirmation (`force_ask`) for writes outside active workspace/artifact directories, other force-pushes, and destructive/remote Git commands targeting another repository (`git -C`/`--git-dir`/`--work-tree`). Cross-workspace reads pass through untouched. |
| `agent-environment-statusline` (`PreInvocation`, `PostInvocation`) | [`../hooks/statusline_metrics.py`](../hooks/statusline_metrics.py) | CLI-only timing and TPS in a 0600 `statusline-metrics.json` beside the transcript. Never gates execution, injects steps, or stores transcript content/credentials. |

The TPS hook reads the supplied `transcriptPath` (`transcript_full.jsonl` or `transcript.jsonl`), restricted to the matching CLI conversation's log directory.

## Native MCP policy

[`mcp.json`](mcp.json) declares per-service native agy policy keyed by server name (such as `enabledTools`, `disabledTools`, `timeoutSeconds`, `disabled`). Shared connection URLs, commands, and credential references belong in [`shared/mcp/`](../../../shared/mcp/), not here.

| Server | Managed policy | Purpose |
| --- | --- | --- |
| `vikunja` | `timeoutSeconds: 30`, `enabledTools` (10 tools: `projects_list`, `tasks_read`, `tasks_create`, `tasks_update`, `task_comments_list`, `task_comments_create`, `labels_list`, `labels_create`, `find_action`, `do_action`) | Bounds call latency and narrows directly exposed tools to Kanban workflow and append-only comment operations (excluding unfiltered `tasks_list` so board scans use `do_action` `project_view_buckets_tasks_list` with lean `fields`). Because `do_action` can invoke any server-authorized action and `mcp(vikunja/*)` is auto-allowed, destructive edit/delete and admin restrictions depend on the least-privilege Bot User token minted by [`create-vikunja-bot-token.mjs`](../../../scripts/create-vikunja-bot-token.mjs)—do not substitute a full-access personal token. |

## Applying changes

From the repository root, run:

```bash
./scripts/setup.sh --harness agy
```

Restart `agy` after applying settings changes. Hook declaration changes require reapplying setup; editing an already-linked script does not register new hooks.
