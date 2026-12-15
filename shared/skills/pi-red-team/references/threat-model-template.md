# Threat Model: <Repository or Multi-Repo Workspace Name>

- **Scope:** `<single repo | multi-repo workspace: repo-a, repo-b, ...>`
- **Last reviewed:** `<YYYY-MM-DD>` (`<branch / commit SHA>`)

## 1. Crown Jewels & Hard Invariants
List the security properties that must hold under all inputs, states, and concurrency conditions:
- **Secrets & key material:** `<e.g., private keys, mnemonics, session tokens never appear in logs, error strings, temp files, crash dumps, or world-readable storage>`
- **Authorization & isolation:** `<e.g., tenant/account/node boundaries, signed-payload vs. user-visible intent equivalence, replay/nonce uniqueness>`
- **State & math integrity:** `<e.g., balance/quota conservation under concurrent requests, precision/overflow bounds, atomic failure rollback>`
- **Availability & resource bounds:** `<e.g., bounded graph traversal depth/fan-out, request size/recursion caps, timeouts on untrusted peers>`

## 2. Attack Surface & Untrusted Inputs
Enumerate every boundary where untrusted or cross-component data enters:
- **Inbound interfaces (APIs / CLI / RPC / IPC / files):** `<exact routers, handlers, CLI entry points, or file parsers>`
- **Outbound / peer responses (SDKs & clients):** `<upstream HTTP/WS/RPC responses, redirects, serialized payloads treated as untrusted>`
- **Cross-component trust chains (if multi-repo):** `<e.g., poisoned vgraph query response -> sdk parser -> wallet signing/state transition>`

## 3. Trust Assumptions & Intentional Non-Goals
Document accepted architectural assumptions so red-team runs do not waste turns reporting intentional design boundaries:
- `<e.g., local OS user with direct filesystem access to 0600 keystore is trusted; TLS termination handled by upstream proxy; experimental CLI flag X is dev-only>`

## 4. Isolated Local Harness & Rules of Engagement
Exact, verified recipes for building and probing the target safely in `/tmp` without touching real user state or shared environments:
- **Build / test runner:** `<exact build, unit test, race-detector, or fuzz commands>`
- **Isolated startup / mock recipe:** `<how to launch an isolated instance on 127.0.0.1:<ephemeral-port> with temp DB/HOME, or how to invoke SDK/wallet harnesses from /tmp>`
- **Safe test credentials / fixtures:** `<synthetic test seeds, mock tokens, or fixture paths safe for local adversarial testing>`
- **Host-safety caps:** `Concurrency <= 32, per-probe timeout <= 10s, bounded amplification inputs (prove super-linear growth via timing/counters, never host OOM).`

## 5. Priority Abuse Paths & Hotspots
High-risk modules, complex state machines, custom parsers, or previously fragile areas to prioritize:
1. `<module/file:line — specific business-logic, concurrency, parser, or cryptographic risk>`
2. `<module/file:line — specific trust-boundary or error-handling risk>`
