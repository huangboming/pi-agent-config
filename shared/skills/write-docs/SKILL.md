---
name: write-docs
description: Author, restructure, or audit user, developer, maintainer, and agent-facing documentation and public API docs grounded in real code.
---

# Write Docs

Design, write, restructure, or audit a repository's documentation system and public API docs (`README.md`, guides, references, runnable examples, `AGENTS.md`, and source doc comments such as Rustdoc, TSDoc, or Python docstrings). Use for deliberate doc work or API-doc audits (routine small code edits follow standard coding instructions).

## Core Principles

- **Code is the source of truth:** Inspect actual public exports, CLI flags, config schemas, manifests, and commands before writing or auditing.
- **Single source of truth across audiences:** Give each fact one canonical home and link to it instead of duplicating across `README.md`, guides, references, source API docs, and `AGENTS.md`.
- **Consumer-ready examples:** Installation and usage snippets must work for external consumers (published version, git tag, or real CLI command)—never put monorepo-internal relative paths (`path = "../..."`) in consumer install docs.
- **Proportional structure and hygiene:**
  - Create only layers justified by project scale; small repos or standalone scripts usually need only `README.md` (and `AGENTS.md` when useful). Split oversized reference docs by topic.
  - Rely on native ecosystem doc/test tools—never add unsolicited custom doc-checker scripts (e.g., `docs/check.py`).
  - Use natural paragraph wrapping (do not force 80-column hard breaks copied from legacy sibling repos), keep local paths/private hostnames/credentials out of public docs, and leave `CHANGELOG.md` untouched unless requested.

## Audience & Layer Map

Scale down to the smallest subset keeping each reader's path clear:

| Audience | Core Need | Typical Home |
|---|---|---|
| **User / Integrator** | Problem solved, install, working quickstart, common workflows | `README.md`, `docs/guides/`, runnable `examples/` |
| **API / Protocol Developer** | Exact contracts, invariants, errors, wire/file formats | Source API docs (Rustdoc/TSDoc/docstrings), topic-split `docs/reference/` |
| **Maintainer** | Module boundaries, invariants, trade-offs, release/ops | `docs/architecture.md` (or existing design docs), module comments |
| **Agent** | Concise repo map, hard rules, verification commands | `AGENTS.md` (never duplicate user tutorials) |

## Modes

- **Author / Restructure (default):** Build, rewrite, or reorganize docs and source API docs.
- **Audit (read-only):** Inspect without editing unless requested; report findings grouped by severity with file/symbol locations and minimal fixes.

## Workflow

### 1. Inspect & Align Structure
1. Inspect repo layout, existing docs, `AGENTS.md`, build manifests, and real public surface (exports, CLI `--help`, config schema).
2. Match the project's language, terminology, and doc toolchain without copying obsolete formatting habits from sibling repos.
3. For multi-file creation or restructuring, propose a concise doc map (files, audience ownership, topic splits, removals) and confirm before bulk editing; single-file updates and read-only audits proceed directly.

### 2. Author or Restructure
1. Keep `README.md` focused on orientation, consumer-ready install, minimal working quickstart, and links to deeper docs.
2. Prefer runnable examples (`examples/`, doctests) over unverified pseudo-code, and keep `docs/reference/` topic-split rather than monolithic.

### 3. Public API Doc Contract Pass
When documenting or auditing a library, SDK, CLI, or config surface:
1. Walk the actual exported surface (public modules, types, functions, traits, errors, CLI flags, config keys).
2. Document every non-trivial public item's **observable contract** (purpose, preconditions/invariants, return semantics, error/panic conditions, security/concurrency assumptions) rather than restating symbol names.
3. Reconcile source API docs against narrative `docs/reference/` (no stale symbols, mismatched defaults, or duplicated spec blocks) and include minimal runnable examples at key entry points.

### 4. Verify & Hygiene Check
1. Run the smallest native check proving docs and examples match reality (e.g., `cargo doc --no-deps`, `cargo test --doc`, running `examples/`, checking CLI `--help`, verifying relative links); report skipped checks as unverified.
2. Audit the complete diff against hygiene rules: working links, consumer-ready installs, no local paths/secrets, no unsolicited checker scripts, natural wrapping, and no unrequested `CHANGELOG.md` edits.
