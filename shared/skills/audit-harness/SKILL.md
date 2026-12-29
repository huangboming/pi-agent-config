---
name: audit-harness
description: Audit recent Pi and Antigravity CLI (agy) conversation logs to identify actionable improvements for shared instructions, skills, and prompts.
---

# Audit Harness

Analyze recent Pi and `agy` conversation logs against the current `pi-agent-config` baseline to surface evidence-backed, high-signal improvements for `shared/instructions/`, harness-specific `instructions.md`, `shared/skills/`, and prompt templates—without bloating always-on context or recommending already-solved or project-specific items.

## Hard Invariants

- **Strict privacy & read-only logs:** Only read conversation transcripts (`~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript.jsonl` and `~/.pi/agent/sessions/**/*.jsonl`). **Never** read credentials, auth/OAuth/account files, settings, or secrets. Always run [extract-sessions.py](./scripts/extract-sessions.py) so common secret patterns are redacted before analysis.
- **Read-only on repositories until approved:** Inspection and reporting never edit `pi-agent-config` or any other repository. Present prioritized, pick-and-choose recommendations first and modify files only after user approval.
- **Keep user-level vs. project-level strictly separate:** Project-specific workflows or domain rules (e.g., a single repo's release script, ledger format, or UI details) do **not** belong in `pi-agent-config`; classify them explicitly as out of scope (pointing to project `AGENTS.md` or `.agents/*.md` instead).
- **Deduplicate against current HEAD:** Always inspect current `shared/instructions/`, `harnesses/*/instructions.md`, `shared/skills/`, `harnesses/*/resources.json`, and recent `git log` before making recommendations so issues already fixed earlier in the audit window are excluded rather than re-proposed.
- **Anti-bloat discipline:** Always-on instructions consume tokens on every turn. Only recommend changes backed by repeated patterns or concrete high-impact failures (citing harness, session short ID, date, turn number, and brief quote); prefer tightening/merging existing rules over appending verbose prose.

## Workflow

### 1. Inspect Current Harness Baseline
In the `pi-agent-config` workspace, inspect:
- `shared/instructions/*` and `harnesses/*/instructions.md` (note any rule present on only one harness in case the other harness hit that exact failure mode)
- `shared/skills/*/SKILL.md` (plus key `references/` where relevant)
- `harnesses/*/resources.json` and `harnesses/pi/package.json`
- `git log -n 20 --oneline` (to recognize pain points already resolved within the audit window)

### 2. Extract & Sanitize Recent Logs
Run [extract-sessions.py](./scripts/extract-sessions.py) to extract recent interactive turns into a temporary directory outside the repository (pass `--exclude-session <current-conv-id>` when known so the current audit session is excluded):

```bash
python3 <skill-dir>/scripts/extract-sessions.py \
  --days 14 \
  --batches 4 \
  --out /tmp/audit-harness-<timestamp> \
  [--exclude-session <current-session-id>]
```

- Default window is `14` days unless the user specifies another range (`--days`), with `--batches` as the minimum batch count and `--max-batch-kb` (default `96`) auto-splitting larger windows so local batches stay bounded.
- The script filters out automated child-worker sessions (`pi-adversarial-review`, `pi-real-test`, `pi-red-team`, `pi-stage-execute`, and `Repository:` verification-review prompts), drops pre-cutoff turns from long-running sessions by turn timestamp, redacts common secret patterns, and writes `stats.json`, `index.json`, and balanced `chunks/batch_*.md` files.
- Note for sandboxed environments: reading `~/.pi/agent/sessions` and sibling conversations in `~/.gemini/antigravity-cli/brain` requires explicit user approval outside the workspace sandbox; keep only this single read-only extraction step unsandboxed and do all downstream analysis on the extracted digest.

### 3. Read Full Batches (No Cherry-Picking)
Read `stats.json`, then cover **all** generated `chunks/batch_*.md` files in full—preferring local `local-vllm/deepseek-v4.1-flash` when reachable so raw transcripts stay local and save cloud tokens, and falling back directly to the harness's native path (never `openai-codex/gpt-6.3-astra`) when unavailable:

1. **Try local batch extraction first** via [analyze-batches.py](./scripts/analyze-batches.py) (2s preflight probe against Pi's local `models.json`, sequential `--concurrency 1` with `300s` per-batch timeout by default; in sandboxed `agy`, this single HTTP call to local vLLM requires running outside the sandbox):

```bash
python3 <skill-dir>/scripts/analyze-batches.py \
  --dir /tmp/audit-harness-<timestamp>
```

   - **Exit `0` (`completed`):** Read all generated `/tmp/audit-harness-<timestamp>/analysis/batch_*.md` files in full (spot-checking the corresponding `chunks/batch_*.md` lines whenever verifying an exact quote or ambiguous context before Step 4).
   - **Exit `2` (`unavailable`):** Note the printed unavailability reason and immediately fall back to the native path—in `agy`, launch parallel read-only `research` subagents (one per `chunks/batch_*.md`); in `pi`, read all `chunks/batch_*.md` directly in full.
   - **Exit `3` (`partial` / `failed`):** Read every succeeded `analysis/batch_*.md` and cover only the listed failed `chunks/batch_*.md` files via the native path so coverage stays 100%.

2. **Extract concrete, cited observations across 4 lenses** (applied by both local extraction and native fallback):

1. **Repeated workflows / task patterns:** Multi-step cross-repo flows repeated manually -> candidate **new shared skills** (check whether repo-specific differences should live in on-demand `.agents/*.md` instead of per-repo duplicate skills).
2. **User corrections, pushbacks & behavioral steering:** Agent mistakes, over-engineering, unverified claims, silent test downgrades, unwanted docs/tests, wrong scope/rollout order, language mismatch -> candidate **`shared/instructions/`** or harness `instructions.md` refinements.
3. **Existing skill friction & edge cases:** Concrete bugs, ID/state confusion, double-preview friction, or missing paths in current skills -> **targeted fixes** to existing `shared/skills/`.
4. **Short repeated prompt patterns:** High-frequency terse opening prompts with fixed constraints that do not warrant a full skill -> candidate **prompt templates** (e.g., `harnesses/pi/prompts/`).

### 4. Synthesize, Filter & Report
Cross-check every candidate against Step 1 (current `HEAD`), discard already-resolved and one-off items, and present a concise, decision-ready report in the user's language:

1. **Executive summary & dataset scope:** Date range, interactive session count per harness (and excluded automated sessions), total user turns analyzed, and top 3–4 highest-ROI recommendations.
2. **Proposed changes grouped by destination** (each item with frequency, exact session/turn citations, and minimal proposed boundary):
   - `shared/instructions/` (and any cross-harness promotion candidates)
   - Targeted fixes to existing `shared/skills/`
   - New `shared/skills/` (only genuinely cross-repo multi-step workflows)
   - Short prompt templates (only if justified)
3. **Explicitly excluded items:**
   - Already solved in recent commits (with commit hashes)
   - Project-specific patterns (noting which project's `AGENTS.md` or `.agents/*.md` they belong to instead)
4. **Next action:** Ask which group the user wants to review and apply first; remove the temporary `/tmp/audit-harness-*` directory once analysis is finished.
