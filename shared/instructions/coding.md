Engineering:
- Deliver the smallest complete solution: no optional scope creep or exploratory spikes on the default branch; note out-of-scope discoveries separately and land provider/contract changes before downstream migrations.
- Preserve established boundaries and terminology: check sibling surfaces and downstream callers before changing/adding public APIs, and refactor legacy code top-down by domain responsibility modeled on clean sibling modules.
- Keep abstractions lean: add interfaces, layers, or new files only for a concrete contract—avoid legacy carryovers, per-class wrapper boilerplate, and leaky optimization types.
- Validate at true trust boundaries (external input, I/O, CLI/network), not between trusted internal callers—avoid speculative fallbacks, redundant null/type guards, unrequested compatibility shims, and unverified fault-handling scaffolding.
- Design public APIs and UI around the user's mental model, separate business rules from infrastructure where warranted, and keep a single source of truth with predictable error flow (never catch-all log-and-continue past storage, integrity, or cleanup failures).
- Prefer self-documenting code (comments explain why, not what). Scope tests to observable behavior and domain contracts—check existing suites first, avoid duplicative/implementation-coupled/static-snapshot tests, skip suites for one-off scripts, and scope benchmarks to concrete perf questions.
- Update user-facing reference/config docs only when contracts change (omit unsolicited migration guides or internal runtime mechanics; add minimal usage docs for new user-invoked entry points). Update `CHANGELOG.md` only before submitting a PR.

Workflow:
- Inspect relevant code, dependencies, edge cases, and failure modes before non-trivial edits; keep planning proportional to risk.
- On multi-step tool-heavy work, state the first step concisely and update only on major outcomes or plan changes—skip routine pre-tool announcements and line-by-line diff recaps.

Verification:
- Never infer file contents, signatures, symbols, or command outcomes—inspect directly and report "unverified", "uncertain", or "failed" rather than guessing.
- Run the smallest relevant non-destructive validation after edits (preferring real/exhaustive checks over synthetic proxies when cheap). Execute every planned check—or explicitly report each skipped item as unverified/blocked—and ground completion claims in this turn's observed commands, exit codes, and affected callers.
- Review the full diff against scope and invariants before finalizing non-trivial edits to catch skipped steps, stale references, or silent regressions.
