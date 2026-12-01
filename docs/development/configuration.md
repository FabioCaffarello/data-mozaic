# Component configuration for local development

This page describes the current BC04 Execution Coordination and BC13 Work Intake local configuration contract. Runtime configuration remains owned and parsed by each component. This is a developer guide, not a platform-wide runtime schema or a production deployment guide.

For the broader verified inventory, source limitations, and trust-boundary context, see the [R2.3.1 configuration assessment](../architecture/assessments/rebaseline-r0/r23/01-configuration-and-environments.md). The machine-checked subset for these two examples is in [`environment-contracts.json`](../../config/development/environment-contracts.json).

## Owners and settings

| Setting | Owner and consumer | Type, requiredness, and current default | Sensitivity and scope |
|---|---|---|---|
| `BC04_DATABASE_URL` | BC04 Execution Coordination; durable repository consumers including `tooling/execution_coordination_reconcile.py` | PostgreSQL DSN; required by durable database operations; no application fallback was found at the cited consumer. | Contains an application database credential; local development/test database only in these targets. |
| `BC04_OWNER_DATABASE_URL` | BC04 Execution Coordination; `tooling/execution_coordination_migrate.py` | PostgreSQL DSN; required by the BC04 migration command; no default. | Owner/migration credential; do not use for application access. |
| `BC04_GRANT_KEY_ID` | BC04 Execution Coordination; `tooling/execution_coordination_reconcile.py` | String key identifier; required by grant-signing/reconciliation path; no default at the cited consumer. | Identifier, not itself a secret; local fixture scope here. |
| `BC04_GRANT_SIGNING_KEY` | BC04 Execution Coordination; `tooling/execution_coordination_reconcile.py` | Hex-encoded signing seed; parsed with `bytes.fromhex` and validated by the signing path; required for that operation; no default. The setup utility generates 32 random bytes represented as hex. | Signing secret; local fixture only. Never commit the generated value or use the example placeholder. |
| `WORK_INTAKE_DATABASE_URL` | BC13 Work Intake; supplied to the BC13 store by its owner and consumed by Work Intake acceptance/orchestration, including `tooling/run_authorized_live_json.py` | PostgreSQL DSN; required by database-backed Work Intake operations; no default established by the cited consumer. | Contains an application database credential; local development/test scope. |
| `WORK_INTAKE_OWNER_DATABASE_URL` | BC13 Work Intake; `tooling/work_intake_migrate.py` | PostgreSQL DSN; required by migrations; no default. | Owner/migration credential; separate from application access. |
| `WORK_INTAKE_APP_ROLE` | BC13 Work Intake; `tooling/work_intake_migrate.py` | PostgreSQL role name; optional at the migration script, which defaults to `work_intake_app`; the example states that same value explicitly. | Non-secret local role name. |

The bounded context owns the accepted setting and its validation. The local PostgreSQL service configuration (`POSTGRES_*`, `SCOUT_POSTGRES_PORT`, and `SCOUT_DATABASE_URL`) belongs to the shared development infrastructure and supplies the database/endpoint used by the owner setup utilities. The app and owner DSNs intentionally represent distinct database roles. A consumer does not become the setting owner merely because it receives a DSN.

## Examples and generated local files

- [BC04 synthetic example](../../.env.execution-coordination.example)
- [BC13 synthetic example](../../.env.work-intake.example)

The `.example` files document names and safe shape. Their `replace-with-...` values are deliberately unusable placeholders; do not source them as credentials and do not commit a generated local file. `make execution-coordination-durable-setup` and `make work-intake-setup` generate ignored component files with random local credentials and restrictive file permissions. The setup commands use the local PostgreSQL admin DSN and create database roles; they can mutate local database state. Review their prerequisites before running them. They preserve an existing generated file rather than replacing it.

The database must be available before setup. `make db-up` starts the local PostgreSQL service and uses its existing persistent volume. Do not remove that volume as part of ordinary setup. The BC04 and BC13 setup utilities require `SCOUT_DATABASE_URL`; each then writes its own `.env.execution-coordination` or `.env.work-intake` file. Migration and integration commands use the component file. These targets are opt-in and are not part of offline `make check`.

## Sources and precedence observed

There is no single global precedence rule. Direct Python consumers read `os.environ`; they do not load dotenv files themselves. The Make recipes create the process environment by sourcing named files with shell export enabled.

| Entry point | Observed source order and behavior |
|---|---|
| `execution-coordination-durable-setup` | Sources root `.env` when present, then runs the BC04 setup utility. The utility reads `SCOUT_DATABASE_URL` and optionally `SCOUT_POSTGRES_PORT`; generated BC04 values are written to the component file. |
| `execution-coordination-durable-migrate` and `execution-coordination-durable-tests` | Depend on the setup target, then source `.env.execution-coordination`; the migration reads `BC04_OWNER_DATABASE_URL`, and tests/other selected tools read the keys they need. |
| `work-intake-setup` | Depends on BC04 setup, then sources root `.env` for the BC13 setup utility. That utility reads `SCOUT_DATABASE_URL` and optionally `SCOUT_POSTGRES_PORT`, then writes the BC13 component file. |
| `work-intake-migrate` and `work-intake-postgres-tests` | Depend on the setup/migration targets and source `.env.work-intake`. The integration-test recipe assigns `WORK_INTAKE_TEST_DATABASE_URL` from `WORK_INTAKE_DATABASE_URL` after sourcing the file. |

For these recipes, a value assigned by a sourced file overrides the inherited shell value of the same name; when multiple files are sourced, a later assignment overrides an earlier one. Explicit recipe assignments that occur afterward override both. This describes the listed Make commands only. A direct invocation inherits its caller's process environment, and other Make/Compose/CLI entrypoints can have different source order. Do not infer a universal shell-versus-file precedence from these examples.

## Test-only and protected configuration

`WORK_INTAKE_TEST_DATABASE_URL` is created for the BC13 PostgreSQL integration-test recipe and is not part of the runtime example. `MOZAIC_LIFECYCLE_ACCEPTANCE` is used by selected controlled acceptance recipes and is not a production authorization. Malformed-response and failure-injection controls remain in test harnesses; they do not belong in these developer runtime examples. The examples contain neither production endpoints nor source-authorization capabilities.

Trusted acquisition settings, release identity, Gateway policy and worker capability files belong to separate protected operational boundaries. Do not copy them into these component examples. CI uses generated/scoped values and must not depend on local `.env*` files.

## Compatibility and validation

This guide and its templates do not change environment names, defaults, precedence, runtime loaders, authorization or persistence behavior. The deterministic `make environment-contract-check` validates the two templates against the scoped ownership record, declared consumer source, duplicate keys, and synthetic placeholder policy. It does not prove that every dynamic or inherited configuration input in the repository has been inventoried, nor does it validate a running database.
