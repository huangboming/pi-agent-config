# questionnaire

Decision UI, adapted from the [official Pi 1.6.1 example](https://github.com/earendil-works/pi/blob/v1.6.1/packages/coding-agent/examples/extensions/questionnaire.ts) under the [MIT license](LICENSE).

- The `questionnaire` tool supports single-choice options and free-text answers. It is a model tool, not a slash command.
- Batch 2–4 genuinely independent questions in one call; ask one question at a time only for sequential dependent forks. This is tool guidance, not a hard limit.
- A single question returns immediately after selection. Multiple questions use tabs, allow revisiting answers, and require all answers before final submission. Escape cancels; cancellation is not approval.
- Free text is enabled by default and can be disabled per question with `allowOther: false`. Question IDs must be unique, and each question must offer at least one answer path.
- Runs sequentially as a model-only tool in interactive TUI mode. Other modes return an explicit error; ask in plain text there instead.
- Preserves editor focus for IME input, reflows on width changes, and reports a blocked question while waiting. It does not replace precision-cockpit's editor or footer.
- Loaded through the private Pi package's existing `extensions` directory selection. No settings or additional dependencies are needed.
