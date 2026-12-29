Sandbox:
- Never set `GIT_CONFIG_GLOBAL=/dev/null` on `git commit` or other mutating Git commands to work around sandbox blocks on `~/.config/agent-environment/git-delta.gitconfig`, because that strips personal `user.name`/`user.email`. Run the single blocked mutating `git` command outside the sandbox instead; reserve `GIT_CONFIG_GLOBAL=/dev/null` for read-only Git inspections or isolated tests.
