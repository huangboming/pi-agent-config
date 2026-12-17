---
name: curate-memory
description: Audit, verify, rewrite, deduplicate, and clean up a project's Magic Context memories and notes against the live repository.
---

# Curate Memory

Audit and tidy Magic Context's durable memories and notes for the current repository so active entries stay accurate, atomic, positively phrased, and free of duplicates or cross-layer noise.

## Hard Invariants

- **Strict read-only SQLite access:** `context.db` is inspected read-only via [inspect_memories.py](./scripts/inspect_memories.py). Apply all mutations strictly through `ctx_memory` and `ctx_note` so embeddings, FTS indexes, and metadata remain intact.
- **Complete `ctx_memory` call shape:** Always pass all four fields (`action`, `content`, `category`, `ids`) on every `ctx_memory` call (pass `content=""` and any valid category for `archive`/`get`, and `ids=[]` for `write`).
- **Verify against the live repository:** Confirm every staleness, path, version, or contradiction claim directly against current files, `git log`/tags, manifests, CI workflows, or harness config before recommending changes.
- **Analyze and confirm before mutating:** Present a structured analysis and tiered cleanup plan first; wait for user approval before running `ctx_memory` or `ctx_note` mutations.
- **Isolate cross-project scope:** Place `ecosystem` and `universe` memories in their own cautious batch, explicitly reporting workspace visibility and sibling-project impact before editing or archiving them.
- **Keep repository files untouched:** Surface `AGENTS.md` overlap, conflicts, or promotion candidates in the report rather than editing repository files during memory curation.

## Workflow

### 1. Full Read-Only Inventory
Run [inspect_memories.py](./scripts/inspect_memories.py) against the current repository (writing to a temporary `/tmp/curate-memory-<timestamp>` directory when the project has many memories so large outputs stay easy to page and reduce):

```bash
python3 <skill-dir>/scripts/inspect_memories.py \
  --repo <repo-root> \
  --out /tmp/curate-memory-<timestamp>
```

- For targeted requests (for example, auditing only defensive phrasing or only `ecosystem` memories), pass `--scope`, `--category`, or `--only-flagged`.
- Read `summary.md` and `memories.md` in full for the requested scope.
- Call `ctx_note(action="read", content="", note_ids=[], filter="all", limit=50)` to inspect live session and smart notes.
- Read `<repo-root>/AGENTS.md` (if present) for cross-deduplication and conflict checking.

### 2. Audit Across 6 Dimensions
Treat the script's pre-scan flags as verification leads, not automatic decisions. Inspect the memories against the live repository across:

1. **Stale or drifted facts:** Outdated pinned versions/tags, completed milestone or phase gates, removed dependencies, moved or nonexistent file paths, already-fixed dev bugs, or renamed harness skills.
2. **Internal contradictions & category errors:** Conflicting memories on the same topic (compare chronologically against current code; keep or update the accurate one and archive the superseded entry) and misclassified categories (`PROJECT_RULES`, `ARCHITECTURE`, `CONSTRAINTS`, `CONFIG_VALUES`, `NAMING`).
3. **Duplicates & overlaps:** Exact duplicates and overlapping generic design principles. Note that `ctx_memory(action="merge")` requires all merged IDs to share the same `category`—for cross-category overlaps, either update categories to match first or update the canonical entry and `archive` the duplicate.
4. **Layering & `AGENTS.md` overlap:**
   - Already covered accurately in `AGENTS.md` -> archive the redundant memory to save `<project-memory>` injection budget.
   - Contradicts `AGENTS.md` -> verify against code and report which side is stale.
   - Durable repository contract missing from `AGENTS.md` -> keep in memory and list as an `AGENTS.md` promotion candidate.
   - One-off task directives, generic retrospective lectures, or harness-level skill rules -> archive.
5. **Format, language & atomicity:** HTML-entity corruption (e.g., `&quot;`), broken syntax, empty `(none mapped yet)` placeholders, minority-language outliers, bloated multi-fact entries, brittle `Mapped files:` enumerations, or temporary version pins where a stable description ages better.
6. **Defensive or prohibitive phrasing:** Rewrite prohibitions (`must not`, `do not`, `never`, `avoid`, `excluded unless`), argumentative qualifiers (`merely`, `solely`, `speculative`, `false-green`, `intentionally`), and negative non-goal lists into positive, observable contracts and boundaries. Where a security or protocol limitation is real, state the positive boundary and reason concisely.

Also review companion stores:
- **`ctx_note`:** Flag landed, abandoned, >30-day stale, or static-snapshot notes for `dismiss` (or promote durable facts into `ctx_memory` before dismissing).
- **`primers` & `user_memories` (read-only):** Report any clearly stale or misplaced entries found in `summary.md` (or via `ctx_search(sources=["primer"])`) as manual follow-ups; do not write to SQLite directly.

### 3. Present Analysis & Tiered Plan
Report concisely in the user's language:
- Current counts (`active`/`archived`, `scope`, `source_type` breakdown) and workspace cross-project visibility.
- Concrete verified findings grouped by the dimensions above (citing exact `#id`s and live repo facts).
- `AGENTS.md` overlap/conflict findings and promotion candidates.
- Companion `ctx_note`, `primers`, and `user_memories` findings.
- A tiered execution plan:
  - **Batch 1 (low-risk, directly verifiable):** Stale versions/paths/format fixes, exact duplicate merges, clearly obsolete or task-scoped archives.
  - **Batch 2 (style, layering & notes):** Defensive-to-positive rewrites, category fixes, overlapping principle merges, cross-layer cleanup, and `ctx_note` dismissals.
  - **Batch 3 (`ecosystem` / `universe`):** Shared-scope memories handled separately with explicit blast-radius context.

Wait for the user to approve which batches to run.

### 4. Execute Approved Batches & Verify
- Apply approved mutations via `ctx_memory` and `ctx_note`. In long multi-batch runs, stamp superseded read dumps with `ctx_reduce` at turn boundaries.
- Re-run read-only verification:

```bash
python3 <skill-dir>/scripts/inspect_memories.py \
  --repo <repo-root> \
  --summary-only
```

- Remove any temporary `/tmp/curate-memory-*` export directory.
- Report before/after counts (`active`/`archived`), touched memory/note IDs, remaining flags, any `AGENTS.md` promotion candidates, and remind the user they can optionally run `/ctx-status` or `/ctx-dream` to inspect or refresh Magic Context state.
