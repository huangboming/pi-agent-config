---
name: refine-task
description: Turn a Vikunja Inbox card or rough idea into an approved, codebase-grounded task spec (DoR, design, DoD) via code exploration and focused questioning.
---

# Refine Task

Turn a raw Vikunja card or rough idea into a decision-complete task contract so downstream execution (`run-task`) requires no guesswork or rework.

## Hard Invariants

- **Read-only on the repository:** Inspect code, Git history, tests, and docs freely; never edit files, create branches, or run destructive commands during refinement.
- **Explore before asking:** Answer codebase, `AGENTS.md`, test, Git log, and Vikunja board questions by inspecting directly instead of asking the user.
- **High-signal alignment:** Walk down genuine product, architectural, scope, and verification decisions with a recommended option and material trade-off per question. Ask dependent forks one at a time; when `questionnaire` or `ask_question` is available, batch 2–4 genuinely independent decisions.
- **Vikunja contract compliance:** Follow [vikunja](../vikunja/SKILL.md) (lean MCP protocol & Workflow 1) and [card-contract.md](../vikunja/references/card-contract.md) (do not load `comments.md`). **Never create/update a card or attach `refined` before Q&A converges and the user approves the full preview in chat.** When asked to both record and refine a new idea, explore and align first, then preview and persist once (no separate raw-card preview round-trip).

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
- Follow the card-granularity boundary in [card-contract.md](../vikunja/references/card-contract.md) (**1 refined card = 1 independent delivery unit**, defaulting to **1 branch / 1 PR** for code changes):
  - **Do not over-split** tightly coupled work or related low-risk small items in the same repo/theme that naturally review and merge in one PR—capture them as stages in `## 设计方案` or checkboxes in `## DoD` on a single card.
  - **Proactively propose splitting** into an ordered sequence of cards (with explicit prerequisite links in each `## DoR`, previewed together) only when a real merge or blast-radius boundary exists—such as separate repositories, **> 2 independent runtimes/bindings/services**, mixing a **core contract redesign with downstream migrations or binary/archive release rebuilds**, or independent items where blocking one should not stall another (keep a single card if the user explicitly prefers it).
- Include natural stage boundaries in `## 设计方案` for multi-stage work (omit `## 设计方案` only for trivial changes), and include exact verification commands plus agreed post-review `create-pr` or isolated live test scenarios in `## DoD`.

### 5. Persist to Vikunja & Stop
Once confirmed, persist via [vikunja](../vikunja/SKILL.md) Workflow 1 (`Inbox` + `refined` by default; keep in place without `refined` if already in `Commit to do` or `Doing`; move to `Commit to do` `< 3` and detach `refined` **only** if explicitly asked to schedule now). Report `#<index> (ID <id>)`, final title, and current bucket concisely (for multi-stage/large cards, note that launching `run-task` in a fresh session at default `medium` thinking avoids carrying design-chat context and high-thinking cost into execution), then **stop**—do not start implementation unless explicitly asked.
