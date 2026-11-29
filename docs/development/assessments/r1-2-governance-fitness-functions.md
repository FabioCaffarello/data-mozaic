# R1.2 — Governance fitness functions implementation report

## Scope and decision boundary

R1.2 makes established, mechanically checkable repository rules reproducible. It adds no application, public contract, runtime, configuration, CI workflow, ADR status, or deployment behavior changes. Proposed architecture remains advisory; human review remains necessary for architectural decisions and ADR approval.

The implementation uses existing validators and `make check`/CI wiring. No R0–R0.2 assessment file is a policy input to the validator, and the local untracked assessment tree is not required for candidate documentation validation.

## Existing governance validators reviewed

| Validator | Inputs and behavior | Existing coverage and enforcement | Limits / local state |
|---|---|---|---|
| `tooling/check_docs.py` | Root and `docs/` Markdown; checks relative local file targets and fenced-code closure. R1.2 adds explicit candidate, committed and worktree snapshots. | Existing tests in `tests/test_check_docs.py`; blocking as `docs-check`, now part of `governance-check` and `make check`/CI. | Does not validate headings/anchors, reference-style Markdown links, Mermaid, or external URL availability. Candidate mode is based on the Git index; worktree mode may see ignored and untracked files. |
| `tooling/check_architecture.py` | Configured Python source roots; AST import relationships against the existing first-party component map and domain restrictions. | `tests/test_repository_governance.py`; blocking as `architecture-check` and `make check`/CI. | Existing import graph is not exhaustive. New `ARCH-ACCEPTANCE-IMPORT-001` checks literal production imports into first-party acceptance packages. It does not resolve dynamic imports, plugins, subprocesses, configuration, runtime loading, or packages outside configured roots. |
| `tooling/check_naming.py` | Python module names under configured roots, according to `docs/development/naming-conventions.md`. | Tests in `tests/test_repository_governance.py`; blocking in `make check`/CI. | Does not rename existing modules or govern contract/schema naming beyond documented rules. |
| `tooling/check_migrations.py` | SQL migration filenames/order metadata. | Existing command is blocking in `make check`/CI. | Not a general schema compatibility check. |
| Component contract tests | Schemas and fixtures owned by relevant components (including execution coordination, output, Scout and collector engineering). | Existing component/root test suites execute under `make check`; applicable tests are blocking for their exercised cases. | There is no universal producer-consumer compatibility validator. Schema or fixture validity does not prove end-to-end compatibility. |
| Ruff and Go format/vet/test commands | Configured Python tooling/source roots and the two Go applications. | Blocking in `make check`/CI. | Language-specific build/test coverage is not a complete architecture graph. |

## Implemented rules and authority

| Rule | Authority | Enforcement | Classification |
|---|---|---|---|
| `DOC-SNAPSHOT-001` | Repository-tracked documentation links and code fences | `tooling/check_docs.py`; `make docs-check`; composed by `make governance-check`, `make check`, and existing CI `make ci` | Blocking for candidate/CI and committed snapshots; worktree is preview only |
| `ADR-IDENTITY-001..003` | Existing three-digit file identity, matching ADR heading, unique identity | `tooling/check_adrs.py`; `make adr-check` | Blocking |
| `ADR-STATUS-001..003` | Status vocabulary established in ADR template/index; supports existing `- Status:` and bold `**Status:**` styles, including explanatory text following a recognized state | `tooling/check_adrs.py`; `make adr-check` | Blocking for presence, uniqueness and supported status; does not infer acceptance |
| `ADR-INDEX-001..008` | Existing ADR index references and statuses | `tooling/check_adrs.py`; `make adr-check` | Blocking for identity, target existence, index coverage and status consistency |
| `ARCH-ACCEPTANCE-IMPORT-001` | Existing separation of production components from acceptance/test packages in architecture and contributor guidance | `tooling/check_architecture.py`; focused positive/negative tests; `make architecture-check` | Blocking within configured Python source roots and literal imports; other relation mechanisms remain advisory/manual review |
| Existing Python dependency allowlist | Existing architecture dependency map in `tooling/check_architecture.py` | `make architecture-check` | Blocking for analyzed imports; map maintenance/review remains explicit |
| Python naming | `docs/development/naming-conventions.md` | `make naming-check` | Blocking only for current configured scope |
| Contract lifecycle / cross-version support | Owner schemas, component tests and human-approved architecture/contract decisions | Existing owner test suites | Blocking only for implemented tests; cross-component matrix remains manual review |
| ADR approval, dynamic dependencies and ownership interactions | Human architecture and security review | No automated semantic checker | Manual review; no rule is inferred from a Proposed ADR or incomplete static graph |

No new registry duplicates these definitions. The checker diagnostic carries a stable rule identifier and the offending source path/import.

## Documentation snapshot semantics

- `candidate` is the default. It reads paths from `git ls-files --cached` and document bytes from the index (`git show :path`). Untracked or ignored documents cannot satisfy candidate links. A staged new document and its staged target participate. Unstaged edits to an already staged document do not replace candidate content.
- `committed` reads the Markdown path/content snapshot from `HEAD`.
- `worktree` reads root/`docs/` Markdown and resolves against the present filesystem, including local ignored or untracked files. It is a local preview, not candidate evidence.
- CI checks out the candidate commit into its index and runs `make ci` → `make check` → `make governance-check` → `make docs-check`.
- The checker validates link paths, not fragments. A link with a valid file and a heading fragment is accepted because the path resolves; existence of the heading is not asserted. External URLs are skipped and not fetched.

Focused temporary Git repositories exercise tracked links, broken links, untracked-only targets, staged new documents, staged content versus unstaged edits, staged deletions, fragments, external URLs and code fences. These fixtures do not modify or stage the repository’s historical assessments.

## ADR result and preservation

The ADR checker recognizes the repository’s existing formats rather than rewriting them. It validates file/index identity and supported status consistency. The repository ADR index contains 34 decisions; all remain `Proposed`. No ADR file or status was changed. Implementation, CI results and merge history do not promote a Proposed ADR.

## Architecture boundary result and limitations

The new blocking boundary rejects production Python source importing root `tests.*` or a first-party module whose import path contains an exact `tests` or `integration_tests` segment. The test suite demonstrates accepted same-domain and external imports, rejected root acceptance imports and rejected component integration-test imports. Existing source passes the new rule.

The rule runs only on Python source roots already registered in `tooling/check_architecture.py`. It does not claim a complete dependency graph and cannot see dynamic imports, reflection, plugin/module loading, subprocess calls, configuration-derived relations, generated-source provenance, Go build-tag-dependent imports, Rust features, or packages outside those roots. Such relationships remain advisory/manual review; where a critical dependency is uncertain, retain conservative full verification.

## Local and CI entrypoints

- `make governance-check` runs `docs-check`, `adr-check`, `naming-check`, and `architecture-check` without duplicating implementation.
- `make check` includes `governance-check` and the existing quality, language, contract, and offline test gates.
- `.github/workflows/ci.yml` already calls `make ci`; no workflow change was needed.
- No separate governance job, framework, external dependency, or policy DSL was added.

## Validation report

The following results were produced locally on the R1.2 branch:

- `make governance-check` — PASS on the staged R1.2 candidate: candidate docs, ADR index/status, naming and architecture checks.
- `python3 tooling/check_docs.py --snapshot committed` — PASS, 92 Markdown files at the base `HEAD` snapshot.
- `python3 tooling/check_docs.py --snapshot worktree` — PASS, 139 Markdown files (includes the new report and preserved local untracked assessments; preview only).
- Before assembling the candidate index, local candidate mode reported the base snapshot (92 Markdown files). After staging only the nine intended R1.2 files, `make governance-check` validated the complete candidate snapshot (93 Markdown files); no assessment files were staged. Temporary Git-repository tests also verified that candidate mode reads staged bytes, distinguishes later unstaged edits, and rejects untracked-only links. CI on the eventual PR checkout will validate its checked-out candidate snapshot.
- Focused documentation snapshot tests — PASS; 7 tests including staged deletion.
- Focused ADR validator tests — PASS; 7 tests including bold status with explanatory suffix.
- Focused repository governance tests — PASS; 4 tests.
- `make check` — PASS: 487 Python unit tests across configured suites, 26 skipped, 461 passed; no failures/errors. Go format, vet and tests also passed. Lock, Ruff, migration, documentation, ADR, naming and architecture checks passed. No live acquisition or infrastructure-dependent integration target was run.
- `git diff --check` and `git diff --cached --check` — PASS; no content is staged.
- Historical R0–R0.2 hash verification — PASS: all 72 baseline entries match.

The local quality gate does not substitute for remote CI. The unchanged required workflow must run on a reviewed PR head before integration.

## G01–G17 acceptance matrix

| Gate | Result | Evidence / limitation |
|---|---|---|
| G01 Existing governance validators inventoried | PASS | Inventory above; Makefile, workflow, scripts and tests inspected. |
| G02 Version-controlled documentation snapshot validation | PASS | `DOC-SNAPSHOT-001`; candidate/committed modes read Git snapshots. |
| G03 Untracked-file dependency regression | PASS | Focused test proves an untracked target fails candidate but resolves in worktree preview. |
| G04 Candidate/staged-content semantics | PASS | Focused tests include staged new content and staged bytes differing from later worktree edits. |
| G05 ADR identity/index consistency | PASS | Six focused validator tests and repository ADR check pass. |
| G06 Preserve all 34 ADR statuses | PASS | ADR checker passes; all indexed states are `Proposed`; no ADR changed. |
| G07 Established architecture boundary enforced | PASS | `ARCH-ACCEPTANCE-IMPORT-001` is enabled in architecture check and passes current source. |
| G08 Production-to-acceptance protection demonstrated | PASS | Positive/negative tests cover valid domain/external imports and prohibited root/component acceptance imports. Static Python scope only. |
| G09 Existing contract validation intact | PASS | Existing tests retained and passed within `make check`; contract semantics unchanged. |
| G10 Existing naming validation intact | PASS | Existing naming validator passed in governance and full check. |
| G11 Blocking/advisory/manual distinction | PASS | Rule table above; dynamic and semantic checks remain manual/advisory. |
| G12 Focused positive/negative tests | PASS | Docs (7), ADR (7), architecture-governance (4) focused tests passed. |
| G13 Discoverable local entrypoint | PASS | `make governance-check` exists and passes. |
| G14 CI mandatory coverage | PASS | Existing CI calls `make ci` → `make check`; check includes `governance-check`; no workflow edit required. Remote R1.2 CI is not available before publication. |
| G15 No unnecessary tooling framework | PASS | Existing checkers extended; one focused ADR checker added; no new runtime dependency/framework. |
| G16 Historical assessments/local artifacts preserved | PASS | All 72 captured assessment hashes match; ignored developer state retained. |
| G17 Exactly one registered worktree | PASS | Final worktree inventory: principal checkout only. |

## Changed-file scope

Expected changes are limited to `Makefile`, `docs/development/standards.md`, `tests/test_check_docs.py`, `tests/test_check_adrs.py`, `tests/test_repository_governance.py`, `tooling/check_docs.py`, `tooling/check_adrs.py`, `tooling/check_architecture.py`, and this report. The local untracked R0–R0.2 assessment tree remains preserved and is not staged. No application source, public contract, CI workflow, dependency manifest, runtime configuration, Compose file, or deployment behavior was changed.

## Deferred work

- R2 owns CI scheduling, caching, impact analysis and developer-platform redesign; this increment retains full checks.
- Rust CLI/tooling migration remains deferred.
- Dynamic, cross-language, runtime and configuration-derived dependency analysis remains incomplete and is not represented as a passing architecture property.
- Contract compatibility across producer/compiler/backend/build/release/runtime combinations remains owner-test and manual-review work.
- Broader scoped agent guidance and historical-document disposition remain separate increments.
