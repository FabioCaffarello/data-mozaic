# G2.2.2-F.4 — Artifact Attempt Identity Hardening

## Decision

Use the exact `artifact-id` emitted by the upload step as the only download selector. Keep the existing artifact name for operator recognition, but never use it to select the artifact. Validate the upload ID and archive digest before invoking the download action. Keep the download action's digest mismatch behavior explicitly set to `error`.

This is the smallest change that binds the consumer to the exact producer operation. Attempt-specific naming alone does not establish producer identity, and it does not address availability. No retry, fallback, action upgrade, permission expansion, or artifact verifier change is included.

## Evidence and timeline

PR #37 head was `afe299cd40b71924353b250819bcbae046f3dd3f`; the tested workflow tree had commit `afe299cd40b71924353b250819bcbae046f3dd3f` and tree `0a1f3cd25622e777fe32792c16b5bdcd38b2eca9`.

| Workflow attempt | Upload | Download and verification |
|---|---|---|
| 1 | Artifact ID `15397320225`; SHA-256 `3048d2ba36235e9194cc38f5994d7db14713da7cf8439187c67005ec49dfb233`; finalized at `15:55:47.085Z`. | Name lookup failed at `15:55:47.456Z` with `Artifact not found`. The artifact later appeared in the run listing. |
| 2 | Artifact ID `15420702832`; SHA-256 `1627312176030c1a1b1fbca2f065d35d55c5a3408508619a1159e867d12f4def`; finalized at `20:31:05.326Z`. | Name lookup selected attempt 1 artifact `15397320225`, whose digest was `3048d2ba…`. The downloaded archive digest matched that older artifact. Commit/tree evidence matched; the manifest binding check failed. The independent bundle verifier was not reached. |

Attempt 1 establishes an upload/name-lookup availability discrepancy. Attempt 2 establishes that a successful name lookup can select an artifact from an earlier attempt. These are distinct observations. Neither establishes a provider-side root cause or an artifact-visibility service guarantee.

The original and rerun attempt logs are available at [run 46455095909](https://github.com/FabioCaffarello/data-mozaic/actions/runs/46455095909), job IDs `141975789351` and `142157202613` respectively. PR #37's BC13 interoperability job passed on attempt 1; it was not part of the authorized rerun.

## Current dataflow and trust boundaries

1. The Integration Security Gate checks out the PR head. The job's expected source SHA is the PR head SHA; the source tree is obtained from `HEAD^{tree}`.
2. The repository builds a worker image, packages the Linux bundle, computes the manifest digest, independently verifies the local bundle against commit/tree/platform/digest/source-root, and stages it.
3. `release-evidence.txt` records commit, tree, manifest SHA-256, and worker image ID.
4. `actions/upload-artifact` receives the bundle and release evidence. Its pinned v6 implementation returns `artifact-id` and `artifact-digest` outputs.
5. Before this change, the consumer discarded those outputs and `actions/download-artifact` selected by artifact name. The rerun evidence shows that name selection resolved an earlier attempt's ID.
6. The consumer checks the downloaded release evidence and manifest against the current attempt's locally built source bundle, then calls `tooling/verify_scout_bundle.py` against expected source commit/tree/manifest and source root.

Trust boundaries are unchanged: the GitHub artifact service transports an immutable artifact; the repository-owned release verifier makes acceptance decisions. Transport digest verification does not replace manifest, source identity, worker image, or bundle checks.

## Pinned action semantics reviewed

- [upload-artifact v6.0.0 action definition](https://github.com/actions/upload-artifact/blob/b7c566a772e6b6bfb58ed0dc250532a479d7789f/action.yml) declares `artifact-id`, `artifact-url`, and `artifact-digest` outputs. Its [pinned upload implementation](https://github.com/actions/upload-artifact/blob/b7c566a772e6b6bfb58ed0dc250532a479d7789f/src/shared/upload-artifact.ts) sets the ID and digest from the upload response.
- [download-artifact v8.0.2 action definition](https://github.com/actions/download-artifact/blob/9000827ccba6bdab643e8b6fd33ac0654aef8333/action.yml) accepts mutually exclusive `name` and comma-separated `artifact-ids`, defaults the run ID to the current run, and defaults digest mismatch behavior to `error`.
- Its [pinned download implementation](https://github.com/actions/download-artifact/blob/9000827ccba6bdab643e8b6fd33ac0654aef8333/src/download-artifact.ts) handles ID selection by listing artifacts for the current run, filtering by the supplied IDs, and failing if none match. It passes the selected artifact's recorded digest to `downloadArtifact` as the expected hash. With one selected artifact, extraction is directly into the configured path, so the existing `downloaded/release-evidence.txt` and `downloaded/bundle/` layout remains valid.
- The download action uses its current-run artifact runtime by default. This workflow does not add a token, cross-run lookup, repository override, or broader permission. Existing job permissions remain `actions: read` and `contents: read`.
- The official [download-artifact v8 documentation](https://github.com/actions/download-artifact/tree/9000827ccba6bdab643e8b6fd33ac0654aef8333) documents download by artifact ID and single-artifact extraction behavior. The installed package lock at that immutable action revision resolves `@actions/artifact` 6.3.1.
- Both pinned actions declare the Node 24 runtime. The upload-artifact v6 release requires self-hosted runners at version 2.327.1 or later; this job uses GitHub-hosted `ubuntu-24.04`, so this increment makes no runner change. See the [v6 release requirements](https://github.com/actions/upload-artifact/releases/tag/v6.0.0).

An absent ID must be rejected before the download action: with neither `name` nor `artifact-ids`, the action's documented behavior is to download all artifacts. The new validation step prevents that ambiguous mode. An unavailable or unlisted ID remains terminal; no name fallback or retry is used.

## Invariants

| Invariant | Enforcement |
|---|---|
| INV-ART-001 exact producer artifact | Download ID comes directly from this upload step's output. |
| INV-ART-002 attempt isolation | Each upload returns a unique ID; the consumer does not resolve an earlier attempt by shared name. Attempt remains in temp paths and diagnostics. |
| INV-ART-003 source identity | Existing commit and tree checks and independent source-root verification remain mandatory. |
| INV-ART-004 manifest identity | Existing release-evidence and expected manifest checks remain mandatory. |
| INV-ART-005 content integrity | Download action digest validation is explicitly `error`; bundle verification remains mandatory. |
| INV-ART-006 authorization | Same repository/run context and existing read-only permissions are retained. |
| INV-ART-007 fail closed | Missing/malformed upload ID or digest fails before download; missing ID lookup and digest mismatch fail. |
| INV-ART-008 no fallback ambiguity | Download configuration has `artifact-ids` only; no name or pattern fallback. |
| INV-ART-009 bounded execution | No polling, retry, sleep, or rerun behavior added. |
| INV-ART-010 reproducibility | Unit tests parse the actual workflow and execute the exact identity-validation shell block with deterministic values. |

## Alternatives

| Option | Assessment |
|---|---|
| A — Pass upload artifact ID to download | **Selected.** Direct producer-consumer identity, no ambiguity across attempts, digest validation and existing path behavior are retained. Smallest diff; local wiring is deterministic to test. If the exact ID is not yet visible, the action fails closed. |
| B — Include run ID and attempt in artifact name | Improves human provenance and reduces name collisions but still relies on name lookup and does not resolve availability. Name is not a cryptographic or producer-output identity. Not sufficient alone. |
| C — ID plus attempt-scoped name | Strong identity with extra naming context, but the ID already supplies exact selection and attempt is logged/path-scoped. Renaming artifacts adds churn without changing selection correctness. Deferred as unnecessary. |
| D — Keep name lookup and pre-check identity | A separate API probe cannot make a subsequent name lookup atomic; it adds token/API handling and a race while leaving selection ambiguous. Rejected. |

## Implementation and validation

Changed files:

- `.github/workflows/ci.yml`: expose upload outputs, validate ID/digest and log artifact/run/attempt identity, download by exact ID, and explicitly retain digest-mismatch failure.
- `tests/test_ci_artifact_identity.py`: verify pinned action wiring, no name fallback, missing/malformed upload output failure, unchanged read-only permissions and temp path isolation, and preservation of source/manifest/bundle verifier calls.

The workflow keeps all seven job names, triggers, action SHA pins, and required-check identities. The new unit tests validate repository wiring; they do not simulate GitHub's artifact service. Remote validation remains required to prove that the uploaded ID is selected and the action's transport digest matches that exact artifact.

Local checks completed:

- `uv run --locked python -m unittest discover -s tests -p 'test_ci_artifact_identity.py' -v` — 4 tests passed.
- `actionlint .github/workflows/ci.yml` — passed.
- `make governance-check` — passed; 96 Markdown files, ADR, naming, and architecture checks passed.
- `make check` — passed; root suite ran 283 tests (26 skipped), and all invoked Python and Go suites passed. Ruff lint/format, migration, governance, and Go checks passed.
- `git diff --cached --check` — passed.

No live acquisition or Docker-backed acceptance was run locally.

## Remote acceptance evidence required

On the exact PR head, all seven jobs and both required checks must pass. The Integration Security Gate must log:

1. Current upload artifact ID, artifact digest, run ID, and attempt.
2. Download action selection of that same artifact ID.
3. Downloaded archive SHA-256 equal to the digest recorded for that artifact.
4. Matching release-evidence commit/tree/manifest and downloaded manifest.
5. Successful independent `verify_scout_bundle.py` output for the expected commit, tree, target platform, manifest, files, and worker image.

Do not repeat a failed job automatically. A missing or mismatched ID remains a failure. No actual rerun experiment is authorized in this increment.

## Availability, rollback, and integration order

Exact-ID selection fixes cross-attempt ambiguity but does not resolve the earlier artifact-not-found availability discrepancy. There is no retry or visibility assumption. If the upload ID is not listable immediately, the gate fails closed; further availability work requires separate evidence and authorization.

Rollback is a focused revert of the workflow identity handoff and its test/report additions. There are no data migrations, runtime changes, or external side effects.

Recommended integration sequence: publish and approve this dedicated artifact-identity PR; verify its main-push CI; re-evaluate PR #37 against that main and obtain fresh seven-job evidence; integrate PR #37 only after approval; then re-evaluate and validate PR #36 against the combined main. Neither existing PR branch should be rebased or force-pushed as part of this increment.
