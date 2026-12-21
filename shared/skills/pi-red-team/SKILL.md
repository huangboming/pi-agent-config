---
name: pi-red-team
description: Run an authorized, fail-closed local red-team security campaign (threat modeling, dynamic PoC probing, and report persistence) in an isolated Pi (tmux) session. Never edits target code.
compatibility: Requires git, tmux, jq, shasum, python3, Pi, and local-vllm/deepseek-v4.1-flash (fail-closed by default when offline with no automatic cloud fallback).
---

# Pi Red Team

Orchestrate deep, authorized offensive security verification against your own repositories—combining **white-box threat modeling by the orchestrator** with **high-frequency dynamic Proof-of-Exploitation probing by the local model** (`local-vllm/deepseek-v4.1-flash`) across services/APIs, client SDKs, cryptographic/wallet modules, CLI/agent guardrails, and multi-repo trust chains.

## Hard Invariants

- **Fail-closed local-model routing (privacy & zero cloud leak):** [launch-redteam.sh](./scripts/launch-redteam.sh) probes `local-vllm/deepseek-v4.1-flash` via `shared/scripts/local_model.py` (defaulting to `high` thinking for `local-vllm/deepseek-v4.1-flash`, which supports `off`/`low`/`high`/`max`, and `medium` for other explicitly authorized models) and **exits `2` without launching** when the local model is offline. It never silently falls back to cloud APIs, keeping unpatched vulnerabilities, PoC payloads, and local test tokens strictly on-device/LAN. Cloud execution (`--model` or `--fallback`) is used **only** when the user explicitly authorizes it for a non-sensitive target.
- **Read-only on product source, isolated `/tmp` execution:** `launch-redteam.sh` injects [red-teamer.md](./references/red-teamer.md) automatically (the orchestrator does not need to read it), disables extensions/skills/prompts, exposes only `read,bash` (no `edit,write`), and fingerprints either a single Git worktree or every child Git repository inside a multi-repo parent workspace (e.g., `v-project/{vgraph,sdk,wallet}`). The child Pi worker must keep all worktrees `UNCHANGED`; only the orchestrator writes under `<target-main-root>/.agents/security/`.
- **Host-safe rules of engagement:** Probes target only isolated `/tmp` harnesses, mock servers, or local instances spawned on `127.0.0.1` ephemeral ports unless the user explicitly authorizes a target endpoint. DoS, graph-amplification, and race probes enforce strict caps (`concurrency <= 32`, `timeout <= 10s`, bounded scaling inputs).
- **Proof-by-Exploitation & independent calibration:** Never accept a static guess or a misread `400/500` error as a confirmed vulnerability. Every `Confirmed` finding requires a reproducible runtime PoC that the orchestrator independently verifies before persisting the report.
- **Bounded-wait handoff (no timer or ad-hoc polling):** After launching or sending a follow-up, report `tmux attach-session -t <session>` (and `tmux switch-client -t <session>` if inside `tmux`), then immediately run [wait-redteam.sh](./scripts/wait-redteam.sh) (default `--timeout 240`). `wait-redteam.sh` exits non-zero with `Wait status: failed` on error/abort/empty output; re-run it while progress advances (up to 4 windows / ~16m before pausing to consult the user; run `inspect-redteam.sh` immediately and abort/retry rather than waiting more windows if the first window emits `Warning:` with `0 toolResult` or progress stalls). Never schedule cron/timers, run `sleep`, or poll `tmux` in a loop.

## Workflow

### 1. Resolve Target, Threat Model & Preflight

1. **Resolve `<target-root>` and `<target-main-root>`:**
   - **Single Git repository (including linked worktrees):** Pass the checkout/worktree to `--repo`. Resolve `<target-main-root>` to the main checkout (parent of `git -C <repo> rev-parse --path-format=absolute --git-common-dir`) so `.agents/security/` persists in the main checkout rather than dirtying temporary worktrees.
   - **Multi-repo parent workspace (e.g., `/path/to/v-project` containing `vgraph/`, `sdk/`, `wallet/`):** Pass the parent directory to `--repo` for cross-repository boundary campaigns; `<target-main-root>` is that parent directory (also read child `<child-repo>/.agents/security/threat-model.md` files when relevant).
2. **Load or bootstrap `<target-main-root>/.agents/security/threat-model.md`:**
   - If it exists, read it and check whether recent code changes introduce new entry points or trust boundaries.
   - If missing, inspect the repository's real entry points, sensitive assets, trust boundaries, and build/test commands, then draft a concise (~40–60 line) threat model using [threat-model-template.md](./references/threat-model-template.md) to approve alongside the campaign brief.
3. **Probe local model & run opportunistic deterministic scanners:**
   - Check local model reachability:
     ```bash
     python3 <skill-dir>/../../scripts/local_model.py probe --model local-vllm/deepseek-v4.1-flash --json
     ```
   - Opportunistically check `command -v` for installed, non-mutating deterministic security tools relevant to the target stack (`gitleaks`, `osv-scanner`, `semgrep` with `--metrics=off`, `govulncheck`, `cargo-audit` / `cargo audit`, `pnpm audit` / `npm audit`, `pip-audit`, or targeted `go test -race`). Run fast high-signal checks (writing any scratch output to `/tmp`) to seed concrete leads; silently skip uninstalled tools without failing or installing packages.

### 2. Design Falsifiable Attack Brief & Align

Select the campaign scope matching the user's request:
- **Diff-Scoped Micro-Pentest:** Focus on uncommitted/branch `git diff` changes, modified parsers/handlers, and callers crossing trust boundaries.
- **Component / Cross-Repo Campaign:** Deep audit of a subsystem (authz matrix, query/graph engine, SDK malicious-peer handling, wallet signing/secret lifecycle, or cross-repo `upstream -> sdk -> wallet` poisoning).

Decompose the attack into **3–6 concrete, falsifiable hypotheses** grounded in inspected `file:line` paths (do not dump vague "pentest everything" prompts onto the local flash model; when a stage covers `> 4` hypotheses, split probing across 2 focused rounds via `send-followup.sh` so each turn stays bounded within ~10m). Present the concise brief (plus the proposed `threat-model.md` draft if bootstrapping/updating) and wait for user approval—unless already approved (when the user explicitly authorizes continuous multi-stage execution after approving the campaign target, proceed across modules without stopping for per-stage confirmation unless scope changes or a blocker arises):

- **When `local-vllm` is ONLINE:** Upon approval, write/update `<target-main-root>/.agents/security/threat-model.md` (do not touch `.gitignore`, assuming `.agents` is already ignored) and proceed to **Step 3**.
- **When `local-vllm` is OFFLINE (Fail-Closed White-Box Mode):** Report the offline reason clearly. Do **not** route dynamic probing to cloud models unless the user explicitly instructs `--model <cloud-model>` for a non-sensitive target. Upon approval of the threat model/scope, complete deep white-box source analysis + local deterministic checks in-session, save `threat-model.md`, and persist a report in **Step 5** with `Dynamic probing: deferred (local-vllm offline)` containing both code-grounded leads and the ready-to-run `# Red-team target` brief for the next online window.

Brief format passed to `launch-redteam.sh` (MUST start with `# Red-team target`):

```markdown
# Red-team target
- Target root: <absolute path to repo or multi-repo workspace>
- Mode: <diff-scoped (<base>...HEAD / uncommitted) | component campaign | cross-repo chain>
- Threat model: <path to .agents/security/threat-model.md>

# Falsifiable attack hypotheses (primary targets)
1. [H1 - <AuthZ / TOCTOU / Malicious Peer / Signing / Leak / Amplification>] `<file>:<line>` — <concrete abuse hypothesis, violated invariant, and suggested probe strategy (e.g., /tmp mock server, barrier concurrency script, crafted harness)>
2. [H2 - <category>] `<file>:<line>` — <hypothesis and runtime proof criterion>
3. [H3 - <category>] `<file>:<line>` — <hypothesis and runtime proof criterion>

# Deterministic preflight leads (if any)
- <high-signal scanner/race/audit pointers to dynamically verify or falsify, or "None.">

# Isolated harness & ROE boundaries
- <verified build/test/start commands, /tmp & 127.0.0.1 ephemeral port setup, synthetic fixtures>
- <explicitly forbidden targets, DoS caps (concurrency <= 32, timeout <= 10s), teardown expectations>
```

### 3. Launch, Await & Multi-Round Deepening

Write the approved brief to a `/tmp` file, launch, immediately remove the `/tmp` file, report the `tmux` attach command, and await completion:

```bash
<skill-dir>/scripts/launch-redteam.sh \
  --repo <target-repo-or-workspace> \
  --session <unique-tmux-session> \
  [--model <provider/model>] \
  [--fallback <provider/model>] \
  [--thinking <level>] \
  < <temporary-brief-file>

<skill-dir>/scripts/wait-redteam.sh \
  --repo <target-repo-or-workspace> \
  --session <unique-tmux-session> \
  [--timeout 240]
```

If `launch-redteam.sh` exits `2` (`local-vllm` went offline just before launch), switch cleanly to the **Fail-Closed White-Box Mode** in Step 2.

**Optional multi-round follow-up (chaining promising leads):**
When Round 1 completes, if a probe surfaced a partial bypass, subtle oracle/error discrepancy, race window, or cross-repo deserialization primitive worth chaining deeper, keep the `tmux` session alive, write a focused Round 2 prompt file under `/tmp`, dispatch via [send-followup.sh](./scripts/send-followup.sh), await via `wait-redteam.sh`, and delete the `/tmp` prompt file once the turn completes:

```bash
<skill-dir>/scripts/send-followup.sh \
  --session <unique-tmux-session> \
  --prompt-file <absolute-tmp-followup-path>
```

### 4. Independently Verify PoCs & Calibrate

Once probing finishes:
1. Check `Worktree integrity:` from `wait-redteam.sh` (or [inspect-redteam.sh](./scripts/inspect-redteam.sh)). If `WARNING: WORKTREE CHANGED SINCE LAUNCH` appears, inspect `git status` / `git diff` across affected repo(s) immediately before proceeding.
2. **Reproduce every claimed `Confirmed` vulnerability independently:** Run the minimal PoC yourself in an isolated `/tmp` directory (cleaning up afterward) or verify the exact code + runtime evidence. Downgrade or discard false positives (such as mistaking a clean `400/403` rejection or broken mock script for an exploit).
3. Assign each finding a calibrated disposition:
   - **Confirmed (PoC verified):** reproducible runtime invariant violation + smallest root-cause fix direction.
   - **Unverified Static Lead:** concrete reachable risk in `file:line`, dynamic verification blocked or deferred (`local-vllm` offline / missing external runtime).
   - **Falsified / Defended:** tested hypothesis where existing controls held.

### 5. Close Session & Persist Security Report

1. If a `tmux` session was launched, close it gracefully via [finish-redteam.sh](./scripts/finish-redteam.sh):
   ```bash
   <skill-dir>/scripts/finish-redteam.sh --session <unique-tmux-session>
   ```
2. Persist the full report to `<target-main-root>/.agents/security/reports/<YYYYMMDD-HHMM>-<target-slug>.md` (append `-r2`, `-r3` on filename collision; never overwrite prior reports) in the user's language:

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

3. Reply in chat with a **concise executive summary only** (do not paste the full report): posture verdict & counts, exact saved report path (and `threat-model.md` path if created/updated), one bullet per confirmed vulnerability or top static lead (`file:line` — impact & fix direction), and key blind spots. Do **not** patch target code unless the user asks to fix the findings next.
