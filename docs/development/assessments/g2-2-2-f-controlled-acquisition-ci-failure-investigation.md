# G2.2.2-F — Controlled acquisition CI failure investigation

**Status:** investigation complete; focused diagnostic patch prepared for PR review.

**Decision:** `DIAGNOSTICS_ONLY`.

**Scope:** controlled Scrapy acceptance harness diagnostics only. No workflow, acquisition semantics, authorization, network policy, release identity, or custody changes.

## 1. Git and remote baseline

- PR #35 is merged: <https://github.com/FabioCaffarello/data-mozaic/pull/35>.
- Merge commit: `a1bf56756b53b1d494a5a3dc45305eb786157c0c`.
- Failed main run: <https://github.com/FabioCaffarello/data-mozaic/actions/runs/46329161904>, attempt 1.
- Successful PR-head run: <https://github.com/FabioCaffarello/data-mozaic/actions/runs/46325429366>.
- The PR head and merge commit have identical tree SHA `c84f9825eb1e7563ec5ebb89c2d671e24275e377`; the PR changed only release artifact verification tests and its development assessment.
- Local `main` and `origin/main` were equal at the merge SHA before this diagnostic branch was created.
- One registered worktree exists. The historical R0–R2.1 assessment directory remains untracked and untouched (86 files at inspection); ignored local entries remain ignored. No local credentials or secret values were read or recorded.

## 2. Failed run and step

Run `46329161904`, attempt 1, job ID `141554752451`:

| Step | UTC interval | Result |
|---|---|---|
| Execute authorized controlled live Scrapy JSON through BC04/BC05/BC06 | 00:31:34–00:32:08 | failed; workflow step exit 2 |
| Stop local services while preserving volumes | 00:32:08–00:32:09 | success |

The workflow command was `make authorized-live-json-acquisition`. Its Make recipe returned nonzero after `docker compose ... run --rm worker-scrapy-live` returned 1. The other six CI jobs passed; both ruleset-required checks (`Quality Gate`, `Integration Security Gate`) passed. The interoperability job did not complete later scenarios because Actions skipped subsequent steps after the failure.

Run 46329161904 has one uploaded artifact, the Scout broker release bundle. It contains no worker diagnostic bundle and is not evidence about this failure. The worker container uses `--rm`; its result and container are removed during the acceptance harness and Compose cleanup. The workflow does not upload worker stdout/stderr or the temporary result directory.

## 3. Invocation and ownership trace

1. **GitHub Actions:** the `artifact-custody-integration` job on `ubuntu-24.04` invokes the Make target. Its PostgreSQL setup, MongoDB integration, BC05-to-BC06 flow, recovery, durable finalization, BC13 intake, and preceding fixture acquisition steps passed in attempt 1.
2. **Make:** `Makefile` target `authorized-live-json-acquisition` depends on `execution-coordination-durable-migrate`, checks for preserved MongoDB/BC06 env files, pings and provisions MongoDB, then invokes `tooling/run_authorized_live_json.py` with the BC06 custody endpoint. Values are deliberately not included here.
3. **Acceptance harness:** `run_authorized_live_json.py` constructs the controlled source, test policy/authority and release state, starts the local Acquisition Gateway and controlled-source containers, issues a bounded execution capability through the coordinator, and prepares a result directory. It builds the live Scrapy image, extracts `/opt/live-bot`, verifies the BotBuild manifest/content, and checks the live backend/build identity before execution.
4. **Image build:** `apps/collector-engineering/Dockerfile.scrapy-live` compiles the controlled Playbook with the pinned collector-engineering package. The image is based on Python 3.12 slim Bookworm by digest and uses the uv 0.9.8 image by digest. Build and BotBuild verification completed before the failing worker invocation.
5. **Protected test worker:** Compose service `worker-scrapy-live` is non-root UID 65532, read-only, capability-dropped, has no-new-privileges, a 64 MiB memory limit, 0.25 CPU, 32 PID limit, and only the `worker-gateway` internal network. The composed entrypoint for this test service is `tooling/scrapy_live_gateway_smoke.py` (it overrides the image's `live_worker.py` entrypoint for this smoke acceptance). The harness checks direct-route and persistence-service denial before invoking the already-compiled `bot.py`.
6. **Bot execution:** `scrapy_live_gateway_smoke._execute_build` calls `python -B /opt/live-bot/bot.py --output ...`, captures stdout/stderr, and applies a 45-second timeout. The compiled Scrapy runtime delegates HTTP through the Go Acquisition Gateway; gateway request admission is configured to use BC04 authorization. The controlled source and gateway both reached healthy status before execution.
7. **Failure boundary:** the smoke process observed a nonzero `bot.py` return code and raised `SystemExit`. Because the streams were empty, it printed only `compiled Scrapy live BotBuild failed:` followed by blank stream tails. Compose returned 1; the outer acceptance harness `_run` used uncaptured mode for this expected-success case and raised `RuntimeError` with the Compose command, then Make exited 2.
8. **Successful continuation (not reached in attempt 1):** the smoke validates the result report, records and Gateway evidence, then proves an unauthorized origin is denied. The outer harness subsequently validates the coordinator attempt and imports/finalizes results through the BC04/BC05/BC06 acceptance flow. Those post-worker checks were not reached in this attempt.

The failure is **after compilation and BotBuild verification, during BotBuild execution**, not a compiler or artifact-identity verification failure.

## 4. Deepest available failure evidence

The Actions log immediately before failure shows:

- the worker image built;
- controlled-source and Acquisition Gateway containers started and became healthy;
- `compiled Scrapy live BotBuild failed:` with empty text after the colon;
- Compose then stopped the services and removed the test networks;
- the outer harness traceback reports `command failed (1): docker compose ... run --rm worker-scrapy-live`;
- the unconditional service shutdown step succeeded and preserves configured volumes.

The pre-change smoke harness captured the inner `bot.py` process with `capture_output=True`, `text=True`, `timeout=45`. On nonzero exit it appended only `result.stdout[-1000:]` and `result.stderr[-1000:]`; the log proves those captured strings were empty for this invocation. It did not print `result.returncode`, the stage as a structured field, or stream lengths. There is no JSON failure receipt from this smoke entrypoint. The normal protected `live_worker.py` has a different entrypoint and intentionally suppresses child output; it is not the entrypoint used by this Compose test service.

Available logs do not establish whether the inner process exited explicitly with status 1, raised and suppressed an exception, was affected by a resource limit, or failed in Scrapy/Gateway code. No OOM counters, container inspection, worker process logs, stderr file, temporary results, or relevant uploaded artifacts are available after the ephemeral runner cleanup. The workflow log's Compose exit 1 is the outer container status, not the missing inner process return code.

## 5. Comparison with the successful PR-head execution

| Evidence | Failed main attempt 1 | Successful PR-head run | Assessment |
|---|---|---|---|
| Git tree | `c84f982…` | `c84f982…` | Confirmed identical repository tree |
| Workflow and harness source | Same tree | Same tree | Confirmed identical |
| Runner image | Ubuntu 24.04 | Ubuntu 24.04 | Confirmed |
| Runner version | 2.338.2 | 2.338.2 | Confirmed |
| uv | 0.9.8 | 0.9.8 | Confirmed |
| Python/uv base image references | Immutable digests in same Dockerfile | Same immutable digests | Confirmed configuration; actual pulled layer state not retained |
| Database/integration readiness | Prior BC05/BC06 integration steps passed | Job passed | Confirmed high-level outcome; detailed service metrics unavailable |
| Controlled source/Gateway | Started and healthy before failure | Successful BotBuild output logged | Confirmed |
| Worker result | Inner command nonzero; empty captured streams | Smoke success messages logged | Confirmed differing outcomes on same source tree; does not identify cause |
| Resource telemetry | None in Actions logs/artifacts | No comparable telemetry retained | Unknown |
| Per-run values | Generated capability, tokens, local ports/paths, run IDs and subnet may vary | Also run-specific | Values intentionally not compared or exposed; names come from identical harness source |

The PR-head run proves the scenario has succeeded on the same source tree. This one success plus one failure does not establish a mechanism, frequency, or that this failure is transient. No dependency, workflow, runner-image, or configuration change between the two source trees explains the outcome.

## 6. Classification

| Category | Finding | Confidence | Action |
|---|---|---:|---|
| `DIAGNOSTIC_OBSERVABILITY_DEFECT` | The pre-change acceptance smoke omitted the inner process exit code and rendered empty streams as blank text. | High | Add bounded stage/exit/stream-state diagnostics and deterministic tests; implemented locally. |
| `UNDETERMINED` | The inner BotBuild returned nonzero; the cause is not present in retained logs. | High that cause is unknown; low on any particular root cause | Inspect one same-run rerun and retain its original attempt; do not infer root cause from pass/fail alone. |
| `PRODUCT_DEFECT` | No source-level behavior defect established. | Not established | Do not change runtime/acquisition behavior without evidence. |
| `ACCEPTANCE_HARNESS_DEFECT` | No success/failure decision or isolation defect established; only its failure diagnostic is deficient. | Not established beyond diagnostics category | Keep the fix diagnostic-only. |
| `TEST_ISOLATION_DEFECT` | Network/service checks passed at startup; no cross-test contamination evidence. | Not established | None without evidence. |
| `INFRASTRUCTURE_FAILURE` / `DEPENDENCY_FAILURE` | No provider outage or dependency error recorded. | Not established | No infrastructure remediation justified. |
| `TIMEOUT_OR_RESOURCE_FAILURE` | Elapsed time after worker start was about 10 seconds, below 45-second inner and 120-second Compose limits. Memory/cgroup telemetry is absent. | Timeout not supported; resource cause unknown | No timeout or resource-policy change. |

Security implications: the failure did not demonstrate an authorization bypass, direct network route, release identity issue, or publication of partial results. The security acceptance after BotBuild execution did not run, so attempt 1 alone does not prove those downstream assertions for this scenario. No security control is relaxed by the diagnostic change.

## 7. Implementation decision and local change

**Primary outcome: `DIAGNOSTICS_ONLY`.**

The underlying failure cannot be established from retained evidence, but the blank failure message and omitted inner exit code are directly confirmed in source and remote logs. A narrow change in `tooling/scrapy_live_gateway_smoke.py` now reports `stage=bot-execution`, the inner process exit code, and bounded stdout/stderr tails. Captured empty streams are marked `<empty>`; unavailable streams (`None`) are marked `<not captured>`. The zero-exit path and the acceptance result decision are unchanged.

Five deterministic tests in `tests/test_scrapy_live_gateway_smoke.py` cover empty and unavailable stream states, exit code and stage reporting, 1,000-character tails, and successful result validation plus unauthorized-origin rejection. They use synthetic output and mocked subprocess/Gateway calls; no Docker, external source, credentials, or live acquisition is used.

Rollback: revert the two code files on the feature branch and retain this investigation report as evidence. No database, Compose, workflow or runtime state migration exists.

## 8. Validation and remote status

- `uv run --locked python -m unittest tests.test_scrapy_live_gateway_smoke -v` — 5 passed.
- `uv run --locked ruff check tooling/scrapy_live_gateway_smoke.py tests/test_scrapy_live_gateway_smoke.py` — passed.
- `uv run --locked ruff format --check tooling/scrapy_live_gateway_smoke.py tests/test_scrapy_live_gateway_smoke.py` — passed.
- `make governance-check` — passed.
- `make check` — passed. Python suite breakdown: observability 4; BotBuild 11; contract resolution 8; Scrapy collector 5; collector engineering 28; execution coordination 52; acquisition output 49; acquisition application 25; acquisition lifecycle 13; work intake 18; root suite 284 run, 26 skipped and 258 passed. Go vet and tests passed for artifact custody and Acquisition Gateway. Ruff lint/format, migration, docs, ADR, naming, and architecture checks passed.
- `git diff --check` and explicit trailing-whitespace/final-newline checks for all three in-scope files — passed.
- `actionlint` is not required for this change because no workflow file changed; workflow source remains unchanged.
- No local live acquisition or Docker acceptance was run.
- Local checks validate the branch contents only. The prior successful main rerun did not include this diagnostic patch; validate the exact PR head with all seven jobs after publication.

Original main run attempt 1 remains failed and is not erased. One `gh run rerun 46329161904 --failed` was started after focused local tests. Attempt 2 on the same SHA completed successfully: the previously failing Scrapy step passed from 00:51:52Z to 00:52:31Z, and the entire interoperability job completed successfully at 01:10:48Z. All later Source/Release, BC13, M9, redirect, bounded-failure, backup/restore, and reconciliation acceptance steps passed. The consolidated run conclusion is success, with all seven jobs successful across the original successful jobs and attempt 2 of the previously failed job. Attempt 2 does not include this unpushed diagnostic change. No further rerun is planned.

## 9. Gate and readiness

- **G2.2.2 closure:** `CLOSED_WITH_DOCUMENTED_TRANSIENT_FAILURE`. The original Scrapy failure was not reproduced by the single same-SHA rerun and the full interoperability job plus all seven jobs concluded successfully. This is evidence of non-reproduction for this gate, not proof of a transient mechanism or a fix; retain attempt 1 and the root-cause uncertainty.
- **R2.3.1:** `R2.3.1_READ_ONLY_ALLOWED` for an architecture/configuration assessment only; no R2.3 work was started in this investigation. Runtime, configuration, Compose, or acquisition changes remain deferred while the cause is unresolved.
- **Implementation publication:** review is through the focused G2.2.2-F PR; merge remains a separate human decision.

### R2.3.1 entry prerequisites (prepared, not started)

- Baseline after the diagnostic PR is integrated: obtain and verify the then-current `main`; current pre-PR baseline remains `a1bf56756b53b1d494a5a3dc45305eb786157c0c`.
- Carry the original nonzero BotBuild event and successful same-SHA rerun as an unresolved reliability risk; the diagnostic change is not a root-cause correction.
- Keep the next increment assessment-only: inventory configuration, ownership, host/container boundaries, Compose usage, and developer tooling. No `.env` normalization, Compose edits, or runtime changes in the assessment.
- Preserve source authorization, Gateway enforcement, protected worker isolation, BotBuild/BotRelease identity, BC04 coordination authority, BC05 output ownership, BC06 custody, least privilege, and fail-closed artifact verification.
- Relevant historical references for the next assessment are the preserved local R0.2 architecture baseline and R2.1 CI topology, developer tooling, and artifact reliability assessments. Those historical files remain local-only and are deliberately excluded from this PR.

## 10. Repository state

The diagnostic work is on `fix/controlled-live-botbuild-diagnostics`, branched from verified main `a1bf56756b53b1d494a5a3dc45305eb786157c0c`. Only the smoke diagnostic, its focused tests, and this new investigation report are in scope. Historical R0–R2.1 assessment files, local ignored state, existing branches and the registered worktree are preserved.
