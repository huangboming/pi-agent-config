# Vikunja Timeline Comments (`format: "markdown"`, Append-Only)

Read this reference when posting or verifying structured lifecycle comments on a task.

## Boundary & Discipline
- **Role boundary:** `description` holds the current task contract; `comments` hold the append-only execution timeline. Code and Git remain authoritative—always verify comment context against local `git status`, `HEAD`, and `git worktree list` before acting on it.
- **Append-only:** Only read (`task_comments_list` with `format: "markdown"`, `order_by: "desc"`, `per_page: 5`, `fields: ["id", "comment", "created"]`) and append (`task_comments_create` with `format: "markdown"`). Never edit or delete existing comments.
- **Anti-noise:** Never post per tool call, per minor edit, or during trial-and-error. For a single-stage task completed and delivered in one pass, skip intermediate checkpoints and write only the delivery comment.

## Templates & Triggers

### 1. Stage Checkpoint / Handoff (`**Stage Checkpoint**` or `**Handoff**`)
- **Trigger:** Append automatically (no separate preview confirmation; briefly note in chat) after completing a substantive, verified intermediate stage in `Doing`, when pausing/handing off across sessions, or when moving to `Blocked` with meaningful code or investigation progress.

```markdown
**Stage Checkpoint**
- **现场**：`<repo>` · branch `<branch>` · HEAD `<short-sha>`（worktree: `<path>`, clean / <未提交改动摘要>；无独立 worktree 时省略路径）
- **已完成**：<本阶段落地内容或已满足的 DoD，附关键验证结果>
- **下一步 / 未决**：<下一阶段起点或待确认项；无则省略>
```

### 2. Review Handoff (`**Ready for Review**`)
- **Trigger:** Append directly (no preview confirmation) when submitting a verified task from `Doing` to `Wait for Review` (or leaving it in `Doing` solely because `Wait for Review` is `2/2`).

```markdown
**Ready for Review**
- **代码定位**：`<repo>` · branch `<branch>` · HEAD `<short-sha>`（worktree: `<path>`；审阅：`git diff <base>...<branch>` 或 PR 链接）
- **验证与自检**：`<已执行的验证命令与结果摘要>`；对抗审查：`<模型 (thinking)，无阻塞问题 / 已修复 N 项 / 关键取舍>`
- **审阅关注点**：<可选：核心改动路径、关键取舍或需人工确认的细节；无则省略>
```

### 3. Review Feedback (`**Review Feedback**`)
- **Trigger:** Append **only** on explicit user request (e.g., linking a [review](../../review/SKILL.md) report or manual feedback to a `Wait for Review` card). Keep the card in its current bucket until rework is explicitly pulled into `Doing`.

```markdown
**Review Feedback**
- **结论**：`changes_requested` / `blocked`（报告：`<repo>/.agents/reviews/<file>.md`，可选）
- **阻塞项**：<核心需修改问题摘要；无独立报告时写明具体改动点>
```

### 4. Delivery Receipt (`**Delivered**`)
- **Trigger:** Append during delivery alongside checking off `## DoD` (`- [x]`) and moving the task to `Delivered`. Do not duplicate durable repository guidance that belongs in `AGENTS.md`.

```markdown
**Delivered**
- **交付定位**：<PR 编号/链接或 commit `<short-sha>`（`<branch>` → `<default-branch>`）>
- **验证证据**：`<实际执行的验证命令与结果摘要>`
- **关键取舍 / 遗留**：<可选：重要 review 结论或刻意延后的范围；无则省略>
```
