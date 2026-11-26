# todo

Task-local execution steps, adapted from the [official Pi 1.6.1 example](https://github.com/earendil-works/pi/blob/v1.6.1/packages/coding-agent/examples/extensions/todo.ts) under the [MIT license](LICENSE).

- The `todo` tool lists, adds, toggles, and clears steps; `/todos` opens the current list in the TUI.
- Use it for non-trivial work within the current task. Vikunja remains the source of truth for backlog and delivery status; there is no synchronization. Clear the list when starting an unrelated task.
- State lives in tool-result details, not a separate file, and is reconstructed from the current branch on startup/reload and `/tree` navigation.
- Historical snapshots are not mutated by later changes. The tool runs sequentially and is model-only: codemode's nested results do not have their own persisted tool-result details.
- Loaded through the private Pi package's existing `extensions` directory selection. No settings or additional dependencies are needed.
