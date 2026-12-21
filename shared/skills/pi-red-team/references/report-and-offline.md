# Red-Team Report Template & Offline White-Box Mode

Read this reference when `local-vllm` is offline (fail-closed white-box mode) or when writing the final security report in Step 5.

## Fail-Closed White-Box Mode (`local-vllm` Offline)

When the local model probe or `launch-redteam.sh` exits `2` (local model offline):
1. Report the offline reason clearly. Do **not** route dynamic probing to cloud models unless the user explicitly authorizes `--model <cloud-model>` for a non-sensitive target.
2. Once the user approves the threat model and scope, run deep white-box source analysis plus non-mutating deterministic local checks in-session.
3. Save/update `<target-main-root>/.agents/security/threat-model.md`.
4. Persist a report using the template below with `Execution mode: White-box + deterministic only (local-vllm offline)` and `Dynamic probing: deferred (local-vllm offline)`, placing code-grounded leads and the ready-to-run `# Red-team target` brief under `## Unverified Static Leads & Deferred Probes`.

## Final Report Persistence & Template

Save the full report to `<target-main-root>/.agents/security/reports/<YYYYMMDD-HHMM>-<target-slug>.md` (append `-r2`, `-r3` on filename collision; never overwrite prior reports) in the user's language:

```markdown
# Security Red-Team Report

- **Target:** <repo or workspace path> (<mode / ref / commit SHA>)
- **Threat model:** `<path to .agents/security/threat-model.md>`
- **Execution mode:** `<Dynamic (local-vllm/deepseek-v4.1-flash) | White-box + deterministic only (local-vllm offline)>`
- **Date:** <YYYY-MM-DD HH:MM>

## Posture Verdict
`vulnerable` | `leads_only` | `resilient` | `blocked`

## Confirmed Vulnerabilities (Independently Verified)
<Numbered list, or `None.`. For each item: severity, `file:line`, violated invariant, self-contained `/tmp` PoC, observed proof, and minimal fix recommendation.>

## Unverified Static Leads & Deferred Probes
<Numbered list of code-grounded leads or offline-deferred dynamic briefs, or `None.`.>

## Falsified Hypotheses & Deterministic Checks
<Concise summary of hypotheses tested where defenses held, plus any deterministic scanner commands and outcomes.>

## Remaining Blind Spots
<Out-of-scope components, unexercised external integrations, or resource-capped paths.>
```
