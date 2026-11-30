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

Project information uses the directory name from `workspace.current_dir` (falling back to `cwd`) and its current Git branch, matching Pi's `project(branch)` format. Non-Git directories and detached HEAD show only the directory name; missing directory information omits the group. Git worktrees and branches without commits are supported.

`CACHE` is `cache_read_input_tokens / (input_tokens + cache_creation_input_tokens + cache_read_input_tokens)` from `context_window.current_usage`, rounded to one decimal place (for example, `CACHE 75.0%`). Unknown usage or a zero denominator displays `--` rather than a cache miss.

`TPS` is the latest successfully completed model invocation's native output tokens (including reported thinking/tool-call tokens) divided by its full elapsed time, including time to first token but excluding tool execution. Paired invocation hooks measure elapsed time; the post hook reads the corresponding `PLANNER_RESPONSE` in the native transcript. No character-based token estimation is used. A new invocation clears the previous rate; missing/mismatched usage, failed responses, or nonpositive tokens/duration display `--`. After enabling the hooks, a new completed model invocation is required before TPS is available.

In narrow terminals, project/branch is hidden first. The existing quota priority is otherwise preserved: the model is shortened/dropped next, then the CTX/CACHE/TPS group if necessary.

## Permission guardrails

`permissions` rules follow `Deny > Ask > Allow` precedence and are merged by member:

| List | Managed rules | Purpose |
| --- | --- | --- |
| `permissions.deny` | `command(sudo)`, `command(rm -rf /)` | Hard-block privilege escalation and root deletion even in `auto` mode. |
| `permissions.ask` | `command(git push)`, `command(git reset --hard)`, `command(git clean)`, `command(git checkout --)`, `command(git restore)`, `command(git branch -D)` | Always require explicit confirmation for remote pushes, destructive Git worktree operations, and forced branch deletion. |
| `permissions.allow` | `mcp(vikunja/*)` | Auto-allow calls to the `vikunja` MCP server without per-call prompts; available tools remain restricted by `enabledTools` in [`mcp.json`](mcp.json). |

Unmanaged local "Always Allow" approvals accumulated via the CLI stay intact because `permissions.*` arrays are merged by member.

## Lifecycle hooks

[`hooks.json`](hooks.json) declares named lifecycle hooks merged by top-level hook key into `~/.gemini/config/hooks.json` (preserving unrelated local hooks); executable scripts under [`../hooks/`](../hooks/) are linked into `~/.gemini/config/hooks/`.

| Hook | Script | Guardrails |
| --- | --- | --- |
| `agent-environment-guard` (`PreToolUse`) | [`../hooks/guard.py`](../hooks/guard.py) | Hard-denies reading/writing sensitive credential paths (`~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.kube`, `~/.netrc`, `~/.npmrc`, `~/.pypirc`, `~/.git-credentials`, `~/.gemini/config/mcp_config.json`, `~/.pi/agent/auth.json`, `~/.pi/agent/gpt-accounts.json`, `.env*` excluding examples, private keys), Keychain `-w` extraction, recursive forced deletion of `/` or `~`, and force-pushes to `main`/`master`; forces interactive confirmation (`force_ask`) for writes outside active workspace/artifact directories, other force-pushes, and destructive/remote Git commands targeting another repository (`git -C`/`--git-dir`/`--work-tree`). Cross-workspace reads pass through untouched. |
| `agent-environment-statusline` (`PreInvocation`, `PostInvocation`) | [`../hooks/statusline_metrics.py`](../hooks/statusline_metrics.py) | Measures CLI model-call throughput without gating execution or injecting steps. Ignores App invocations; records only timing/token counters in a 0600 `statusline-metrics.json` beside the CLI transcript, never prompts, responses, or credentials. |

## Native MCP policy

[`mcp.json`](mcp.json) declares per-service native agy policy keyed by server name (such as `enabledTools`, `disabledTools`, `timeoutSeconds`, `disabled`). Shared connection URLs, commands, and credential references belong in [`shared/mcp/`](../../../shared/mcp/), not here.

| Server | Managed policy | Purpose |
| --- | --- | --- |
| `vikunja` | `timeoutSeconds: 30`, `enabledTools` (10 tools: `projects_list`, `projects_read`, `tasks_list`, `tasks_read`, `tasks_create`, `tasks_update`, `labels_list`, `labels_create`, `find_action`, `do_action`) | Bounds call latency and exposes only the Kanban workflow tools while hiding destructive delete and admin tools. |

## Applying changes

From the repository root, run:

```bash
./scripts/setup.sh --harness agy
```

Restart `agy` after applying settings changes. Updating an already-linked statusline script alone does not install new hooks: TPS also requires the invocation hook registrations and the `statusline_metrics.py` link created by setup.
