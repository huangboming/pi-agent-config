---
name: pi-red-team
description: Run an authorized, fail-closed local red-team security campaign (threat modeling, dynamic PoC probing, and report persistence) in an isolated Pi (tmux) session. Never edits target code.
compatibility: Requires git, tmux, jq, shasum, python3, Pi, and local-vllm/deepseek-v4.1-flash (fail-closed by default when offline with no automatic cloud fallback).
---

# Pi Red Team

Orchestrate authorized offensive security verification against your own repositories—pairing **white-box threat modeling by the orchestrator** with **high-frequency dynamic PoC probing by the local model** (`local-vllm/deepseek-v4.1-flash`) across APIs/services, SDKs, crypto/wallet modules, CLI guardrails, and multi-repo trust chains.

## Hard Invariants

- **Fail-closed local-model routing (zero cloud leak):** [launch-redteam.sh](./scripts/launch-redteam.sh) probes `local-vllm/deepseek-v4.1-flash` via `shared/scripts/local_model.py` (default thinking: `high` for DeepSeek [`off`/`low`/`high`/`max`]; `medium` for explicitly authorized other models) and **exits `2` without launching** when offline. Never silently fall back to cloud APIs; pass `--model`/`--fallback` for cloud **only** when explicitly authorized for a non-sensitive target.
- **Read-only on product source, isolated `/tmp` execution:** `launch-redteam.sh` injects [red-teamer.md](./references/red-teamer.md) automatically (do not read it in the orchestrator), disables third-party extensions/skills/prompts/MCP, enables `builtin:codemode`, exposes only `read,bash,codemode` (no `edit,write`), and fingerprints single or multi-repo worktrees. Keep all target worktrees `UNCHANGED`; only the orchestrator writes under `<target-main-root>/.agents/security/`.
- **Host-safe rules of engagement:** Probe only isolated `/tmp` harnesses, mock servers, or local `127.0.0.1` ephemeral-port instances unless another endpoint is explicitly authorized. Cap DoS/amplification/race probes (`concurrency <= 32`, `timeout <= 10s`, bounded scaling inputs).
- **Proof-by-Exploitation & independent calibration:** Never accept static guesses or clean `400/500` rejections as confirmed exploits. Every `Confirmed` finding requires a reproducible runtime PoC independently verified by the orchestrator before persisting the report.
- **Bounded-wait handoff:** After launch or follow-up, share the `Attach:`/`Switch:` command and immediately run [wait-redteam.sh](./scripts/wait-redteam.sh) (default `--timeout 240`), following its `Next action:` on `running`/`failed`. Never schedule timers, `sleep`, or poll `tmux`/`inspect-redteam.sh` in a loop.

## Workflow

### 1. Resolve Target, Threat Model & Preflight
1. **Resolve `<target-root>` and `<target-main-root>`:**
   - **Single repo (or linked worktree):** Pass checkout/worktree to `--repo`; `<target-main-root>` is parent of `git -C <repo> rev-parse --path-format=absolute --git-common-dir` so `.agents/security/` persists in the main checkout without dirtying worktrees.
   - **Multi-repo workspace:** Pass the parent directory to `--repo` (`<target-main-root>` is that parent; also read relevant child `<child-repo>/.agents/security/threat-model.md` files).
2. **Load or bootstrap `<target-main-root>/.agents/security/threat-model.md`:** Read existing threat model (updating for new boundaries), or inspect entry points, assets, trust boundaries, and build/test commands to draft a ~40–60 line model using [threat-model-template.md](./references/threat-model-template.md) for approval alongside the brief.
3. **Probe local model & run opportunistic scanners:**
   ```bash
   python3 <skill-dir>/../../scripts/local_model.py probe --model local-vllm/deepseek-v4.1-flash --json
   ```
   Check `command -v` for installed non-mutating stack scanners (`gitleaks`, `osv-scanner`, `semgrep --metrics=off`, `govulncheck`, `cargo audit`, `pnpm/npm audit`, `pip-audit`, targeted `go test -race`), run fast high-signal checks (scratch output in `/tmp`) to seed leads, and skip uninstalled tools without installing packages.

### 2. Design Falsifiable Attack Brief & Align
Match scope to the request (**Diff-Scoped Micro-Pentest** on `git diff` changes, or **Component / Cross-Repo Campaign** on a subsystem or trust chain) and write **3–6 concrete, falsifiable hypotheses** grounded in inspected `file:line` paths (split `> 4` hypotheses across 2 focused rounds via `send-followup.sh` so each turn stays bounded ~10m).

Present the concise brief (plus `threat-model.md` draft if new/updated) and wait for approval unless already authorized (for explicitly approved continuous multi-stage campaigns, proceed across modules without per-stage pauses unless scope changes or a blocker arises).

- **`local-vllm` ONLINE:** Upon approval, save/update `<target-main-root>/.agents/security/threat-model.md` (do not touch `.gitignore`) and proceed to Step 3.
- **`local-vllm` OFFLINE:** Follow **Fail-Closed White-Box Mode** in [report-and-offline.md](./references/report-and-offline.md).

Brief format passed to `launch-redteam.sh` (MUST start with `# Red-team target`):

```markdown
# Red-team target
- Target root: <absolute path to repo or multi-repo workspace>
- Mode: <diff-scoped (<base>...HEAD / uncommitted) | component campaign | cross-repo chain>
- Threat model: <path to .agents/security/threat-model.md>

# Falsifiable attack hypotheses (primary targets)
1. [H1 - <AuthZ / TOCTOU / Malicious Peer / Signing / Leak / Amplification>] `<file>:<line>` — <concrete abuse hypothesis, violated invariant, and probe strategy>
2. [H2 - <category>] `<file>:<line>` — <hypothesis and runtime proof criterion>
3. [H3 - <category>] `<file>:<line>` — <hypothesis and runtime proof criterion>

# Deterministic preflight leads (if any)
- <high-signal scanner/race/audit pointers to dynamically verify or falsify, or "None.">

# Isolated harness & ROE boundaries
- <verified build/test/start commands, /tmp & 127.0.0.1 ephemeral port setup, synthetic fixtures>
- <explicitly forbidden targets, DoS caps (concurrency <= 32, timeout <= 10s), teardown expectations>
```

### 3. Launch, Await & Multi-Round Deepening
Write the approved brief to `/tmp`, launch, immediately remove the temp file, share the `tmux` attach command, and await completion:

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

If `launch-redteam.sh` exits `2`, switch to **Fail-Closed White-Box Mode** in [report-and-offline.md](./references/report-and-offline.md).

**Optional Round 2 follow-up:** If Round 1 surfaces a promising partial bypass, oracle discrepancy, race window, or chaining primitive, keep the `tmux` session alive, write a focused `/tmp` follow-up prompt, dispatch via [send-followup.sh](./scripts/send-followup.sh), await via `wait-redteam.sh`, and delete the `/tmp` prompt file once the turn completes:

```bash
<skill-dir>/scripts/send-followup.sh \
  --session <unique-tmux-session> \
  --prompt-file <absolute-tmp-followup-path>
```

### 4. Independently Verify PoCs & Calibrate
1. Check `Worktree integrity:` from `wait-redteam.sh` (or [inspect-redteam.sh](./scripts/inspect-redteam.sh)); inspect `git status`/`git diff` immediately on `WARNING: WORKTREE CHANGED SINCE LAUNCH`.
2. **Independently reproduce every claimed `Confirmed` vulnerability** in an isolated `/tmp` directory (cleaning up afterward) or verify exact code + runtime evidence; discard false positives.
3. Classify each finding: **Confirmed (PoC verified)** (with minimal root-cause fix direction), **Unverified Static Lead** (reachable `file:line`, dynamic check blocked/deferred), or **Falsified / Defended**.

### 5. Close Session & Persist Security Report
1. Close any launched `tmux` session gracefully:
   ```bash
   <skill-dir>/scripts/finish-redteam.sh --session <unique-tmux-session>
   ```
2. Read [report-and-offline.md](./references/report-and-offline.md) and write the full report in the user's language under `<target-main-root>/.agents/security/reports/`.
3. Reply in chat with a **concise executive summary only** (do not paste the full report): posture verdict & counts, saved report and `threat-model.md` paths, one bullet per confirmed vulnerability or top static lead (`file:line` — impact & fix direction), and key blind spots. Do **not** patch target code unless asked next.
