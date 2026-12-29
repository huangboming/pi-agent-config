---
name: refine-task
description: Turn a Vikunja Inbox card or rough idea into an approved, codebase-grounded task spec (DoR, design, DoD) via code exploration and focused questioning.
---

# Refine Task

Turn a raw Vikunja card or rough idea into a decision-complete task contract so downstream execution (`run-task`) requires no guesswork or rework.

## Hard Invariants

- **Read-only on the repository:** Inspect code, Git history, tests, and docs freely; never edit files, create branches, or run destructive commands during refinement.
- **Explore before asking:** Answer codebase, `AGENTS.md`, test, Git log, and Vikunja board questions by inspecting directly instead of asking the user.
- **High-signal alignment:** For medium or larger tasks, propose a cohesive baseline together with its key decision forks (recommended option + material trade-off per fork) instead of dragging out micro-questions one turn at a time. Batch 2–4 genuinely independent decisions when `questionnaire` or `ask_question` is available; ask dependent forks one at a time.
- **Vikunja contract compliance:** Follow [vikunja](../vikunja/SKILL.md) (lean MCP protocol) and [card-contract.md](../vikunja/references/card-contract.md) (skip `comments.md` and `lifecycle.md`). **Never create/update a card or attach `refined` before Q&A converges and the user approves the full preview in chat.** When asked to both record and refine a new idea, explore and align first, then preview and persist once (no separate raw-card preview round-trip).

## Workflow

### 1. Resolve Source & Target Repository
1. Scan the `Work` board via [vikunja](../vikunja/SKILL.md) (skeleton `fields`), then resolve the input:
   - **Named card (by `#index`, title, or bucket):** Read its full `description` (`tasks_read`) and recent comments (`task_comments_list`, `per_page: 5`).
   - **"Pick from Inbox" without a specific card:** List unrefined `Inbox` titles concisely and ask which one to refine.
   - **New user idea:** Check existing `Inbox` / `Commit to do` titles briefly so you update an existing raw card instead of creating a duplicate.
2. Confirm the target repository (default to current workspace when matching; ask if ambiguous).

### 2. Ground in the Codebase
Inspect the target repository before asking design questions:
- Affected modules, entry points, data flow, callers, `AGENTS.md`, and versioned design docs.
- Real build, lint, typecheck, and test commands (`Makefile`, `package.json`, test suites) so `## DoD` cites runnable verification rather than placeholders.
- Edge cases, blast radius, and compatibility constraints.

### 3. Align Decisions (Grill & Converge)
Resolve every material branch in the design tree—outcome, scope vs. explicit non-goals, architectural trade-offs, failure modes, and delivery/testing expectations (note that `run-task` executes in an isolated local worktree and stops at `Wait for Review` without `git push`/PR; if PR delivery is agreed, it runs post-review via `create-pr`).

Skip ceremonial questions when codebase evidence and the user's prompt already settle a small task unambiguously.

### 4. Preview Proposed Task Contract
Present the full proposed `title` and Markdown `description` per [card-contract.md](../vikunja/references/card-contract.md) and wait for explicit approval:
- Apply the card-granularity and splitting boundary defined in [card-contract.md](../vikunja/references/card-contract.md) (`1 card = 1 independent delivery unit`; preview ordered split cards together when a real merge or blast-radius boundary exists, or keep a single card if the user prefers).
- Include natural stage boundaries in `## 设计方案` for multi-stage work (omit `## 设计方案` only for trivial changes), and include exact verification commands plus agreed post-review `create-pr` or isolated live test scenarios in `## DoD`.

### 5. Persist to Vikunja & Stop
Once confirmed, persist via [vikunja](../vikunja/SKILL.md) (`format: "markdown"`):
- Keep in `Inbox` + attach `refined` by default (stay in place without `refined` if already in `Commit to do` or `Doing`).
- Move to `Commit to do` (`< 3`) and detach `refined` **only** if explicitly asked to schedule now.
- Report `#<index> (ID <id>)`, final title, and current bucket concisely, then **stop**—do not start implementation unless explicitly asked. (For large or multi-stage cards, note that starting `run-task` in a fresh session at default thinking avoids carrying design-chat context into execution.)
