---
name: refine-task
description: Turn a Vikunja Inbox card or rough idea into an approved, codebase-grounded task spec (DoR, design, DoD) via code exploration and focused questioning.
---

# Refine Task

Bridge a raw Vikunja card or rough idea into a decision-complete, execution-ready task contract (`title` + `## DoR` + optional `## 设计方案` + `## DoD`) so downstream autonomous execution (`run-task`) requires no guesswork or rework.

## Hard Invariants

- **Read-only on the repository:** Inspect code, Git history, tests, and documentation freely, but never edit repository files, create branches, or run destructive commands during refinement.
- **Explore before asking:** If a question can be answered by reading the codebase, `AGENTS.md`, tests, Git log, or the Vikunja board, inspect it directly instead of asking the user.
- **Relentless, high-signal alignment:** Walk down genuine product, architectural, scope, and verification decisions with a recommended option and material trade-off for each question. Ask dependent questions one at a time; when an interactive question tool (such as `questionnaire` or `ask_question`) is available, batch 2–4 genuinely independent decisions instead of running many single-question turns.
- **Vikunja contract compliance:** Follow [vikunja](../vikunja/SKILL.md) for title formatting, Markdown `description` structure (`format: "markdown"`), single-source-of-truth rules, and MCP access. **Never create or update a Vikunja card—or attach the `refined` label—before Q&A converges and the user approves the full preview in chat.** When the user asks to both record a new idea and refine it in one flow, run exploration and Q&A first, then preview and persist the refined card once (no separate raw-card preview round-trip).

## Workflow

### 1. Resolve Source & Target Repository
1. Read [vikunja](../vikunja/SKILL.md) and inspect the `Work` Kanban board (`project_view_buckets_tasks_list` with `format: "markdown"`).
2. Resolve the input:
   - **Named card (by ID, title, or bucket):** Read its `title`, `description`, labels, and recent `comments`.
   - **"Pick from Inbox" without a specific card:** List unrefined `Inbox` tasks concisely and ask which one to refine.
   - **New user idea:** Check existing `Inbox` / `Commit to do` titles briefly so you update an existing raw card rather than creating an accidental duplicate.
3. Confirm the target repository (defaulting to the current workspace when it matches; if the task targets another local repository and its path is ambiguous, ask).

### 2. Ground in the Codebase
Inspect the target repository before asking design questions:
- Affected modules, entry points, data flow, callers, and existing invariants (`AGENTS.md` and versioned design docs).
- Real build, lint, typecheck, and test commands (`Makefile`, `package.json`, test directories) so `## DoD` cites runnable verification rather than placeholders.
- Edge cases, blast radius, and compatibility constraints.

### 3. Align Decisions (Grill & Converge)
Identify every unresolved branch in the design tree—outcome, in-scope vs. explicit non-goals, architectural trade-offs, failure modes, and delivery/testing expectations (note that `run-task` executes in an isolated local worktree and stops at `Wait for Review` without `git push`/PR; if PR delivery is agreed, it runs after review via `create-pr`).

Interview the user (one dependent fork at a time, or batching 2–4 independent choices via an interactive question tool when available) with your recommended answer until all material ambiguities are resolved. If codebase evidence and the user's prompt already settle the design unambiguously for a small task, skip ceremonial questions and proceed to the preview.

### 4. Preview Proposed Task Contract
Present the complete proposed Vikunja task in chat and wait for explicit user approval or adjustments (if codebase exploration shows the scope is too large for one coherent execution task, propose splitting it into an ordered sequence of focused cards with explicit prerequisite/dependency links in each `## DoR`, and preview the set together):
- **`title`:** `<项目>：<动作> + <对象/范围> + <目标或结果>`
- **`description` (`format: "markdown"`):**
  - `## DoR` (`背景与目标`, `范围与非目标`, `关键决策与上下文`)
  - `## 设计方案` (concrete contracts, touch points, state/error invariants, and natural stage boundaries for multi-stage work; summarize and reference repository design doc paths instead of duplicating; omit only for trivial changes)
  - `## DoD` (observable `- [ ]` deliverables plus exact verification commands; include PR delivery for post-review `create-pr` or live end-to-end test scenarios explicitly if agreed)

### 5. Persist to Vikunja & Stop
Once the user confirms the preview:
1. **New idea or `Inbox` card (single or split set):** Create (`tasks_create`) or update (`tasks_update`) each approved card in `Work` with `format: "markdown"`, attach the **`refined`** label (`labels_list`/`labels_create` + `task_labels_create`) only now after approval, and keep it in **`Inbox`** by default.
2. **Card already in `Commit to do`:** Update `title` and `description` in place (`tasks_update`, `format: "markdown"`), keeping it in `Commit to do` without attaching `refined`.
3. **Explicit scheduling request only:** Move an `Inbox` card into `Commit to do` (`task_bucket_update`, verifying `Commit to do` holds `< 3` tasks and removing `refined` via `task_labels_delete`) **only** if the user explicitly asked to schedule/commit it now.
4. Report the card ID, final title, and current bucket concisely, then **stop**—do not start implementation unless explicitly asked to run the task.
