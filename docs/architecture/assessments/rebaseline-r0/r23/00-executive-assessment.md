# R2.3.1 — Structural Foundation Assessment

Date: 2026-12-01
Status: **Assessment complete; architectural decisions remain proposals**
Source baseline: `830a6268f3533a577b5d6a1372ac27d05281e3e7` (G3 closure documentation merge; runtime code unchanged; post-merge CI run `46575090358` passed all seven jobs)

## Executive findings

The current repository is a functioning multilingual monorepo, not an empty target layout. Python applications and libraries use an explicit `uv` workspace; two Go deployables remain independent modules; Compose files are separated by environment/use case; CI already owns controlled integration environments; and the architecture index distinguishes implemented behavior, Proposed ADRs, assessments, runbooks, and roadmap. R2.3 should clarify the boundaries that have grown through implementation rather than replace them wholesale.

Verified foundation gaps with practical consequences:

1. **Configuration provenance is distributed.** Root `.env` serves Scout/PostgreSQL, while separate local env files serve BC06, MongoDB, BC04 and BC13; several scopes lack tracked templates. Make targets source these files and pass additional overrides, Compose interpolates variables, and application components parse them independently. The current precedence is therefore consumer-specific and partly implicit. This creates setup and fork-consumer ambiguity and makes it difficult to establish whether a variable is a Compose input, container setting, operator credential, or test fixture.
2. **Compose files encode useful boundaries, but invocation and profiles are not one declared topology.** Scout/PostgreSQL, MongoDB, BC06/RustFS, acquisition live/test, Scout HTTP E2E and Scout egress sandbox are separate compositions. External network names, host ports, local secret files and persistent volumes are spread across files and Make wrappers. A blanket Compose consolidation could weaken isolation or accidentally couple local data lifecycles.
3. **The Python/Go separation is coherent and independently verifiable.** There are 11 Python workspace projects (root tools plus applications/libraries) sharing `uv.lock`; Go Gateway and Artifact Custody own separate `go.mod`/`go.sum` pairs. No `go.work`, Rust package or TypeScript workspace exists. No current cross-Go-module import requires a workspace.
4. **The Makefile is a facade over distinct authorities.** It includes offline governance and tests, opt-in integration suites, DB migrations, Compose lifecycle, controlled acquisition and operator actions. Names are discoverable but do not uniformly expose side effects, prerequisites, environment files and “safe offline” status. This is a documentation and ownership problem with a low-risk first remedy, not evidence that the commands need a new language.
5. **Documentation authority is stronger than R0’s snapshot, but still needs lifecycle policy.** The tracked architecture index describes authority well; all 34 ADRs remain Proposed. The local R0–R2.2 rebaseline corpus is untracked and preserved, not canonical or publishable by implication. Root `AGENTS.md` defines durable repo rules. `.codex/config.toml` explicitly says its token filter is convenience only; managed requirements must enforce it outside the repository. A project-writable instruction/config file cannot itself enforce platform permissions.

## First safe implementation increment

Recommend **R2.3.2 — Configuration inventory, ownership and precedence contract**, limited to a read-only, code-backed inventory and a human-reviewed compatibility table. Do not rename keys or change defaults in that increment. The evidence establishes multiple scopes and missing examples, but does not yet establish that any individual key can be renamed compatibly. First publish the owner, type, default/requiredness, source order, trust boundary, and consumer for every active setting; then select one component-owned inconsistency only if a migration and rollback can be tested.

If owners cannot agree on a configuration contract without changing application behavior, split requirements clarification from implementation. No central configuration service or common library is justified.

## Decision register summary

| Candidate | Classification | Decision owner / approval |
|---|---|---|
| Component-owned configuration, with a shared naming/precedence contract and explicit per-consumer loading | RECOMMENDED_FOR_APPROVAL | Platform plus each component owner; ADR if public names/ownership change |
| Separate dev, test, CI, and runtime config scopes; no environment-specific secret values in tracked examples | READY_FOR_SAFE_IMPLEMENTATION | Component owners; current template gaps first |
| Keep Compose files owner/use-case scoped; make profiles and networks explicit in a topology index before restructuring | READY_FOR_SAFE_IMPLEMENTATION | Platform/runtime owners; security review for network edits |
| Keep independent Go modules; leave `go.work` absent unless co-edit friction has evidence | RECOMMENDED_FOR_APPROVAL | Gateway and BC06 owners; any experiment must keep CI `GOWORK=off` |
| Keep uv workspace and current package boundaries; promote packages only with named consumers and owner | READY_FOR_SAFE_IMPLEMENTATION | Python package owners |
| Improve Make help and side-effect classification before considering a CLI | READY_FOR_SAFE_IMPLEMENTATION | Developer platform owner |
| Establish canonical-doc and local-assessment disposition without automatic archive/delete | RECOMMENDED_FOR_APPROVAL | Architecture/documentation owner; human approval required |
| Rust CLI | REQUIRES_REQUIREMENTS | Developer platform owner; not a present implementation candidate |

None of these classifications changes the state of the existing ADRs. All ADRs remain Proposed in the tracked registry.

## Scope and confidence

The assessment follows the root README/AGENTS, architecture index and domain model, component manifests/docs, Makefile, Compose files, CI workflow, Python/Go package metadata, skills/MCP config, and tracked R0/R0.1/R0.1b/R0.2/R2.1/R2.2/G3 evidence. The local R0 corpus was inspected read-only as evidence and remains untracked. Focus is the structural surface that materially changed through G3, not a new full source/dependency crawl.

Static setting discovery is incomplete for dynamic names, libraries, shell indirection, process environment inheritance, third-party parsers, values injected by the host, and generated commands. Inventories distinguish verified direct declarations from inferred ownership. Secret values were not included. Remote post-merge CI run `46575090358` completed successfully with all seven jobs on baseline `830a6268` before assessment publication.

## Deliverables

- [Configuration and environments](01-configuration-and-environments.md)
- [Runtime and Compose topology](02-runtime-and-compose-topology.md)
- [Monorepo and tooling](03-monorepo-and-tooling.md)
- [Documentation and agent governance](04-documentation-and-agent-governance.md)
- [Decision alternatives](05-decisions-and-alternatives.md)
- [Modernization roadmap](06-modernization-roadmap.md)
- [Evidence and validation](07-evidence-and-validation.md)
