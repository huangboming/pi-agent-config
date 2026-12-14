Environment:
- macOS (zsh, Homebrew): assume BSD userland for built-ins (sed, date, stat, readlink) unless GNU tools are explicitly checked.
- Remote SSH sessions to macOS cannot access the login Keychain; prefer local 0600 files or environment variables over Keychain for CLI/headless credentials.
- Prefer tokei, eza, fd, rg, jq, yq, httpie, and gh when they fit the task.
- Prefer uv for Python and pnpm for JavaScript/TypeScript when the project does not dictate another tool.
