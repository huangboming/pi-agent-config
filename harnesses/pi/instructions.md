Execution:
- Reserve tmux for daemons, dev servers, multi-minute container/cross-compile builds, or `pi-*` tmux workers; run normal builds and tests directly via `bash` with an adequate timeout rather than wrapping them in tmux and polling logs in a loop.
- Use `codemode` to batch related reads, searches, git inspections, and multi-site edits in one script—preferring `tools.read` over sequential `bash` `cat`/`sed`/`rg` loops—and filter/project results before returning instead of dumping large files/diffs or building sprawling helper libraries in `codemode-store` that break across compactions.

Memory:
- Keep each `ctx_memory` entry to one atomic, verifiable, cross-task project fact phrased positively as observable behavior, boundaries, or invariants rather than defensive prohibitions or negative non-goal lists; keep one-off task directives, completed milestone gates, generic workflow advice, brittle file/version lists, and harness-level rules out of project memory, and use `ctx_note` only for pending follow-up work (dismissing notes once landed or abandoned).
- When an injected `<project-memory>` entry or `ctx_search` hit contradicts directly inspected code or docs, update or archive it via `ctx_memory` during the task; leave `ecosystem` and `universe` shared memories unchanged unless their broader scope is verified or requested.
