# Documentation and agent governance

## Authority matrix

| Record type | Intended authority | Current state and disposition |
|---|---|---|
| Root README and root `AGENTS.md` | Product/repository introduction and durable contributor/agent policy | Root policy preserves ownership, data, trust, PR workflow and navigation. It does not replace platform permission or filesystem controls. No nested `AGENTS.md` was found in this checkout. Do not grow it with temporary branch/status claims. |
| Architecture index and domain/context docs | Current ownership and structural architecture navigation | Tracked `docs/architecture/README.md` defines the source hierarchy and links to domain, execution, security, owner docs, ADRs and assessments. Actual behavior still belongs to code/config/component docs. |
| ADR registry | Human-approved architecture decisions | Registry lists ADR 001–034; every one is `Proposed`. CI/ADR checker enforces format/identity/index but cannot accept an ADR. Do not make status changes in an assessment PR. |
| Contracts and schemas | Versioned owner-defined wire or artifact contracts | Draft/illustrative schemas remain non-public until owner lifecycle says otherwise. Schema presence is not evidence of consumer compatibility. |
| Component README and operational docs | Current component behavior, run commands, operational safety | Good owner-local evidence exists for Gateway, BC06, acquisition, Scout and libraries. Environment/config examples are not all complete; operator procedures may depend on ignored local files. |
| Engineering standards and Make help | Common developer commands, checks, policy | Standards define offline checks and candidate snapshot behavior. Operational Make target behavior remains spread across Make recipes and runbooks. |
| Historical assessments / implementation reports | Immutable evidence at a date/SHA | Tracked assessment pages are part of history and architecture navigation. Local R0–R2.2 rebaseline corpus is untracked user data and not canonical, and must remain preserved unless separately reviewed/published. G3 closure report is now published through PR #39. |
| Roadmap | Proposed ordering of work | Tracked implementation roadmap is a historical implementation chronology with non-production caveats. It is not a current R2.3 plan. New R2.3 roadmap in this assessment is proposed, not a change to implementation authority. |
| Agent skills under `.agents/skills` | Repeatable task workflows and evidence requirements | Skill directory is tracked; root policy points to it. A skill is procedure, not additional runtime authorization. Inventory is path-based and did not assess every skill instruction semantically. |
| `.codex/config.toml`, `config/scout/*`, MCP examples | Local agent tool discovery and operator setup | `.codex/config.toml` exposes the local Scout MCP endpoint and prompts for tools; token environment exclusion is marked convenience only. The example managed requirements file says it must be provisioned outside the repo. Project config cannot enforce permissions or substitute for host admin policy. |
| Generated/ignored config, local state and test artifacts | No canonical architecture authority | `.local`, ignored `.env*`, databases, volumes, generated evidence, and local runtime config remain local state. Do not infer that ignored means disposable or publish their values. |

## Contradictions and drift

- The architecture index is the best source-of-truth map and clearly distinguishes assessment history from current implementation. It contains a long chronological list; a concise current status plus links to historical records could improve navigation, but bulk archival is not justified.
- `docs/architecture/monorepo.md` explicitly describes the directory table as a target, not a component inventory. Current code now has two Go deployables and three Python libraries, so the index and package docs should be treated as more specific than early R0 inventories.
- `.codex/config.toml` has a project-level environment filter but states it is convenience-only; its existence can be mistaken for enforced token exclusion. The corresponding admin requirements example correctly requires external provisioning. Onboarding should state that local config is not a policy boundary.
- Root `AGENTS.md` says work in a branch, preserve work and use PRs; platform sandbox/authorization still wins. This is coherent but can be misunderstood as an agent skill granting permission. Keep that distinction explicit in skill headers.
- All ADRs remaining Proposed is consistent with the index. Some later ADRs contain detailed proposed operational contracts; implementation evidence exists but must not silently flip status.
- The untracked R0–R2.2 corpus includes prior inventories and some generator/cache files. They document investigation but are not canonical and should not be bulk-added with this assessment. Explicit per-file provenance/reproducibility is still needed before publication.
- Links and Markdown fences are checked by `make docs-check`; anchors, Mermaid semantics and external URL availability are not covered. The documentation candidate checker reads staged content. Tests and CI cannot prove document semantics or ADR approval.

## Target lifecycle

1. Keep root `AGENTS.md` small, durable and aligned with repository safety; component-local instructions only when a real difference warrants it.
2. Keep skills discoverable, versioned and scoped to repeated work. Every mutating procedure names owner, approval scope, side effects and rollback; a skill must not claim to override platform authority.
3. Treat MCP endpoint config as a client convenience. Server-side authentication, tool allowlist, source policy, egress boundary and externally managed permissions enforce the trust boundary.
4. Maintain one canonical architecture index with owner docs and contract sources. Use assessments for dated evidence; they may link to current code but do not rewrite snapshots.
5. Adopt an archive policy only after owners define retention, searchability, link redirects, historical provenance and what counts as superseded. Archive does not mean delete.
6. ADR lifecycle remains human-controlled: Proposed → Accepted/Rejected/Superseded with named approver/date and implementation status. Automated checks may require fields and links, never decide acceptance.
7. Generated documentation must name its generator, inputs, deterministic command, and whether output is committed. Human-authored architecture remains reviewable and owner-attributed.
8. Add a small docs fitness set only after false-positive behavior is reviewed: local links, registered ADR/document IDs, owner/status metadata, and no stale-current-status claims. Existing `make docs-check`, `make adr-check`, naming and architecture checkers remain the baseline.

### Alternatives

- **Index + owner docs + historical append-only reports (recommended):** preserves existing authority and traceability; navigation remains broad, so provide a concise status map rather than duplicating all facts.
- **Single consolidated architecture handbook:** simpler reading path, but conflates volatile implementation with historical decisions, creates a large merge/conflict hotspot and tempts deletion of evidence. Not recommended.
- **Generated documentation catalog:** machine-checkable ownership and links, but introduces schema/generator lifecycle and risks false authority. Consider after policy is agreed and the current index’s actual maintenance friction is demonstrated.
- **Automatic archive/delete of old documents:** rejected. Historical reports and local assessment corpus require provenance and owner review; no cleanup in this milestone.

## Security boundary for agents and MCP

The agent configuration may expose a bearer-token environment name and an allowlisted MCP tool set. A repo-controlled file is editable by a contributor/agent and cannot be the sole enforcement point. Secret transfer requires administrator-managed policy, protected broker identity and server-side authorization. Skills and AGENTS describe workflow; platform sandbox, network permissions, credential access and human architectural approval remain independent controls. Never copy ignored tokens, local policy files, trusted keys or generated capabilities into docs or examples.
