# AGENTS.md

This repository is the canonical source for the user's macOS agent workbench: user-level Pi and Antigravity CLI (`agy`) configuration, shared resources, Agent-workflow companion workbench tools (`workbench/`), and installation/restoration tooling. Project-level configuration and general shell/machine dotfiles are out of scope. General collaboration, coding, and environment guidance belongs in `shared/instructions/`.

## Layout and runtime

- `shared/` contains reusable instructions, complete skill directories, and MCP service definitions. Each harness explicitly selects shared resources in `harnesses/<name>/resources.json`; do not enable the entire library through a common auto-discovery directory.
- `harnesses/pi/` is the private Pi package. Its manifest loads only Pi-native resources. Selected shared skills are referenced through generated runtime settings, not duplicated in Pi's auto-discovered user directories.
- `harnesses/pi/settings/` declares managed preferences, shortcuts, non-secret extension configuration, third-party package sources, and native MCP policy. Keep its README synchronized.
- `harnesses/agy/` contains agy's native settings, MCP policy, and statusline. Its native skills manifest, MCP, and global rules locations are also read by the Antigravity App; the App itself is not managed here.
- `workbench/` declares Agent-workflow companion tools and identity-free configurations (`manifest.json`, `lazygit/config.yml`, `git/delta.gitconfig`, `rex/init.lua`, `winc/config.json`, `fresh/config.json`). Git integration uses a single managed `include.path` entry in `~/.gitconfig` rather than taking over `~/.gitconfig` or personal Git identities. Keep `workbench/README.md` synchronized.
- `scripts/setup.sh` is the public restoration entry point. `scripts/agent_env.py` implements preview, apply, check, and installation using Python 3.9+ standard libraries.
- The repository is the sole configuration source. Apply overwrites managed items and retracts removed selections; unmanaged fields and entries are preserved. First takeover of an existing item requires explicit confirmation, separately from installation approval.
- Ownership records live outside the checkout under `~/Library/Application Support/agent-environment/`. They contain only target/field/membership identities, never configuration values or credentials. Lost records require first takeover again, not inferred cleanup.

## Rules

- Never commit credentials, OAuth or account data, sessions, model stores, trust decisions, caches, generated dependencies, unmanaged runtime settings, or absolute local paths.
- Runtime data and generated configuration belong in the harness's native user directories, not the repository. Credentials are supplied manually through native login or external references; restoration never migrates login sessions.
- Keep the Pi npm package private. Changing a Git remote requires explicit authorization.
- Keep third-party Pi packages out of npm dependencies; declare them without versions in `harnesses/pi/settings/settings.json`. Applying configuration installs missing software but does not proactively update existing installations.
- Keep shared definitions separate from harness-native policy. Do not invent a cross-harness configuration language or translate skill tool calls automatically.
- Use prompts for short invoked templates, skills for reusable workflows, and extensions only for runtime behavior.
- Preserve public command names and resource paths unless the task includes a migration.
- Do not test restoration against the real HOME, read real credentials, or run installers without explicit authorization. Use isolated HOME and mocked native executables.
- After changing loaded resources, tell the user to run `/reload` in Pi; for agy, restart or use `/skills reload` for skill-only changes.

## Verification

- Keep tests with their owning harness/component: agy tests belong in `harnesses/agy/tests/`, Pi extension tests inside the corresponding extension package. Reserve root `tests/` for environment-restoration tooling.
- Run `git diff --check` and inspect the complete diff, including new files and moves.
- Run `make test` for restoration changes; tests exercise a temporary checkout and isolated HOME with mock native commands.
- Validate changed manifests. For Pi wiring changes, verify `pi list --no-approve` in an isolated HOME; for extension changes, run the smallest behavioral or load check.
- Before committing, confirm no sensitive or generated files are tracked.
