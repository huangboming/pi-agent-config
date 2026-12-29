# Review Report Template

Read this reference in Step 3 of [SKILL.md](../SKILL.md) when persisting a review report under `<target-repo>/.agents/reviews/`.

Write the complete report in the user's language using this exact structure:

```markdown
# Review Report

- **Target:** <PR #N | branch diff <base>...HEAD | uncommitted diff | plan path>
- **Repository:** <repo name or absolute path>
- **Ref / HEAD:** <branch / commit SHA / PR URL>
- **Reviewed at:** <YYYY-MM-DD HH:MM>

## Verdict
`approved` | `changes_requested` | `blocked`

## Blocking findings
<Numbered list, or `None.` if `approved`. Each item must include:>
1. **<concise title>**
   - **Location:** `<file>:<line-range>` (or plan section)
   - **Impact / failure path:** <concrete trigger and breakage, or material maintainability/complexity/test/doc cost>
   - **Evidence:** <directly observed code, diff, doc, or command output>
   - **Minimal fix:** <smallest concrete correction>

## Non-blocking notes
<At most 3 genuinely high-signal observations, or `None.`.>

## Verification run
<Exact read-only commands and observed exit codes/outcomes, or `None run (<reason>)`.>

## Remaining blind spots
<Out-of-scope areas or unverified external dependencies.>
```
