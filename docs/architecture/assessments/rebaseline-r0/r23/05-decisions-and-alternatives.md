# Decision candidates and change-impact matrix

All items below are assessment recommendations, not accepted ADRs. The tracked decision registry still shows ADR 001–034 as Proposed. Changing an ADR to Accepted requires explicit human approval by its owner.

## Decision cards

### C1 — Configuration ownership and compatibility

- **Problem / evidence:** active settings span owner apps, Compose, Make, CI and protected mounts; BC04/BC13 local env files lack tracked examples; defaults and precedence vary by consumer.
- **Current state:** consumer-specific env parsing, no platform-wide configuration service.
- **Alternatives:** component-owned contracts/loaders plus shared naming/secrecy rules (recommend); central config package/service; monolithic environment files.
- **Recommendation / advantages:** preserve component ownership; document common syntax and trust scope; avoid a new global dependency.
- **Costs / risks:** repeated validation code and docs; key rename can break forks/operators; Compose and Make add precedence layers.
- **Migration / compatibility:** inventory first, then one key family at a time with dual-read if needed; retain old name during an explicit deprecation window.
- **Validation / rollback:** precedence/requiredness tests and synthetic templates; CI without local secrets; rollback to prior key and loader if owner contract breaks.
- **Owner / class:** platform + component owners; **RECOMMENDED_FOR_APPROVAL**. ADR approval required only if public ownership or compatibility policy changes.

### C2 — Compose topology

- **Problem / evidence:** six distinct Compose files, overlapping env source paths, persistent state and explicit network boundaries; there is no single topology map.
- **Alternatives:** keep per-use-case files and document topology (recommend first); merge with overlays; move all tools/runtime into one dev container.
- **Recommendation:** preserve composition boundaries, publish service/profile/network/volume index, add effective-model tests before any consolidation.
- **Costs / risks:** multiple files continue to require explicit Make wrappers; a later merge could change project/network/volume identities and security.
- **Migration/compatibility:** metadata-only first. Any topology change has baseline `docker compose config` models, isolated network tests, health/dependency checks, and volume identity migration/rollback.
- **Owner / class:** Platform and BC04/BC06/Gateway/Scout owners; topology index **READY_FOR_SAFE_IMPLEMENTATION**; network changes require threat review.

### C3 — Python/Go workspace and dependency policy

- **Problem / evidence:** Python members share one uv lock; Go deployables have independent modules; no `go.work` or inter-module import; R0.2 previously recommended independent Go modules.
- **Alternatives:** retain current split (recommend); tracked `go.work`; local ignored generated workspace; split Python lock per package.
- **Recommendation:** maintain shared uv resolution while compatible; keep Go modules independent and tested standalone. Allow local Go workspace experiment only for demonstrated co-edit friction, with CI `GOWORK=off`.
- **Costs / risks:** one Python lock constrains dependency ranges; independent Go modules can duplicate compatible dependencies. Workspace can mask missing `go.mod` requirements.
- **Migration/compatibility:** no change now. Re-evaluate with measured resolver conflicts or repeated cross-module edits; retain independent clean builds.
- **Owner / class:** language/package owners; **RECOMMENDED_FOR_APPROVAL** (current state is safe implementation baseline).

### C4 — Repository command/CLI architecture

- **Problem / evidence:** Make contains checks, package tests, Compose lifecycle, migrations, acquisition and operator utilities; side effects/prerequisites are not uniformly advertised.
- **Alternatives:** catalog/help metadata in Make/docs (recommend); dedicated Python repo CLI; Go utility; Rust CLI.
- **Recommendation:** improve command ownership/side-effect map first. Consider typed CLI only when users/install targets and repeated read-only API are documented.
- **Costs / risks:** Make indirection and shell portability remain; a new CLI adds a toolchain, packaging, release, support and duplicated authority.
- **Migration/compatibility:** no command behavior change in first increment. Any wrapper delegates to fixed owner command, does not invent permissions or duplicate domain policy.
- **Owner / class:** Developer Platform; classification **READY_FOR_SAFE_IMPLEMENTATION** for docs/help, **REQUIRES_REQUIREMENTS** for any new CLI. Rust project creation is not approved.

### C5 — Documentation and agent policy lifecycle

- **Problem / evidence:** tracked hierarchy is explicit, but there are many chronological docs and an untracked assessment corpus; local config can look enforcing while explicitly advisory; no archive policy.
- **Alternatives:** current index plus owner docs/history (recommend); one consolidated handbook; generated catalog; bulk archive.
- **Recommendation:** preserve existing records; add provenance/owner/status metadata and concise navigation; define archive policy with owner approval; externalize enforcement from repo-writable configuration.
- **Costs / risks:** new metadata/checks require schema ownership; over-automation can produce false authority; local corpus needs review if future publication desired.
- **Migration/compatibility:** one doc family at a time; keep old path redirects/links and immutable assessments; no changes to ADR states.
- **Owner / class:** Architecture/documentation owner and platform security; **RECOMMENDED_FOR_APPROVAL**.

## Security and architecture impact matrix

| Proposed work | Boundary affected | Risk | Required validation / migration | Rollback | Approval |
|---|---|---|---|---|---|
| Configuration name/default inventory | component→host/Compose/CI | Secret scope or production/test confusion | key-only inventory, synthetic env, env precedence tests, no value logging, fork-consumer scan | restore old loader/key; deprecate with dual-read | owner sign-off; ADR if contract/owner changes |
| Env templates | developer/test bootstrap | accidental credential publication | secret scan; dummy values; mode checks; verify no trusted/live policy in local defaults | revert template, retain local ignored file | component owner |
| Compose profile/network docs | developer and protected worker topology | misleading route/profile claims | inspect rendered model and network-boundary tests before code change | docs-only correction or restore prior topology | security review for network modifications |
| Compose topology change | Gateway↔worker↔source, BC06↔stores | direct acquisition bypass, leaked storage network, orphaned local data | adversarial direct-route tests; ports/health tests; project/network/volume migration plan; BC04–06 vertical tests | retain old file/network/volume while migrating back | architecture + security owner |
| Python workspace dependency change | application/library boundary | shared resolution drift or package import coupling | locked sync/build, tests per member, consumer installation test, architecture checker | restore lock/project metadata | package owners |
| Go workspace experiment | Go deployable release boundary | workspace masks module dependency declarations | `GOWORK=off` format/vet/test/build per module; compare clean consumer build | delete only the experiment in its own reviewed change; no repo-wide deletion | Go owners |
| Make command catalog/wrapper | host tooling and operator authority | hidden mutation or duplicate authorization logic | classification, dry/static path, exact command tests; no secrets in help output | revert wrapper/docs | developer platform owner |
| Rust CLI | repository tooling supply chain | new language dependency, distribution, permission surface | approved requirements/ADR, platform matrix, offline read-only tests, signed release/update owner | remove optional isolated binary/CI job | explicit architecture approval |
| Docs/ADR/AGENTS/skills changes | developer/agent policy | accidental authority or stale source of truth | link/status checks; compare platform permissions and scope language; owner review | restore prior docs/skill | human owner for ADR acceptance/security policy |
| MCP config | agent↔Scout broker identity and tools | bearer-token exposure or false reliance on repo config | managed external policy verification; server-side allowlist; auth/egress tests | disable local endpoint/token; retain protected server-side policy | platform security/admin approval |

## Protected invariants

Every later R2.3 implementation must continue to enforce authorized source acquisition; Gateway policy and quota; protected worker network isolation; BotBuild identity and BotRelease authorization; BC04 run and attempt authority; BC05 output/publication semantics; BC06 custody, digest and receipt semantics; BC13 idempotent work-intake semantics; contract compatibility/versioning; provenance; idempotency; recovery/fencing; secret isolation; CI artifact integrity and required checks. A single PR must not cross several trust boundaries merely to simplify configuration.
