Execution:
- Reserve tmux for daemons, dev servers, multi-minute container/cross-compile builds, or `pi-*` workers; run normal builds and tests directly via `bash` with an adequate timeout rather than polling tmux logs.
- Batch related reads, searches, git inspections, and multi-site edits in one `codemode` script (preferring `tools.read` over `tools.bash` `cat`/`sed`/`rg` loops); filter and project results before returning instead of dumping large files/diffs or building sprawling `codemode-store` helpers that break across compactions.

Memory:
- Keep each `ctx_memory` entry to one atomic, verifiable, cross-task project fact (observable behavior, boundaries, or invariants)—omit one-off tasks, completed milestones, generic workflow advice, brittle file/version lists, and harness rules. Use `ctx_note` only for pending follow-ups and dismiss once resolved.
- Update or archive any `<project-memory>` or `ctx_search` entry that contradicts directly inspected code or docs; leave `ecosystem` and `universe` memories unchanged unless their broader scope is verified or requested.
