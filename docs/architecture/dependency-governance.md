# Multilingual module and dependency governance

**Status: implementation guidance; architecture decisions that require approval remain Proposed.** This page turns the current module layout and existing fitness functions into contribution rules. It does not approve a new package boundary, change an ADR, or alter dependency resolution.

## Vocabulary and ownership

These units are distinct and must not be collapsed into a generic “module” count:

| Unit | Current repository meaning | Authority |
|---|---|---|
| Python distribution | A `pyproject.toml` project with a distribution name and dependencies. | The owning project's manifest. |
| Python import package | Importable source package, usually under `src/`; its name may differ from distribution name. | Package source and explicit exports. |
| uv workspace member | One of the 11 projects listed in root `tool.uv.workspace.members`. | Root `pyproject.toml` plus member manifest; resolution is shared through root `uv.lock`. |
| Python workspace root | Root development-tool project. It has `package = false`; it is not a workspace member or product distribution. | Root `pyproject.toml`. |
| Go module | A module rooted at a `go.mod`, with its own module path and dependency resolution. | That module's `go.mod` and, when dependencies require it, `go.sum`. |
| Go package | A directory compiled/imported within a Go module. `internal/` constrains Go import visibility; it is not a separate module. | Package source and Go compiler rules. |
| Application/composition | Code that owns an executable or wires owner interfaces. A composition can span contexts without owning their state. | Application source and documented composition boundary. |
| Library | A cohesive reusable API with an accountable owner and named consumers. | [Library Architecture](libraries.md), including its maturity and extraction criteria. |
| Contract | Language-neutral wire schema or protocol owned/versioned by its bounded-context owner. | `contracts/` and the contract owner; not an implementation package. |

The machine-readable [module ownership catalog](../../config/development/module-ownership.json) records stable component identity, manifest, responsibility, owner status, context association, and evidence. `make module-ownership-check` verifies the catalog against actual uv members, Python distribution names, Go modules and module paths. A `review_required` owner is explicit uncertainty, not an assigned team. The root tooling project remains without an accountable owner identified in canonical evidence. The library manifests identify `platform-observability`, `bc15-bot-build-contract`, and BC08 as the respective internal-library owners; these labels do not imply an organization chart or public API commitment.

| Current package/module | Ownership classification | Boundary note |
|---|---|---|
| Scout | BC14 | Context-owned application; keep Scout domain and persistence private. |
| Collector Engineering; Scrapy Collector | BC15 | Build/runtime semantics stay BC15-owned; the worker remains an execution adapter. |
| Execution Coordination | BC04 | Run, attempt, cancellation and finalization authority remains BC04. |
| Acquisition Output | BC05 | OutputSet and publication semantics remain BC05. |
| Work Intake | BC13 | Logical input/submission ownership does not transfer BC04 run authority. |
| Contract Resolution | BC08 | Resolves exact contract identity; it does not approve contracts or releases. |
| BotBuild verification | `bc15-bot-build-contract` library owner; BC15 context | Integrity primitive; it does not authorize release or execution. |
| Observability | `platform-observability` library owner | Internal experimental package consumed by Scout; no new consumer or API expansion is approved here. |
| Acquisition Application | Application composition | Wires owner interfaces across BC04/05/06/15; does not take their state or decisions. |
| Acquisition Lifecycle | Application composition | Initial composition spans source, policy, release and execution capabilities; context ownership remains local. |
| Acquisition Gateway | Platform capability | Network-facing authorization and egress boundary; not a reason to create a shared HTTP library. |
| Artifact Custody | BC06 | Owns artifact identity, integrity, location and custody semantics. |

The root uv project is distinct from its 11 member distributions. The two Go modules are independent: Gateway has no third-party module requirements in its current `go.mod`; Artifact Custody has its own `go.mod` and `go.sum`. No tracked `go.work` exists. This census reflects current manifests, not a target count.

## Dependency rules and enforcement

| Rule | Policy | State and verification |
|---|---|---|
| DEP-OWN-001 — one owner | Each application/domain state and decision has one bounded-context owner. A composition may depend on owner interfaces but does not acquire ownership by orchestration. | **Enforced for catalog identity**: owner references must resolve or be explicitly `review_required`. Architecture review still judges domain ownership. |
| DEP-PY-001 — declared workspace membership | A Python package consumed locally must be an explicit uv member with its own manifest and owner. Member runtime requirements belong in that member's project metadata; root dev dependencies do not become every application's runtime dependencies. | **Enforced**: catalog entries match root workspace members and distribution names. Lock resolution remains owned by uv. |
| DEP-IMPORT-001 — Python first-party imports | Every statically discovered first-party import in registered production roots must map to the reviewed allowlist. Production roots cannot import acceptance/test packages. | **Enforced by existing `tooling/check_architecture.py`**. It parses literal Python AST imports; it does not resolve computed imports, plugins, subprocesses or runtime wiring. Extend that owner-maintained rule only with evidence and tests; do not copy the import graph into the catalog. |
| DEP-DIR-001 — dependency direction | Domain code must not depend on adapters, databases, brokers, frameworks, AI or workers. Adapters implement owner ports; compositions wire owners. Cross-context data access uses published contracts/APIs, not another context's tables or internal models. | **Advisory beyond existing specific checks**. The Python allowlist contains explicit cross-component edges; its presence means the static check allows the edge, not that every edge has a reviewed exception record. New or changed cross-context edges need owner and contract review. |
| DEP-TEST-001 — test support | Production packages must not import acceptance/test-only packages. Test code may consume production public interfaces and fixtures owned for that test boundary. | **Enforced for literal Python imports** by existing architecture check. Go test visibility follows Go package/module rules; no repository-wide Go import classifier exists. |
| DEP-GO-001 — module isolation | Each Go deployable owns its module path and manifests; test/build from that module. Do not add `replace` or workspace resolution to mask a missing module dependency. | **Manifest independence verified**; CI/Make test the modules separately. Commands do not explicitly set `GOWORK=off`, so CI's effective workspace mode is a recorded gap if a parent/local workspace is introduced. |
| DEP-CONTRACT-001 — language boundary | Cross-language collaboration uses versioned, owner-governed wire contracts and consumer adapters. Do not share implementation models or persistence as an API. | **Review and contract tests** at current consumers; there is no universal schema-compatibility fitness function. |
| DEP-TOOL-001 — tooling | Repository tooling may orchestrate tests and operations but must not become a production dependency. Production packages do not import `tooling`. | **Partly enforced** by the Python import allowlist and production-to-test check; Go/Python invocation and dynamic-loading edges require review. |

Classify dependencies as **COMPLIANT**, **CONFIRMED_VIOLATION**, **ACCEPTED_EXISTING_EXCEPTION**, **REVIEW_REQUIRED**, or **UNKNOWN** in review evidence. An allowlisted Python edge is statically permitted, but is not automatically an `ACCEPTED_EXISTING_EXCEPTION`; record that label only when its owner, purpose and compatibility are explicit. R0.1/R0.1b dependency inventories were reviewed as historical evidence; their local untracked source files remain noncanonical and were not copied into this change. The tracked R2.3.1 assessment and current checker were revalidated for this increment. No import, module, or runtime dependency was changed here.

Static import checks cannot establish the absence of dynamic/runtime dependencies. Go compilation and tests prove only the package/build paths exercised by those commands. Treat unresolved discovery as `UNKNOWN`, not as compliant.

## Python workspace policy

- Keep the current explicit 11-member uv workspace and shared `uv.lock` while projects have compatible resolution and meaningful local consumers. Workspace membership is a development-resolution convenience; it does not make every member a single deployable or share runtime dependencies.
- Each member owns its `pyproject.toml`, runtime dependencies, import surface, tests and packaging claims. Add a member only when an actual app/test consumes it and ownership is documented. Keep root tooling-only dependencies in the root dev group unless a product package needs them at runtime.
- Use the member's declared dependencies for direct imports; do not rely on an incidental transitive dependency. Update `uv.lock` when manifest constraints or workspace membership change and test locked resolution and consumers. Do not delete dependencies solely from static import search: dynamic imports, plugin entry points and generated paths need owner review.
- Editable workspace resolution is not proof of independent distribution. If a package claims distribution outside this repository, build and install its artifact in an isolated consumer test and define API/runtime compatibility first.
- Optional and test-only dependencies stay scoped to the package/tool/test that needs them. A shared lockfile is not a reason to expose a dependency as runtime for all applications.

No workspace membership, lockfile or dependency version changed in R2.3.5.

## Go module policy and workspace decision

Keep Acquisition Gateway and Artifact Custody as independent modules with stable VCS paths and module-local manifests. Use `internal/` for implementation packages that must not be imported outside their intended parent tree; export packages only when a named consumer needs a supported API. Avoid module path changes and `replace` directives without a compatibility/migration decision. Keep toolchain declarations aligned with supported CI and module owner requirements, and run format, vet, tests, race and vulnerability gates for each module as appropriate.

| `go.work` option | Benefits | Costs and disposition |
|---|---|---|
| A. No tracked workspace (current) | Module-local resolution matches independent consumer builds and release boundaries. | Preferred. Existing workflows test modules separately; no cross-module source import or repeated co-edit friction demonstrates need. |
| B. Local-only workspace | Could simplify a measured workflow that repeatedly edits both modules together. | Experiment only after evidence; document setup and always retain independent module validation. It must not change release/CI resolution. |
| C. Tracked workspace | Convenient coordinated local builds and tests for multiple modules. | Not recommended now: changes dependency selection, can hide missing module declarations and makes repository builds diverge from module consumers. Requires owner approval, a concrete use case, reproducibility analysis, and CI proving both workspace and isolated builds. |

No `go.work` is created by this increment. The catalog checks Go module paths and registration, not Go package import architecture or workspace selection.

## Shared-library admission and lifecycle

Use the existing maturity policy in [Library Architecture](libraries.md). Before extraction, the proposal must identify:

1. A cohesive responsibility and explicit exclusions.
2. A named accountable owner and actual consumer(s), or a documented platform requirement that justifies one consumer.
3. Stable semantics that are genuinely common—not merely similar code with different auth, transaction, retry, error, retention or resource-lifecycle rules.
4. Why an owner-local implementation or maintained third-party package is insufficient.
5. A dependency direction that does not import deployables, private domain models, adapters or test-support code into a production library.
6. Independent tests and consumer conformance tests, including compatibility/security cases.
7. Packaging, visibility, supported runtime, versioning, deprecation and support cost proportionate to actual consumers.
8. A migration and rollback that preserves imports, contracts, data semantics and deployable independence.

Reject generic `common`, `utils`, `helpers`, or `shared` buckets. A shared library must not acquire business policy from its consumers. Useful categories are domain-owned libraries (only where the domain owner publishes an intentional capability), platform technical libraries (no business decisions), language-neutral contract/schema assets, and test-support packages. Test-support packages are test-only and cannot be production dependencies. No new Go library, contract package, or shared Python library is justified by this increment.

For a future library, `libs/<language>/<library>/` is the preferred location consistent with current [`monorepo.md`](monorepo.md) and [`libraries.md`](libraries.md): Python uses `libs/python/<distribution>/` and `src/<import_name>/`; Go gets its own `go.mod` only when independent consumption/release is real. Keep distribution, import, package and module names distinct in metadata. Use repository naming conventions and avoid standard-library collisions. Do not create an empty language workspace or migrate current packages for path uniformity.

## Cross-language contract policy

The schema/protocol under `contracts/<owner>/<version>/` is the wire authority; producing and consuming language models remain owner-local. The contract owner controls identity/version and compatibility expectations, while each consumer validates its adapter and supported schema revision. Generated bindings, if introduced, are derived artifacts with a declared generator/owner and must not become a second schema authority.

Proposed evolution gate:

- Additive/optional changes require schema validation plus producer and existing-consumer compatibility tests.
- Tightening required fields, changing meaning, removing values or changing digest/identity semantics is potentially breaking and requires a versioned migration and consumer plan.
- Fixtures are owned by the contract and exercise both accepted and rejected cases across languages that consume the contract.
- Deprecation requires an announced compatibility window and evidence all consumers migrated before removing a version.

These are governance recommendations, not a newly accepted ADR or a claim that every current schema has universal compatibility tooling.

## Alternatives, decisions and approvals

| Question | Alternatives | Current recommendation | Approval/status |
|---|---|---|---|
| Ownership and imports | Keep handwritten import allowlist only; or duplicate a central dependency graph in metadata. | Keep one Python import authority in `check_architecture.py`; add a catalog only for stable module identity/owner and manifest parity. | Safe governance implementation; changes to context ownership require component-owner review. |
| Python resolution | Current shared explicit uv workspace; or separate project/lock per application. | Keep current workspace; reassess only on incompatible constraints, release isolation, or independent-consumer requirements. | Recommendation; no manifest changes. |
| Go workspace | No tracked `go.work`; local-only experiment; tracked root workspace. | Keep independent modules without tracked workspace. | Recommendation remains Proposed; workspace adoption requires Gateway/BC06 owner approval. |
| Shared libraries | Owner-local code/third-party dependency; narrow internal library; broad shared utility package. | Extract only against the admission criteria above; reject broad buckets. | Extends existing Proposed library policy; does not accept ADR 010. |
| Contract distribution | Versioned language-neutral schema plus owner adapters; generated language bindings; shared implementation package. | Keep schemas authoritative and bindings derived; no implementation package across languages. | Requirements and consumer approval required for generated bindings or breaking evolution. |
| Import enforcement scope | Expand Python rules; add Go static analysis; keep current checks. | Keep verified Python checks and module manifest parity; defer Go architectural scanning until rules, package ownership and false-positive handling are defined. | No Go import checker added. |

Any recommendation affecting public API, bounded-context ownership, module paths, workspace resolution, contract compatibility or release independence needs its owner/architectural decision gate. Merge or green CI does not change Proposed ADR state.
