# Vikunja Card Contract

Read this reference when creating, refining, updating a task's `description`, or retroactively backfilling a card.

## Card Unit & Scope Boundary
- **Default unit (`1 card = 1 independent delivery unit`):** For code changes, default to **1 refined card = 1 task branch = 1 PR** (which may contain multiple stage commits). For non-code investigations, spikes, or design work, **1 card = 1 verifiable conclusion or document**.
- **Keep in 1 card (do not over-split):**
  - Tightly coupled steps for one goal or contract change (implementation + callers + tests + docs).
  - Related, low-risk small items in the same repository and theme that naturally review and ship together in one PR—do not split them into separate cards purely for granularity neatness.
  - Intermediate steps that cannot be independently verified or merged (keep them as stages in `## 设计方案` or checkboxes in `## DoD`).
- **Split into multiple cards (linked via `## DoR` prerequisites) only when:**
  - Parts have a clean dependency boundary and benefit from independent review/merge (e.g., core contract redesign before downstream multi-binding migrations or release/archive rebuilds).
  - Changes are independent enough that review rework or blocking on one should not stall merging the other.
  - Work spans different repositories (a card binds to one repo/worktree) or **> 2 independent runtimes/bindings/services**.

## Title Format
- Prefix every title with the target project name: `<项目>：<动作> + <对象/范围> + <目标或结果>`. Normalize rough user-supplied inline titles to this format even for quick Inbox/backlog captures.
- Resolve `<项目>` from the explicitly discussed project, or default to the current repository name (ask first if neither is clear).
- Avoid vague titles such as "优化性能", "修复问题", or "跟进逻辑".

## Markdown `description` (`format: "markdown"`)
Always pass `format: "markdown"` when reading, creating, or updating task descriptions:

```markdown
## Blocked
- <仅在处于 Blocked 列时存在：写明具体阻塞原因与解除条件；移回 Doing、Wait for Review 或 Delivered 时移除此段>

## DoR
- **背景与目标**：<为什么要做 / 解决什么问题>
- **范围与非目标**：<本次做什么、明确不做什么>
- **关键决策与上下文**：<前置依赖、关键约束、核心结论或参考资料>

## 设计方案
<可选，简单任务省略：当讨论已产出具象设计或规格（接口、数据模型、状态流转、边界条件、实施步骤等）时，以自由结构记录已确认的细节；若仓库中已有对应设计文档，只写核心摘要与文件路径>

## DoD
- [ ] <具体交付物或可观察行为变更 1>
- [ ] <具体交付物或可观察行为变更 2>
- [ ] 验证：<具体测试命令、检查项或验收方式>
```

## Grounding & Single-Source-of-Truth Rules
- Base `DoR`, `设计方案`, and `DoD` strictly on confirmed facts from the conversation or inspected code. Never invent unagreed technical choices, file paths, or metrics.
- If a material ambiguity blocks defining scope or acceptance criteria, ask one focused question before drafting.
- Keep `DoR` as concise readiness bullets (already satisfied by discussion) and `DoD` as verifiable `- [ ]` checkboxes checked off only upon user-accepted delivery.
- Include `## 设计方案` only when discussion converged on concrete details worth preserving across sessions; use free-form Markdown rather than compressing it into one `DoR` bullet.
- If the full spec lives in a versioned repository document, summarize key points and cite its file path in `## 设计方案` instead of duplicating it verbatim.
- Once in `Doing`, code and tests are authoritative; update `## 设计方案` only when a material contract or scope decision changes, or when blocking/handing off across sessions.
- **Preview before write:** Draft the proposed `title` and `description` in chat and wait for explicit user confirmation before calling `tasks_create` or `tasks_update` (or attaching `refined`).

## Retroactive Backfill (`Delivered` / `"done"` or `Doing`)
When asked to record an unlinked completed task directly in `Delivered` (including shorthand `"done"`) or an already-underway task directly in `Doing`:
1. Preview the concise `title` and `description` (`## DoR`, plus checked `- [x]` `## DoD` if already delivered) and wait for user confirmation.
2. Create the card (`tasks_create`), move it to the target bucket via `task_bucket_update` (respecting `Doing` WIP=1), and append a `**Delivered**` comment per [comments.md](./comments.md) if delivered.
