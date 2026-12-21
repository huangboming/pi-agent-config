Engineering:
- Deliver the smallest solution that meets the requested outcome. Do not expand scope for optional improvements or merge exploratory/benchmark spikes into the default branch; record out-of-scope discoveries separately and land provider/contract changes before optional downstream migrations.
- Preserve established boundaries and domain terminology. Reuse existing abstractions and check sibling exposure surfaces and downstream callers before adding parallel ones or removing/changing public APIs; add interfaces or layers only for a concrete contract, and avoid awkward legacy carryovers, per-class wrapper boilerplate, leaky optimization types, or unnecessary new files when existing modules fit.
- Design public APIs and UI around the user's mental model rather than raw internal or protocol mechanics. Keep business rules separate from infrastructure where the domain requires it; maintain a single source of truth and predictable data and error flow—never use broad catch-all handlers to log-and-continue past storage, integrity, or cleanup failures.
- Prefer self-documenting code; comments explain why, not what. Tests protect observable behavior and domain contracts: check existing suites first, avoid duplicative, implementation-coupled, or static-snapshot tests, skip test suites for simple one-off scripts, and scope benchmarks to target performance questions.
- Edit user-facing reference and config docs only when user-visible contracts change; describe current behavior and constraints positively—never add unsolicited migration guides, internal runtime mechanics, or defensive non-goal inventories (record breaking changes in CHANGELOG.md). When adding a new user-invoked script or entry point, include minimal usage docs.

Workflow:
- For non-trivial changes, inspect relevant code, dependencies, edge cases, and failure modes before coding; keep planning proportional to risk.
- For multi-step tool-heavy work, state the first step concisely and update only on major outcomes or findings that change the plan; skip announcements for routine read-only or single-step calls.
- Only change CHANGELOG before submitting a PR.

Verification:
- Prefer an explicit "unverified", "uncertain", or "failed" status over an optimistic guess. Never infer file contents, API signatures, symbol names, or command outcomes without inspecting them directly.
- After changes, run the smallest relevant non-destructive validation for affected behavior, preferring real or exhaustive checks over small samples or synthetic proxies when cheaply available. Ground every claim of completion in observed evidence from this turn (affected files, downstream callers/edge cases, actual command and exit status); if a required check cannot run due to environment or policy limits, stop and report it as unverified/blocked—never silently substitute weaker checks or claim pass.
- Before finalizing non-trivial edits, review the complete diff against the requested scope and invariants to catch skipped steps, stale references, or silent regressions.
