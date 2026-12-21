---
name: write-docs
description: Author, restructure, or audit user, developer, maintainer, and agent-facing documentation and public API docs grounded in real code.
---

# Write Docs

Design, write, restructure, or audit a repository's documentation system and public API docs (`README.md`, guides, references, runnable examples, `AGENTS.md`, and source doc comments such as Rustdoc, TSDoc, or Python docstrings).

Use this skill for deliberate documentation work or API-doc audits. For routine small code changes, standard coding instructions already cover minimal contract-sync updates.

## Core Principles

- **Code is the source of truth:** Inspect actual public exports, CLI flags, config schemas, package manifests, and commands before writing or auditing. Never infer signatures, defaults, or behavior.
- **Single source of truth across audiences:** Give each fact one canonical home and link to it instead of duplicating explanations across `README.md`, guides, references, source API docs, and `AGENTS.md`.
- **Human mental model, positive framing:** Organize around what the reader wants to accomplish and how the system behaves—not raw internal module layout or protocol dumps. Describe current behavior, prerequisites, and real constraints positively; never add unsolicited migration guides, internal runtime narratives, or defensive non-goal inventories.
- **Consumer-ready examples:** Installation and "use it in your project" snippets must work for external consumers (published version, git tag, or real CLI command). Never put monorepo-internal relative paths (such as `path = "../..."`) into consumer-facing install instructions.
- **Proportional structure and hygiene:**
  - Only create documentation layers the project's scale justifies; small repos or standalone scripts usually need only a clean `README.md` (and `AGENTS.md` when useful).
  - Split oversized reference docs by topic when a single file mixes distinct concerns.
  - Never add unsolicited custom doc-checker scripts (such as a bespoke `docs/check.py`); rely on the ecosystem's native doc and test tools unless the user explicitly asks for a script.
  - Use natural paragraph wrapping; do not impose forced 80-column hard line breaks just because an unrelated or legacy sibling project uses them.
  - Never leak local absolute paths, private hostnames, personal machine setup, or credentials into public docs.
  - Leave `CHANGELOG.md` untouched unless explicitly requested (when editing it, follow the repository's convention or Keep a Changelog).

## Audience & Layer Map

Scale down to the smallest subset that keeps each reader's path clear:

| Audience | Core Need | Typical Home |
|---|---|---|
| **User / Integrator** | What it solves, installation, working quickstart, common workflows | `README.md`, `docs/guides/`, runnable `examples/` |
| **API / Protocol Developer** | Exact contracts, invariants, errors, wire/file formats | Source API docs (Rustdoc/TSDoc/docstrings), topic-split `docs/reference/` |
| **Maintainer** | Module boundaries, invariants, key trade-offs, release/ops procedures | `docs/architecture.md` (or existing design docs), module comments |
| **Agent** | Concise repo map, hard rules, verification commands | `AGENTS.md` (never duplicate user-facing tutorials) |

## Modes

- **Author / Restructure (default):** Build, rewrite, or reorganize documentation and source API docs.
- **Audit (read-only):** When asked to audit or review existing docs or public API documentation, inspect without editing files unless requested, and report concrete findings grouped by severity with exact file/symbol locations and minimal fixes.

## Workflow

### 1. Inspect & Align Structure
1. Inspect the repository layout, existing docs, `AGENTS.md`, package/build manifests, and the real public surface (exported symbols, CLI help, config options).
2. Match the target project's language, terminology, and documentation toolchain while avoiding obsolete formatting habits copied from unrelated sibling projects.
3. For multi-file creation or restructuring, present a concise proposed doc map (files, audience ownership, topic splits, and removals) and confirm before bulk editing. Single-file updates and read-only audits can proceed directly.

### 2. Author or Restructure
1. Keep `README.md` focused on clear orientation, consumer-ready installation, a minimal working quickstart, and links to deeper docs.
2. Write scannable prose with concrete, copy-pasteable examples backed by real code paths. Prefer runnable examples (`examples/`, doctests) over unverified pseudo-code.
3. Keep `docs/reference/` focused on precise contracts and split by topic rather than dumping unrelated specifications into one file.

### 3. Public API Doc Contract Pass
When documenting or auditing a library, SDK, CLI, or configuration surface:
1. Walk the actual exported surface (public modules, types, functions, traits, errors, CLI flags, config keys).
2. Check that every non-trivial public item documents its **observable contract**—purpose, preconditions/invariants, return semantics, error/panic/exception conditions, and security or concurrency assumptions—rather than merely restating the symbol name.
3. Check consistency between source API docs and narrative `docs/reference/` (no stale symbols, mismatched defaults, or duplicated spec blocks), and ensure key entry points have minimal runnable examples where supported.

### 4. Verify & Hygiene Check
1. Run the smallest native verification that proves docs and examples match reality (for example `cargo doc --no-deps`, `cargo test --doc`, building/running `examples/`, checking CLI `--help`, and verifying internal relative links resolve). Report any check that could not run as unverified.
2. Inspect the complete diff against hygiene rules: working links, consumer-ready install snippets, no local paths or personal/secret data, no unsolicited helper scripts, no forced line wrapping, and no unrequested `CHANGELOG.md` changes.
