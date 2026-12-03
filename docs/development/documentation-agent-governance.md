# Documentation, ADR, agent, skills, and MCP governance

**Status:** Repository governance guidance. This page records verified repository behavior and recommended controls; it does not accept an ADR or establish host policy.

## Authority and conflict handling

Use the following sources for the questions they actually govern:

| Record | What it governs | Current authority and limit |
|---|---|---|
| Code and component configuration | Implemented runtime behavior | Verify the current source and the owning component's documentation. Implementation evidence is not automatic architecture approval. |
| Architecture index and owner documentation | Architecture navigation, bounded-context ownership, and current component guidance | [`docs/architecture/README.md`](../architecture/README.md) is the canonical navigation entrypoint. Domain and owner documents provide the relevant detail. |
| Engineering standards | Repository contribution and validation conventions | [`standards.md`](standards.md) is normative for repository workflows. Host permissions and GitHub rulesets remain external controls. |
| ADR registry | Explicitly recorded decision state and proposal history | [`decisions/README.md`](../architecture/decisions/README.md) is authoritative for ADR identity and recorded status. A `Proposed` ADR describes intent, not current policy. |
| Contracts and schemas | Owner-defined wire or artifact formats | The contract's own lifecycle and owner determine whether it is active. A schema file alone does not establish approval or end-to-end compatibility. |
| Operational runbooks | Procedures, prerequisites, and operational side effects | Use the runbook owned by the relevant component; verify an operation's current effects before execution. |
| Implementation reports and assessments | Dated evidence about a particular source revision and validation run | Preserve the reported snapshot. Later evidence can update present understanding without rewriting history. |
| Roadmaps and design proposals | Suggested future sequence or target | They do not change current architecture or authorize implementation. |
| Root `AGENTS.md` and repository skills | Repository-authored contributor/agent workflow guidance | They guide work but cannot grant filesystem, network, credential, or tool permissions. |
| `.codex/config.toml` | Project-level Codex client discovery and defaults | It is repository-controlled and editable. It is not the host's effective security policy. |

When claims conflict, first classify each claim as implemented behavior, approved decision, normative repository rule, proposal, or dated historical evidence. Check the current component owner documentation and source for behavior. Check ADR status for recorded decisions. If two authoritative sources still conflict or decision ownership is unclear, stop the affected change and request an owner decision; do not resolve it by assuming the newest file or the implementation is approved architecture.

The tracked R1.1 and R1.2 reports document prior authority corrections and governance checks. The R2.3.1 documentation/agent assessment is [`here`](../architecture/assessments/rebaseline-r0/r23/04-documentation-and-agent-governance.md). The larger local R0–R2.2 assessment corpus is untracked historical evidence and is not a policy input to CI.

## Documentation lifecycle and retention

The repository does not define one lifecycle vocabulary for every document type. Keep type-specific meaning:

- Architecture and developer guidance can be current, under review, or replaced by an owner-reviewed successor.
- ADRs use the four established states `Proposed`, `Accepted`, `Rejected`, and `Superseded`.
- Assessments and implementation reports are historical evidence tied to their stated dates, commits, and runs.
- Runbooks describe operational procedures and need review by their owning component when operations change.
- Generated references should identify their generator and inputs when generation is part of their current maintenance contract.

No repository-wide owner register, review-expiry policy, or archival state is established. Do not add a status to a document family as if that policy had already been approved.

| Archive approach | Benefits | Costs and risks | Assessment |
|---|---|---|---|
| Keep historical reports in place and label them as evidence | Stable links and Git history; preserves chronology | Long indexes can grow | Compatible with the current repository; continue for this increment |
| Move old reports into an archive namespace | Separates current guidance visually | Changes many links, creates migration and redirect work, and risks breaking consumers | Defer until owners define migration and redirect rules |
| Keep canonical indexes linking to historical reports without relocation | Keeps current entrypoints concise and preserves discoverability | Requires index maintenance | Recommended alongside in-place retention |

Retain historical files in place. Add an index notice or successor link only when the relationship is verified and reviewable. Do not bulk archive, relocate, or delete files under this milestone.

## ADR lifecycle and decision authority

The repository currently tracks **34 numbered ADRs**, all `Proposed`. The ADR index and template establish `Proposed`, `Accepted`, `Rejected`, and `Superseded`; no ADR was changed in this increment. Existing guidance says human approval is required, but does not name an approver role or record an approval-evidence format. That authority is **REQUIRES_OWNER_DECISION**.

Use `Proposed` for an option awaiting approval. `Accepted`, `Rejected`, and `Superseded` are decision outcomes and must be recorded by an authorized human. A merged implementation, green CI, assessment, or agent recommendation does not make that transition. The recorded state is not a substitute for verifying implementation evidence.

The ADR template now supports optional `Supersedes: ADR NNN` metadata and requires `Superseded by: ADR NNN` for a `Superseded` record. `make adr-check` validates that references point to existing, distinct ADRs and that the predecessor points back to its successor. It does not decide whether a proposed successor should be accepted or whether a supersession is justified. The successor's approval and the predecessor's status remain human decisions.

Recommended future approval record: identify the authorized approver, decision date, and review evidence in the ADR or linked review record. This format and the authorized approver role remain **RECOMMENDED_FOR_APPROVAL**, not current repository policy. Do not require retrospective edits to the 34 existing records.

## Agent instruction governance

The current tracked tree has one root `AGENTS.md` and no nested `AGENTS.md`. Root guidance links to architecture, standards, and skills. It explicitly states that instructions and skills do not replace platform identity, sandbox, network, or filesystem controls. The root file has not been rewritten in this increment.

Three repository skills are present:

| Skill | Purpose | Named owner |
|---|---|---|
| `architecture-change` | Context ownership, dependency, contract, and architecture changes | Not recorded; unresolved |
| `data-mozaic-scout` | Controlled Scout source investigation and validated CapturePlaybook drafting | Not recorded; unresolved |
| `repository-checks` | Repository validation and PR preparation | Not recorded; unresolved |

The root instruction file tells contributors to use applicable skills in `.agents/skills`. The repo does not establish that every consumer automatically discovers those files. Discovery outside that convention is tool-specific and must be verified for the consuming agent. Natural-language precedence between repository files, IDE/CLI configuration, host instructions, and platform policy is not established here; do not present a generic hierarchy as verified Codex behavior.

| AGENTS strategy | Advantages | Costs and risks | Assessment |
|---|---|---|---|
| One root file | Central and easy to find | Can grow and mix unrelated procedures | Current; preserve concise durable scope |
| Root policy plus nested context files | Local specialization | More precedence questions and duplicated rules | Use only after a real context-specific need and consumer behavior are verified |
| Root policy plus reusable skills | Keeps repeatable procedures discoverable without copying them into every context | Skills still need ownership and consumer-specific discovery | Recommended direction; no new skill or mandatory instruction was added here |

Repository-authored instructions govern repository expectations only to the extent the user's environment honors them. Host policy, sandboxing, credential access, network limits, and server authorization are separate enforcement boundaries.

## Skill admission and maintenance

The current skill format uses a `SKILL.md` with YAML front matter containing a unique `name` and non-empty `description`. The name matches its skill directory. `make skill-governance-check` validates those existing fields in tracked skills. `make docs-check` now checks local Markdown links and fences in `.agents/` alongside root and `docs/` Markdown.

The checker intentionally does not invent an owner field: all three current skill owners remain unresolved. Recommended admission criteria are a repeatable specialized workflow, an identified maintainer, explicit applicability, repository-contained references, described side effects for mutating procedures, and security review where credentials or external sources are involved. Versioning, distribution to forks, deprecation, and mandatory owner metadata remain **REQUIRES_OWNER_DECISION**. A skill cannot override architecture, user authorization, or platform controls.

The checks validate metadata and local references, not whether natural-language instructions are correct, safe in every host, or automatically loaded by a particular agent.

## MCP configuration and enforcement boundaries

| Layer | Verified repository state | What it can and cannot guarantee |
|---|---|---|
| Project Codex configuration | `.codex/config.toml` declares optional loopback HTTP Scout MCP, an environment-variable name for the bearer token, prompt approval, and a documented convenience exclusion filter. | Helps configure the client. Because it is repository-controlled, it cannot enforce host policy or server permissions. |
| Managed Codex requirements example | `config/scout/codex-requirements.example.toml` says it must be provisioned outside the repository and pins the server URL identity plus the token environment exclusion. | Example only; this checkout does not prove the file is installed or enforced by host administration. It is not a per-tool authorization policy. |
| MCP server and application | Scout documentation and server tests describe authentication, a bounded tool set, source policy, and controlled egress. | These are application/server boundaries when deployed and configured. Repository files do not prove the live host or server is running with them. |
| Host/platform controls | Outside repository ownership | Filesystem, network, secret, identity, and managed configuration enforcement must be verified in the relevant host environment. No such policy is changed here. |
| Static CI checks | `tests/test_codex_tooling.py` validates selected project/managed configuration invariants; docs checks local references. | Static tests do not run an MCP server or prove effective host policy, deployed authorization, or actual tool availability. |

Forks may not have a local Scout broker or managed Codex requirements. The project entry is optional and uses loopback; a fork must provision its own authorized service and policy before use. Do not copy credentials into repository files or enable a new server as part of a documentation change.

Server ownership, approver identity, credential provisioning, tool authorization lifecycle, audit requirements, and a portable fork setup contract remain **REQUIRES_OWNER_DECISION**. The project token filter is advisory unless independently enforced by host policy; server-side authorization remains mandatory.

## Implemented checks and decision register

| Classification | Decision or rule |
|---|---|
| `VERIFIED_CURRENT_POLICY` | Architecture index distinguishes current implementation, ADRs, contracts, operations, historical evidence, and proposals. |
| `VERIFIED_CURRENT_POLICY` | ADR status is explicit; merges, CI, or assessments do not accept an ADR. Current numbered ADRs are all Proposed. |
| `READY_FOR_SAFE_IMPLEMENTATION` | Validate optional supersession references without changing ADR states or deciding validity of the architecture choice. |
| `READY_FOR_SAFE_IMPLEMENTATION` | Validate existing skill name/description front matter and check skill-local Markdown links in the tracked candidate snapshot. |
| `RECOMMENDED_FOR_APPROVAL` | Keep historical assessments in place and use canonical indexes for discoverability. |
| `RECOMMENDED_FOR_APPROVAL` | Prefer concise root instructions plus reusable skills; create nested instructions only for a demonstrated scope-specific need. |
| `REQUIRES_OWNER_DECISION` | Name ADR decision/approval authority and the evidence needed for state transitions. |
| `REQUIRES_OWNER_DECISION` | Assign skill owners and decide versioning, distribution, deprecation, and owner metadata. |
| `REQUIRES_OWNER_DECISION` | Define MCP configuration owner, credential provisioning, tool authorization governance, audit, and fork policy. |

`check_adrs.py`, `check_docs.py`, and the skill metadata checker are read-only. They report structure and references; they do not change decisions, instructions, permissions, or files.

## Next milestone

R2.3.7-A completed the tooling assessment in [`r23.7a-tooling-architecture-assessment.md`](assessments/r23.7a-tooling-architecture-assessment.md), with the [alternatives comparison](assessments/r23.7a-tooling-alternatives.md) and [modernization roadmap](assessments/r23.7a-tooling-modernization-roadmap.md). It recommends evolving the current Make/Python/Go tooling first. The proposed B1 increment is limited to command discoverability and interpreter consistency. A CLI, Rust crate, Go workspace, or command migration remains deferred pending owner approval and measurable demand.
