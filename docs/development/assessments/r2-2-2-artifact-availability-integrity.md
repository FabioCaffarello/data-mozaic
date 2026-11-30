# R2.2.2 — Artifact availability and integrity hardening

## Status and decision

**Implementation decision: `IMPLEMENT_NEGATIVE_TESTS_ONLY`.** This increment adds deterministic rejection tests for source identity and manifest verification. It does not retry or replace the artifact download path. The historical failure is a confirmed artifact-lookup miss after upload finalization, but current action behavior does not expose a structured distinction between transient visibility and genuine absence. The merge-commit artifact round trip passed on the current pinned actions, which is useful evidence but does not establish a provider visibility guarantee.

Branch: `fix/ci-artifact-availability-integrity`; base: merge commit `02865fb358655261491dd04e4f6c099f9c1076f4`; assessment date: 2026-11-29.

## A. Post-merge reconciliation (Phase A)

PR [#34](https://github.com/FabioCaffarello/data-mozaic/pull/34) is `MERGED`, with `mergedAt=2026-11-29T19:48:03Z`. The GitHub PR API reports merge commit `02865fb358655261491dd04e4f6c099f9c1076f4`; its push run is [46302907126](https://github.com/FabioCaffarello/data-mozaic/actions/runs/46302907126). GitHub did not report a merge-method field. The merge commit has one parent; no merge-method claim is made from that alone.

The run completed successfully. All seven jobs passed:

| Job | Conclusion |
|---|---|
| Quality Gate | success |
| Integration Security Gate | success |
| Acquisition Gateway Go Format, Static Analysis, Unit, Race, and Build Gates | success |
| Controlled Acquisition Gateway Container Network Boundary | success |
| BC05 MongoDB Integration Gate | success |
| BC06 Go Unit, Race, and Vulnerability Gates | success |
| BC06 PostgreSQL/RustFS and BC05/MongoDB Interoperability | success |

GitHub's branch ruleset `main-required-ci-and-pull-requests` is active for `main` and requires `Quality Gate` and `Integration Security Gate`. The GitHub check-runs API returned `success` for both required contexts and all workflow jobs.

Local `main`, `origin/main`, and `HEAD` were reconciled to `02865fb358655261491dd04e4f6c099f9c1076f4` by fast-forward. The merge changes `.github/workflows/ci.yml` and adds `docs/development/assessments/r2-2-1-node24-actions.md`. Immutable pins remain present: checkout v5.1.0, setup-uv v7.5.0, upload-artifact v6.0.0, and download-artifact v8.0.2. The seven existing jobs, triggers, and permissions remain in place.

Before switching branches, the checkout was on `chore/ci-node24-actions` at `a2f52f5d232be88911449a0844aa67240d65e419`; local `main` was at `7f3b8113c97212a94071fe97c825b4173be8dc84`. One registered worktree was present. The untracked historical directory `docs/architecture/assessments/rebaseline-r0/` was preserved (86 files at inspection); ignored local state was not removed. No existing feature branch was deleted or rewritten.

Local Phase A commands passed: `actionlint .github/workflows/ci.yml`, `make governance-check`, `make check`, and `git diff --check`. `make check` is the documented offline repository check target; its dry run showed no database, container, or volume operation. The successful post-merge run also completed upload, download, and independent artifact verification with the Node 24 action pins.

## B. Artifact lifecycle and ownership (Gate B)

| Stage | Owner and implementation | Inputs, output, failure conditions, invariant |
|---|---|---|
| Source selection and checkout | `.github/workflows/ci.yml`, `integration-security` job | Uses `github.event.pull_request.head.sha || github.sha` for checkout and `SCOUT_SOURCE_SHA`; a later `HEAD` equality check rejects a different checkout. On PRs this deliberately binds to the PR head rather than the synthetic merge commit. |
| Commit/tree identity | Git plus workflow shell | `git rev-parse HEAD` and `HEAD^{tree}` produce the expected commit/tree. The bundle's `manifest.json` and `worker-manifest.json` carry these identities. |
| Release evidence and manifest | `tooling/package_scout_broker.py`, `tooling/build_bc15_worker_image.py` | Bundle packaging records source identity, source digest, file hashes, worker manifest hash, archive hash, lockfile and runtime identity. Workflow creates `release-evidence.txt` with commit, tree, manifest SHA-256 and worker image ID. A packaging or verification inconsistency fails before upload. |
| Upload | GitHub-owned `actions/upload-artifact@v6.0.0`, immutable SHA `b7c566a772e6b6bfb58ed0dc250532a479d7789f` | Uploads the bundle and evidence with `if-no-files-found: error`, retention 14 days. Name includes source SHA; path includes current run ID and attempt. Action finalization reports artifact ID and ZIP SHA-256 in logs. Upload failure is terminal. The workflow does not currently consume upload outputs. |
| Artifact lookup | GitHub-owned `actions/download-artifact@v8.0.2`, immutable SHA `9000827ccba6bdab643e8b6fd33ac0654aef833` | Requests exact artifact name. No cross-run token or `run-id` is supplied, so the action defaults to current repository/run. The action's source calls `getArtifact(name)` and emits an error if no match is returned. Wrong name/run or absence fails here, before any bytes are downloaded. |
| Transport download and extraction | GitHub-owned `@actions/artifact` via download action | Once metadata resolves, the action downloads the artifact by returned artifact ID, checks its archive digest (`digest-mismatch: error`), extracts it to the configured runner-temp path, and fails on transport/extraction errors. The action logs ID, size, expected digest, and computed downloaded digest when lookup succeeds. |
| Release evidence checks | Repository workflow shell | Requires downloaded evidence and bundle; checks current source SHA equals the expected source, exact commit/tree evidence, evidence manifest digest, and downloaded manifest digest against the separately built source bundle. Any mismatch terminates the step. |
| Bundle validation | Repository-owned `tooling/verify_scout_bundle.py` | Checks manifest format, commit/tree/platform, expected manifest hash, exact file set and per-file digests, lockfile and requirements hashes, worker manifest and image/archive identity, wheelhouse, optional source-root Git identity and source digests. Failures raise specific `ValueError` messages and exit nonzero. |
| Acceptance | Workflow job result | Only success of all preceding checks accepts the distributed bundle. Download success alone is not acceptance. |

The workflow shell owns release/source binding. GitHub Actions owns artifact publication, lookup, transport digest verification, and extraction. The repository verifier owns bundle contents and source identity verification. There is no cross-job dependency or artifact sharing outside the current job in this flow.

## C. Historical failure and current run evidence

Historical run [46270937103, attempt 1](https://github.com/FabioCaffarello/data-mozaic/actions/runs/46270937103) failed at the `Download the distributed bundle for independent re-verification` step with the exact action output `Artifact not found for name: scout-broker-linux-amd64-7f3b8113c97212a94071fe97c825b4173be8dc84`. The action log showed the same workflow run ID, repository, exact expected name, and a preceding successful upload finalization with artifact ID `15314510615`. The output does not identify an HTTP status or request ID. No bytes were downloaded, so integrity verification was not reached.

The workflow rerun (attempt 2) re-executed the job and uploaded a new artifact ID `15315221654` under the same name. Download then resolved that new ID, the downloaded archive SHA-256 matched the uploaded digest, release evidence and manifest identity matched, and the independent verifier passed. The run artifacts API later listed both attempt artifacts as present and unexpired. This is evidence of an initial lookup discrepancy and later availability, not proof that the same artifact was retried successfully or proof of a consistency guarantee.

The R2.1 sample recorded the same general not-found symptom in six of 40 initial runs. The contemporaneous evidence is preserved in `docs/architecture/assessments/rebaseline-r0/r21/09-artifact-and-action-reliability.md`; it describes visibility delay as a plausible hypothesis, not confirmed root cause. Provider internals, request routing, visibility SLA/distribution, and the exact lookup response behind the internal action error remain unknown.

Post-merge run [46302907126](https://github.com/FabioCaffarello/data-mozaic/actions/runs/46302907126), on merge SHA `02865fb358655261491dd04e4f6c099f9c1076f4`, successfully uploaded artifact `15326508659`, downloaded it, matched uploaded/downloaded archive SHA-256, checked release evidence, and independently verified the manifest, commit, tree, and bundle. Upload finalization was at `19:51:56.135Z`; download started at `19:51:56.150Z` and completed at `19:52:04.564Z`. This one successful round trip does not prove that lookup availability is reliable in all cases.

## D. Error taxonomy and action semantics (Gate C)

| Class | Observable condition in this workflow | Decision |
|---|---|---|
| Availability/rate limiting | v8.0.2 release notes explicitly describe retry for HTTP 429, honoring valid `Retry-After`. This is action-owned. | Keep action behavior. No repository retry is added. The release note does not describe retry-on-not-found. |
| Candidate availability miss | `ArtifactNotFoundError` when current-run name lookup returns an empty artifact list; action wraps it as `Unable to download artifact(s): ...`. | Treat as terminal at workflow level. The action does not expose a structured retry signal; the same result can represent absent, wrong name/run, or a service visibility discrepancy. |
| Transport/archive integrity | Download transport/digest mismatch; v8 defaults to `digest-mismatch: error`, set explicitly in the run log. Extraction/transport exceptions fail the action. | Terminal. Never retry into acceptance or suppress mismatch. |
| Bundle integrity/source identity | Evidence mismatch; manifest/bundle digest mismatch; wrong commit/tree; file set/digest/image identity mismatch. | Terminal with repository-specific diagnostics. No availability retry may wrap these checks. |
| Authorization/repository/run identity | Invalid token, insufficient `actions:read`, wrong repository/run, or malformed action identity. Some public API responses can include status/request ID; internal action errors are flattened to a message. | Terminal. Do not retry or change scope automatically. The current job declares only `actions: read` and `contents: read`. |
| Lifecycle | Confirmed expired/deleted/revoked artifact; GitHub artifact API documents `410 Gone` for artifact download. Name lookup's generic not-found output does not prove this case. | Terminal when proven. Do not treat generic not-found as lifecycle evidence. |
| Unknown | Any unrecognized action/toolkit/network failure or missing diagnostic distinction. | Fail closed; no custom retry. |

At the pinned action source, download-by-name calls `getArtifact(name)` and the outer catch reports `err.message` through `core.setFailed`. The underlying artifact client distinguishes an empty result by `ArtifactNotFoundError`, while other exceptions are also flattened for workflow output. v8.0.2's documented retry change addresses HTTP 429 only. The historical internal not-found failure has no exposed status or stable machine-readable category suitable for a repository wrapper. No human-log substring parser is introduced.

Current action logs already include workflow run ID, current repository, exact artifact name, attempt-specific runner path, upload artifact ID, and transport digest when available. On lookup failure, the action's error names the requested artifact but does not expose its missing artifact ID (none was resolved) or a request ID. Additional repository logs would duplicate available context without making the error class more reliable.

## E. Remediation alternatives

| Option | Reliability and classification | Security, complexity, tests, maintenance, rollback |
|---|---|---|
| A. Preserve download behavior; add diagnostics/tests | Does not mask a transient miss; keeps action's 429 handling and existing diagnostics. Not-found remains terminal and visible. | Strong fail-closed behavior; minimal maintenance; tests cover repository verifier. Rollback is removal of tests/report only. Selected, with focused negative tests and no duplicate workflow logging. |
| B. Retry existing download action | Action does not return structured errors to a later workflow step. Retrying by parsing `Artifact not found` conflates absence/mis-scoping with visibility. The action itself documents 429 retries, not not-found retries. | Fragile log parsing; hard to test deterministically; risk of converting an identity/configuration failure into a delayed pass. Rejected. |
| C. Authenticated availability probe before download | Could log API response/metadata, but a not-found probe still has ambiguous causes; a positive metadata listing does not prove blob download readiness. No documented upload-to-visibility SLA was found. | Adds token/API behavior and another race window; could aid diagnosis but does not safely justify retry or acceptance. Future probe could be diagnostics-only with exact ID/run validation. Not selected. |
| D. Repository-owned download adapter | Can expose status codes and explicit budgets, but becomes owner of listing/download URLs, credentials, redirect handling, archive extraction, digest checks, cancellation, and API compatibility. It still cannot infer that every 404 is transient. | Highest dependency/security/testing and maintenance burden; would duplicate a maintained action and introduce a new supply-chain boundary. No demonstrated benefit warrants this. Rejected. |

No GitHub upload-finalization visibility guarantee was identified in the official action release notes or artifact API documentation reviewed. Those sources document artifact IDs, run-scoped list/download operations, read permissions, digest behavior and HTTP response shapes, but not an eventual-consistency window. The action release and source inspected are [download-artifact v8.0.2](https://github.com/actions/download-artifact/releases/tag/v8.0.2), [pinned action source](https://github.com/actions/download-artifact/blob/9000827ccba6bdab643e8b6fd33ac0654aef833/src/download-artifact.ts), [artifact API docs](https://docs.github.com/en/rest/actions/artifacts), and [upload-artifact v6 metadata](https://github.com/actions/upload-artifact/blob/b7c566a772e6b6bfb58ed0dc250532a479d7789f/action.yml).

## F. Negative tests and implementation scope (Gate D)

`tests/test_scout_release_artifact.py` already covered valid acceptance, changed bundle-file digest, missing files, lockfile divergence, worker/image identity inconsistency, and other verifier failures. It did not explicitly cover wrong expected source commit/tree, an expected manifest digest mismatch, tampered manifest bytes against an independently supplied digest, or missing source identity metadata.

Added deterministic fixture tests now assert the specific verifier reason for:

- Wrong expected source commit (`source commit mismatch`).
- Wrong expected source tree (`Git tree mismatch`).
- Missing mandatory source commit metadata (`source commit mismatch`).
- Tampered manifest against its pre-tamper expected digest.
- Incorrect expected manifest digest.

Existing valid artifact acceptance remains covered. Existing modified-file test covers incorrect bundle file digest; existing manifest worker-image inconsistency test covers internal artifact identity divergence. No real GitHub download is used in these unit tests. The verifier implementation was not changed. No workflow topology, action pin, trigger, permission, job name, application/runtime behavior, domain semantics, or infrastructure target was changed.

### Gate E — Reliability implementation

`NOT_APPLICABLE`: no bounded retry was justified because the installed action does not provide a structured and safely distinguishable not-found condition to the workflow, the historical observations do not establish a provider guarantee, and the current merge SHA round trip passed. No sleep, retry loop, API probe, adapter, upload duplication, or bypass was introduced.

## G. Validation, security, risks, and rollback

Focused deterministic test command passed:

```text
uv run --locked python -m unittest discover -s tests -p 'test_scout_release_artifact.py' -v
Ran 20 tests; OK
```

Phase B validation also passed:

- `actionlint .github/workflows/ci.yml` — passed.
- `make governance-check` — passed (candidate snapshot: 95 Markdown files; ADR, naming, and architecture checks passed).
- `uv run --locked python tooling/check_docs.py --snapshot worktree` — passed; 152 Markdown files, including the preserved historical assessment tree, local links, and code fences checked.
- `make check` — passed. It ran lock, lint, format, migration, governance, Go format/vet/unit, ten package/library test discoveries, and root test discovery. 492 Python tests were collected: 466 passed, 26 infrastructure-dependent or explicitly gated tests skipped; zero failures. Go targets passed; packages with no Go tests were reported separately.
- `git diff --check` — passed for tracked changes. The new untracked report is covered by the worktree Markdown check and will be included in a later review diff.

No local GitHub artifact download was attempted. Local validation is separate from remote validation; the PR run and its required checks must be evaluated after publication.

Security invariants remain: current workflow/run scoping, exact source commit/tree binding, transport SHA-256 enforcement, independent manifest SHA-256, per-file bundle digest checks, source-root validation, and fail-closed unknown behavior. No credentials or private artifact contents were logged. The attempt-specific GitHub action logs were inspected only for artifact metadata and verification output.

Remaining risks: provider visibility behavior and timing are unknown; a future generic not-found can still mean a genuine missing/wrong-run artifact; current tests exercise repository-owned verification rather than GitHub service behavior; and the verifier does not prove the artifact's GitHub workflow-run identity (the action's run-scoped lookup supplies that binding).

Rollback: revert only the added test methods in `tests/test_scout_release_artifact.py` and remove this assessment file. There is no workflow or production behavior change to roll back. Preserve `docs/architecture/assessments/rebaseline-r0/` and all existing branches/worktrees.

## H. Review readiness and next action

The local implementation is a small negative-test and evidence increment on `fix/ci-artifact-availability-integrity`, based on verified `main`. Review the focused two-file diff and the validation results above. Remote acceptance requires all seven existing CI jobs to complete and the required `Quality Gate` and `Integration Security Gate` to pass; the Integration Security Gate must show upload ID/name/run, transport digest success, evidence and manifest verification, and bundle commit/tree acceptance. Local results do not substitute for those PR checks.

No R2.2.3 or unrelated modernization work is included.
