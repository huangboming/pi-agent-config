# Antigravity CLI (`agy`)

`resources.json` selects shared skills, instruction fragments, and MCP services. [`settings/settings.json`](settings/settings.json) declares native CLI preferences and permission guardrails, [`settings/hooks.json`](settings/hooks.json) declares lifecycle hooks backed by scripts under `hooks/` (both documented in [`settings/README.md`](settings/README.md)), and [`settings/mcp.json`](settings/mcp.json) holds per-service native policies (not connection definitions).

From the repository root:

```bash
./scripts/setup.sh --harness agy
```

`setup.sh` previews the plan and asks for confirmation before making changes (use `--check` for a read-only drift check). Setup installs missing agy, `jq`, and any selected skill dependencies (`tmux` and `pi` when `pi-stage-execute`, `pi-adversarial-review`, `pi-real-test`, `pi-red-team`, or `run-task` is selected, plus `gitleaks`, `osv-scanner`, `semgrep`, `govulncheck`, and `cargo-audit` for `pi-red-team`), applies managed settings, registers selected skill bundles through a native discovery manifest, links `statusline.sh`, composes shared and native instructions, and generates native MCP configuration. It preserves unrelated configuration and requires confirmation before first takeover. The statusline is configured through `statusLine.command`, not just linked.

## Native locations

- Preferences: `~/.gemini/antigravity-cli/settings.json`
- Selected skill references: `~/.gemini/config/skills.json` (`entries` with individual absolute paths, not a whole-library scan)
- Statusline: `~/.gemini/antigravity-cli/statusline.sh`
- Lifecycle hooks: `~/.gemini/config/hooks.json` (merged by top-level hook name) and linked scripts under `~/.gemini/config/hooks/`
- MCP: `~/.gemini/config/mcp_config.json`
- Composed instructions: `~/.gemini/config/rules/agent-environment.md` (`trigger: always_on`; appends optional `harnesses/agy/instructions.md` after selected `shared/instructions/` fragments)

The skills manifest, lifecycle hooks, MCP, and global rules locations are also read by the Antigravity App. CLI settings and the statusline are CLI-specific. Existing unmanaged manifest entries/exclusions and other discovery directories remain unmanaged. Native skills added under this harness's `skills/` directory are also registered; native/shared name collisions are rejected.

MCP credentials are resolved from external references on apply into a 0600 local file. No secret values are saved in the repository or ownership records. Missing credentials disable only that service and produce a manual action. Reapply after adding or rotating credentials. Native sign-in remains manual.

Restart agy after applying; `/skills reload` is sufficient for skill-only changes. Inspect `/mcp` for live connection status. `--check` verifies local configuration, not a live model session or server connection.

References: [settings](https://antigravity.google/docs/settings?tab=cli), [skills](https://antigravity.google/docs/skills?tab=cli), [discovery manifests](https://antigravity.google/docs/customization-discovery?tab=cli), [MCP](https://antigravity.google/docs/mcp?tab=cli), [rules](https://antigravity.google/docs/rules?tab=cli).
