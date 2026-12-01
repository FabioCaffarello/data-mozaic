# G2.2.2-F.2 — BC13 Acceptance Error Contract

## Summary

Run [46417318019](https://github.com/FabioCaffarello/data-mozaic/actions/runs/46417318019) for PR #36 failed in the BC06 PostgreSQL/RustFS and BC05/MongoDB Interoperability job, step 14, `Execute durable three-input BC13 parameterized acquisition`. The failed command was `make work-intake-acceptance`; the failure was not in the earlier protected-fixture, controlled Scrapy JSON, or Source/Release steps.

The immediate defect is an **ERROR_CONTRACT_DRIFT** between the PR #36 smoke-harness diagnostic format and the BC13 helper that extracts the worker status record. Confidence: high. The worker returned nonzero with `JSON_DOCUMENT_INVALID` and parser detail. The acceptance helper did not extract that record because it passed a JSON object followed by the new `stderr_tail` suffix to `json.loads`. The harness then reported a missing malformed-response diagnostic. No production worker classification change is justified.

## Evidence and execution path

1. GitHub Actions ran `make work-intake-acceptance`, which invokes `tooling/run_authorized_live_json.py --case work-intake` after the documented Work Intake migration, MongoDB readiness/provisioning, and custody setup. The workflow step and runner command are visible in run 46417318019.
2. The harness dispatches its accepted BC13 submissions to BC04. For the submission whose input ID is `input-D`, it writes bound parameters, sets `CONTROLLED_SOURCE_MALFORMED=1` when starting the controlled source, and runs `worker-scrapy-live` with the protected capability and input file. Other input IDs use `CONTROLLED_SOURCE_MALFORMED=0`.
3. `apps/acquisition-gateway/cmd/controlled-source/main.go` serves `{"items":[` for an authorized `/v1/items?limit=...` request when that flag is enabled. This is the deterministic malformed fixture.
4. `LivePlanSpider.parse_page` validates the Gateway response and its body digest metadata before storing the response body and calling `reference_runtime.select_json_records`. The parser wraps JSON decode failures as `RuntimeFailure("JSON_DOCUMENT_INVALID", str(error))`.
5. `scrapy_framework.run_live` writes a worker status record with `state: failed` and the runtime diagnostic, then exits nonzero. The run log captured the inner BotBuild exit code 1 and stdout diagnostic: `[JSON_DOCUMENT_INVALID] Expecting value: line 1 column 11 (char 10)`; stderr was empty.
6. The BC13 harness helper `_worker_failure_diagnostic` searches for the JSON status marker but used `json.loads` on the entire remaining error line. PR #36 now renders bounded stdout as `stdout_tail=<repr>` and appends `stderr_tail=...`; the valid JSON object is therefore followed by wrapper text and the parse fails. The malformed assertion then sees `None` and aborts before it records the expected BC04/BC13 failure state.

The raw parser phrase is not the classification contract. `RuntimeFailure` has an explicit code and existing collector tests assert `JSON_DOCUMENT_INVALID`. The subprocess status JSON, however, transports that code in its `diagnostic` string; it does not expose a separate structured `code` member. No runtime output schema change is warranted in this increment.

## Provenance assessment

The run log does not expose a distinct `input-D` submission ID, run ID, fetch ID, or response digest: the assertion aborts before the expected failure observation is printed, and the worker does not produce its normal result bundle after a parse failure. Do not infer those identifiers from the three successful inputs.

The malformed fixture itself is bound by repository-owned harness setup: the same `input-D` predicate controls both the source's malformed-response setting and the expected-failure branch; the controlled-source implementation emits the fixed malformed body only under that setting. The worker's `JSON_DOCUMENT_INVALID` follows Gateway evidence validation and JSON parsing. Together these establish the intended scenario and parser rejection with high confidence, but this run did not retain an independent response digest/fetch record for input D. The acceptance remains fail-closed and must continue requiring both the input-D scenario binding and the exact parser classification.

## Classification and alternatives

Primary classification: **ERROR_CONTRACT_DRIFT** (high confidence): PR #36's diagnostic rendering changed the line grammar consumed by the BC13 status-record parser. The raw diagnostic itself contains the expected parser detail. The production parser classification is consistent with the controlled response.

| Option | Assessment |
|---|---|
| Correct the harness extraction and assert the stable error code | Selected. Parse one JSON status object from the bounded stdout tail, tolerate only trailing wrapper text, bind the expected case to `input-D`, require a failed status and exact `JSON_DOCUMENT_INVALID` code, and reject unexpected success. |
| Change worker classification | Rejected. The classification is already emitted by the parser and covered by runtime tests; no incorrect worker behavior is evidenced. |
| Add a new response-provenance contract or change BotBuild output | Deferred. The deterministic fixture and binding establish the scenario, while a new cross-process result schema would broaden this targeted fix. |
| Leave behavior unchanged | Rejected. The parser incompatibility is reproduced from the logged format and code, and blocks required CI. |

## Implementation and tests

The BC13-only correction is on `fix/bc13-malformed-response-acceptance`, based on main `a1bf56756b53b1d494a5a3dc45305eb786157c0c`. It:

- Parses a JSON worker status record from the bounded diagnostic line while tolerating the suffix added by the smoke diagnostic wrapper; legacy unwrapped output remains supported.
- Uses the same `input-D` predicate to set the controlled malformed source flag and to require the expected failure.
- Accepts only the `JSON_DOCUMENT_INVALID` classification, regardless of the parser's human-readable detail.
- Rejects a missing/wrong classification and rejects successful completion for `input-D`.
- Leaves parser behavior, authorization, Gateway enforcement, release identity, BC04 failure handling, publication and custody unchanged.

Deterministic tests cover the PR #36 wrapper format with empty and nonempty stderr, legacy format, malformed status JSON, rejection of unrecognized suffixes, variable parser text under the stable code, wrong and missing classification, unexpected success, and the input-D-only binding. The collector runtime test now asserts the `JSON_DOCUMENT_INVALID` code for both duplicate-key JSON and the exact controlled malformed body. Existing successful `input-A` through `input-C` evidence is retained; no live acquisition was run locally.

## Validation and limitations

Local validation on this branch:

- `uv run --locked --all-packages python -m unittest discover -s tests -p 'test_work_intake_acceptance_diagnostics.py' -v` — 11 passed.
- `uv run --locked --all-packages python -m unittest discover -s tests -p 'test_collector_playbook_v2.py' -v` — 26 passed.
- `uv run --locked ruff check tooling/run_authorized_live_json.py tests/test_work_intake_acceptance_diagnostics.py tests/test_collector_playbook_v2.py` — passed.
- `uv run --locked ruff format --check tooling/run_authorized_live_json.py tests/test_work_intake_acceptance_diagnostics.py tests/test_collector_playbook_v2.py` — passed.
- `make governance-check` — passed; docs, ADR, naming, and architecture checks passed.
- `make check` — passed; root discovery ran 290 tests, with 26 skipped and 264 passed; all Make-invoked Python library/application suites and Go checks passed.
- `git diff --check` — passed.

No Docker-backed acceptance target was run locally. The PR #36 CI run is not green: six jobs passed, while interoperability failed at the BC13 acceptance assertion. At the time of this assessment, the correction was unpublished and had no remote validation.

The original pre-PR#36 Scrapy subprocess failure remains a separate, undetermined event. This change fixes the acceptance harness's incompatibility with the diagnostic format; it does not establish or fix that original failure's cause.

## Rollback and remote plan

Rollback by reverting the BC13 harness and unit-test commit on its dedicated branch. No database, Compose topology, artifact format, worker runtime, security policy, or production data is migrated.

After publishing the dedicated BC13 PR, require all seven jobs, including Quality Gate, Integration Security Gate, and BC05/BC06 interoperability. If it passes and is integrated with owner approval, verify main-push CI and then rerun/re-evaluate PR #36 against updated main. A local unit test is not evidence that either remote acceptance passed.
