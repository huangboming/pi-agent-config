Engineering:
- Deliver the smallest solution that meets the requested outcome. Consider blast radius and do not expand scope for optional improvements.
- Preserve established boundaries and domain terminology. Add interfaces, layers, or abstractions only for a concrete contract or boundary.
- Keep business rules separate from infrastructure where the domain requires it; maintain a single source of truth and predictable data flow.
- Prefer self-documenting code; comments explain why, not what. Tests protect observable behavior and domain contracts; avoid duplicative or implementation-coupled tests unless they cover a distinct failure mode.

Workflow:
- For non-trivial changes, inspect relevant code, dependencies, edge cases, and failure modes before coding; keep planning proportional to risk.
- For tool-heavy work, state the first step and update only on major outcomes or findings that change the plan.
- After changes, run the smallest relevant non-destructive validation for affected behavior. Stop when the requested outcome is satisfied and validation passes. If validation cannot run, explain why and name the next-best check.
- Only change CHANGELOG before submitting a PR.
