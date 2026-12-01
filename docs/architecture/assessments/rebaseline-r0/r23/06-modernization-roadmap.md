# Modernization roadmap

## Relationship to the existing roadmap

The tracked `docs/roadmap/implementation.md` is a post-S1 implementation chronology, not a numbered R2.3 roadmap. The identifiers below preserve the user’s proposed sequence as provisional next increments; they do not renumber completed milestones or update the tracked implementation roadmap. R2.3.1 is this assessment. Each future increment requires its own approved scope/decision gate.

## Dependency-ordered increments

| Increment | Objective and first PR boundary | Dependencies / decision gate | Complexity / value |
|---|---|---|---|
| **R2.3.2 — Configuration ownership and naming** | **First safe implementation.** Publish a verified config contract/inventory and fill missing BC04/BC13 example templates. In first PR: documentation + synthetic, non-secret example files only; no runtime key rename/default change. A separate follow-on may normalize one owner-approved key family. | R2.3.1 accepted as evidence baseline; BC04/BC13/platform owners approve ownership, precedence, compatibility/deprecation. Tests required before changing code. | Medium / high: improves setup, fork safety and trust-scoped configuration. |
| **R2.3.3 — Developer bootstrap and environment validation** | Reproducible, non-mutating local preflight for documented tools and config presence; classify make targets by host requirement and side effect. Keep app commands with owners. | R2.3.2 contract; supported macOS/Linux versions, shell/Python/uv/Go/Docker requirements decided. | Medium / high: removes hidden setup assumptions without moving runtime. |
| **R2.3.4 — Compose topology and profiles** | Add topology metadata and rendered-model assertions; only then consider small per-file profile or naming changes. Preserve service/volume/network identities. | R2.3.2 config files; R2.3.3 preflight; security approval for any network boundary change. | Medium-high / high: reduces operational ambiguity, security-sensitive. |
| **R2.3.5 — Monorepo dependency governance** | Keep independent Go module gates explicit, document workspace/fork policy, tighten package ownership/dependency metadata only where evidenced. No `go.work` or package move in baseline PR. | Actual dependency edges and owners; any library promotion requires named second consumer/stable API. | Low-medium / medium: makes extension and lock behavior clear. |
| **R2.3.6 — Documentation authority and lifecycle** | Owner/status/snapshot metadata and concise architecture navigation; explicit archive and ADR lifecycle policy proposal. Preserve all historical docs. | Human approval of authority and retention policy; R2.3.1 decision register; agree whether any Proposed ADR needs review. | Medium / high: reduces contradictory guidance without losing traceability. |
| **R2.3.7 — Tooling architecture decision** | Requirements/experiment only: compare Make/Python/Go/Rust for a named read-only repo task. Possible pilot is inventory schema validation, isolated from runtime authority. | R2.3.3 command data, named users/install targets, supported platforms and update owner; explicit approval before creating package. | Medium-high / uncertain: do only if current friction is measured. |

## Common increment template

Each increment begins from an exact `main` SHA and includes objective, included/excluded paths, owner, dependencies, accepted decisions, compatibility contract, migration and rollback, tests, CI/ruleset gates, PR boundary and closure evidence. Start with read-only metadata or one owner-scoped change. Do not combine config, network, contract and package ownership changes in one PR.

### R2.3.2 acceptance criteria

- Config entries include exact name, owner, consumer, source path, type, default/requiredness, validation, precedence, secret sensitivity, environment and trust boundary.
- `.env.execution-coordination.example` and `.env.work-intake.example` use synthetic values and role separation; any existing template naming pattern is confirmed with owners.
- CI remains independent of developer secrets and local operational data; protected environment stays outside committed files.
- Existing keys remain accepted; no production behavior changes in the initial documentation/templates PR.
- `make governance-check`, `make check`, secret scan, config inventory validator and complete seven-job CI pass.
- A subsequent key change has dual-read/deprecation and rollback only after explicit owner approval.

Relative complexity is planning estimate only (low/medium/high); no calendar estimates are claimed. The first implementation increment is R2.3.2 because the evidence has identified real scope and consumer ambiguity, while runtime changes are still not yet justified. Documentation-only ownership work is safe; renames/default changes are a separate decision gate.
