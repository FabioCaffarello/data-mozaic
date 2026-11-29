# R2.2.1 — GitHub Actions Node 24 compatibility

## Status and scope

**Local status: LOCAL_READY, pending remote verification.** This increment changes only immutable action pins in `.github/workflows/ci.yml` and records the implementation evidence here. It does not change application code, contracts, runtime configuration, job names, triggers, permissions, or job dependencies. R2.2.2 (artifact availability investigation) has not started.

Base snapshot: `7f3b8113c97212a94071fe97c825b4173be8dc84`. Work branch: `chore/ci-node24-actions`.

## Action compatibility inventory and pin changes

| Action | Previous immutable pin | Selected release and immutable pin | Runtime | Usage and compatibility notes |
|---|---|---|---|---|
| `actions/checkout` | v4.4.0 — `11d5960a326750d5838078e36cf38b85af677262` | v5.1.0 — `fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09` | Node 24 | Seven workflow uses. Existing `ref`, fetch-depth default, credential persistence default, and `commit` output semantics remain applicable. The release requires runner v2.327.1 or later. Workflow uses GitHub-hosted `ubuntu-24.04`. The security-oriented `pull_request_target` change in v5.1 is not exercised: this workflow uses `pull_request` and `push`. |
| `astral-sh/setup-uv` | v6 — `d0cc045d04ccac9d8b7881df0226f9e82c39688e` | v7.5.0 — `e06108dd0aef18192324c70427afc47652e63a82` | Node 24 | Five workflow uses. The workflow continues to request uv `0.9.8`. It relies on action defaults: `enable-cache: auto`, the default lock/config dependency glob (including `uv.lock`), cache restore/save enabled, and prune enabled. These cache defaults are present in both v6 and v7.5.0. `server-url` was removed in v7 but is not used here. v7.5.0 was chosen instead of v7.6 to avoid the latter's default binary download-host change; the pinned uv version means the action's version resolution path is not needed. |
| `actions/download-artifact` | v6.0.0 — `018cc2cf5baa6db3ef3c5f8a56943fffe632ef53` | v8.0.2 — `9000827ccba6bdab643e8b6fd33ac0654aef833` | Node 24 | One use in the integration-security job, downloading by the existing exact run/source-SHA artifact name into the existing path. The workflow does not consume action outputs. v8 fails on archive digest mismatch by default. v8.0.2 retries HTTP 429 only; it does not retry a missing artifact. |
| `actions/upload-artifact` | v6.0.0 — `b7c566a772e6b6bfb58ed0dc250532a479d7789f` | Unchanged | Node 24 | One use. It is part of the release-evidence path and is already on a Node 24 release. |

The selected release tags were checked against their upstream tag refs and corresponding commit metadata. The selected commit metadata reports verified signatures; each target `action.yml` declares `runs.using: node24`. No mutable major-version references were introduced.

Upstream references:

- [checkout v5.1.0 release](https://github.com/actions/checkout/releases/tag/v5.1.0), [checkout action metadata](https://github.com/actions/checkout/blob/fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09/action.yml)
- [setup-uv v7.5.0 release](https://github.com/astral-sh/setup-uv/releases/tag/v7.5.0), [setup-uv action metadata](https://github.com/astral-sh/setup-uv/blob/e06108dd0aef18192324c70427afc47652e63a82/action.yml)
- [download-artifact v8.0.0 release notes](https://github.com/actions/download-artifact/releases/tag/v8.0.0), [v8.0.2 release notes](https://github.com/actions/download-artifact/releases/tag/v8.0.2), [download action metadata](https://github.com/actions/download-artifact/blob/9000827ccba6bdab643e8b6fd33ac0654aef833/action.yml)
- [upload-artifact v6.0.0 release](https://github.com/actions/upload-artifact/releases/tag/v6.0.0)
- [GitHub runner v2.327.1 release](https://github.com/actions/runner/releases/tag/v2.327.1)
- [GitHub Actions Node 20 retirement notice](https://github.blog/changelog/2026-09-23-node-20-is-no-longer-available-in-github-actions/)

The runner compatibility floor is v2.327.1 for Node 24 actions. The workflow uses GitHub-hosted `ubuntu-24.04`; hosted runner selection and current image version must still be confirmed by remote CI. Node 20 has passed GitHub's announced removal date, so retaining Node 20 pins risks action execution failure as GitHub rolls out runtime retirement.

## Workflow behavior and integrity review

The workflow's seven jobs remain `quality-gate`, `mongodb-integration`, `artifact-custody-go`, `acquisition-gateway-go`, `acquisition-gateway-container-network`, `artifact-custody-integration`, and `integration-security`. A BaseLoader comparison against the base workflow confirmed the job map, triggers, top-level permissions, job dependencies, per-job permissions, steps, and all non-`uses` step properties are unchanged. Only 13 action references changed: seven checkout, five setup-uv, and one download-artifact pin.

The integration-security job still checks out the PR head SHA when present (otherwise `github.sha`), builds the bundle, creates the release evidence with source commit/tree and manifest digest, uploads `bundle/` and `release-evidence.txt` using the existing run/source-SHA artifact name, downloads that same artifact by exact name, then checks the source commit and tree, evidence file values, manifest digest, and independently verifies the downloaded bundle. A failure in those checks remains terminal. The existing upload action, artifact name, retention, paths, and upload/download ordering are unchanged.

The download action's archive digest mismatch handling remains fail-closed and explicit verification in the workflow remains in place. The new v8.0.2 release notes describe a retry for HTTP 429 responses, not retry-on-not-found. This change does not establish that the transient artifact lookup failure in R2.1 is fixed, and adds no delay or workflow retry. That availability question remains for the separate R2.2.2 investigation.

Existing bundle verifier tests reject a changed bundle file digest and other manifest/image inconsistencies. Static inspection found no explicit negative test for an incorrect expected source commit or Git tree; those are checked by `tooling/verify_scout_bundle.py`, and the workflow supplies and asserts the expected source identity, but the negative test gap remains. Remote PR CI is needed to demonstrate the actual GitHub artifact round trip with this action version. No integrity guarantee is inferred from local tests alone.

## Local validation

Executed on the feature branch:

- `actionlint` (v1.7.12): passed.
- `make governance-check`: passed; documentation, ADR, naming, and architecture validators passed. The candidate snapshot checked 93 Markdown files and does not include untracked files by design.
- `uv run --locked python tooling/check_docs.py --snapshot worktree`: passed; checked 151 Markdown files, including this new report and preserved local assessment documentation.
- `make check`: passed. It included lock, lint, format, migration, governance, Go format/vet/unit, and 11 Python unittest discovery invocations. Counts from this run:

  | Make target / test command | Tests | Skipped | Result |
  |---|---:|---:|---|
  | `test-libraries`: `libs/python/observability/tests` | 4 | 0 | Passed |
  | `test-libraries`: `libs/python/bot-build/tests` | 11 | 0 | Passed |
  | `test-libraries`: `libs/python/contract-resolution/tests` | 8 | 0 | Passed |
  | `test-scrapy-collector` | 5 | 0 | Passed |
  | `collector-live-admission-tests` | 28 | 0 | Passed |
  | `execution-coordination-tests` | 52 | 0 | Passed |
  | `acquisition-output-tests` | 49 | 0 | Passed |
  | `acquisition-application-tests` | 25 | 0 | Passed |
  | `acquisition-lifecycle-tests` | 13 | 0 | Passed |
  | `work-intake-tests` | 18 | 0 | Passed |
  | `test` (root `tests/`) | 274 | 26 | Passed |
  | **Total** | **487** | **26** | **461 non-skipped tests passed; zero failures/errors** |

  This resolves the apparent count discrepancy: the earlier 274 figure was the final root `tests/` discovery summary, while the 487 figure sums that suite and the ten component/library suites invoked earlier by `make check`. No test command was missing and no regression was indicated. Go format, vet and test targets also passed; `go test` reported packages without tests separately. The measured `make check` wall time was 24.39 seconds in this single local run and is not a performance baseline.
- `git diff --check`: passed.
- Workflow topology comparison against base: passed; seven jobs and non-action workflow properties unchanged.
- Historical assessment preservation: all 72 files in the supplied SHA-256 manifest matched.

These checks are local only. They do not validate GitHub-hosted runner runtime behavior, action downloads, remote artifact availability, or required branch-protection status checks. No live acquisition, container operation, or persistent-store mutation was performed.

## Remote acceptance matrix

The following seven existing jobs must remain present and pass on the PR head: Quality Gate, Integration Security Gate, Gateway Go gates, Gateway container network boundary, BC05 MongoDB integration, BC06 Go gates, and BC05/BC06 interoperability. CI must also show successful checkout of the intended source commit, setup-uv at pinned `0.9.8`, upload and exact-name download, archive digest enforcement, independent manifest/bundle verification, and no permission or required-check changes. setup-uv uses its `auto` cache default with cache restoration/saving and pruning enabled; remote runs should confirm the action succeeds and report observed cache hit/miss behavior without treating a miss as migration failure.

**Remote status: NOT RUN / unpublished changes.** No GitHub run or remote check result is claimed. The local workflow inspection preserves the job graph but cannot satisfy remote acceptance. A separate negative-path test gap for wrong commit/tree identity should be reviewed as a follow-up test enhancement; it is not addressed by this action-only increment.

## Rollback

If remote validation identifies a compatibility regression, revert only the affected immutable action-pin replacements in `.github/workflows/ci.yml` to their recorded prior immutable SHAs, after confirming those old runtimes remain executable on GitHub runners. Any strictly required action-integration adjustment must be separately reviewed and kept minimal. Do not weaken digest, manifest, commit, or tree checks; do not change application code to accommodate a CI regression. This report remains evidence and should be updated only to record the eventual review outcome.

## Delivery state

**At report preparation: LOCAL_READY, not REMOTE_VERIFIED.** Merge readiness requires the PR's required remote checks, artifact verification evidence, review of upstream major-version changes, and project-owner approval. No decision or delivery action is implied by this assessment.
