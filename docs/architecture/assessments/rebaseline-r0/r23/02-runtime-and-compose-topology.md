# Runtime and Compose topology

## Runtime classification

| Process group | Class / owner | Language and entrypoint | Dependencies, storage, network and lifecycle |
|---|---|---|---|
| Root checks, linters, docs/ADR/architecture validators | Developer host tooling / repository governance | Python 3.12 via uv; `make governance-check`, `make check` | Offline and non-mutating by documented contract. Does not require Docker or live-source access. CI invokes checks with read-only token. |
| Scout MCP broker, relay and authoring host | Long-running local or protected authoring service / BC14 | Python; Scout package/CLI and MCP tool host | PostgreSQL for durable state; evidence/artifact roots outside repo; controlled proxy for authorized HTTP; local vs trusted policy and filesystem trust are separate modes. Compose sandbox/E2E fixtures do not make a developer agent process isolated. |
| PostgreSQL profile | Infrastructure dependency | PostgreSQL 18.4 container | `data-mozaic-scout-local` project, local persistent volume, host loopback port default 55432, health check. Shared external default network for owner DB consumers. Preserve local volume. |
| MongoDB profile | BC05 infrastructure dependency | MongoDB 8.0.38 container plus one-shot replica-set/app-user initializer | Separate named network and persistent volume; loopback host port 27017; mounted local keyfile; health check then init. Credentials divided between root and application user. |
| Artifact Custody, RustFS, migrations, provisioning, reconciliation | Long-running platform service plus infrastructure and short-lived operational utilities / BC06 | Go service and utility targets; RustFS S3-compatible container | PostgreSQL network plus separate `internal: true` storage network; RustFS persistent volume. Migration/provisioning one-shots; reconcile and integration tests opt-in by profile. Local service token mode only. Do not conflate backup of PostgreSQL metadata with backup of object bytes. |
| Acquisition Gateway | Long-running protected authorization/egress service / BC10 | Go container | Loopback host port, persistent quota/evidence state, trusted config read-only mount; `worker-gateway`, `controlled-source`, `gateway-egress` networks. Gateway is multi-homed; worker has only `worker-gateway`. Health check and resource bounds. |
| Controlled source fixture | Test harness / Gateway acceptance | Go container | Test-only TLS mounted read-only; `controlled-source` network only; unprivileged UID, no new privileges, bounded resources. Not a production source server. |
| Scrapy live worker | Protected short-lived execution worker / BC15 with BC04 coordination | Python/Scrapy in multi-bot image; mounted capability and optional inputs; reports results under bounded mounted directory | `test` or `operator` profiles; only `worker-gateway`; read-only root FS, tiny tmpfs, dropped capabilities, no-new-privileges. Current service limit is 64 MiB, 0.25 CPU and 32 PIDs. This limit has not been shown to cause the intermittent subprocess failure. |
| BC04, BC05, BC13, lifecycle, acquisition application | In-process application/context modules; some short-lived acceptance tools | Python modules under `apps/`; invoked via uv/Make | Context-specific PostgreSQL/MongoDB adapters and public contracts; local acceptance scripts may compose components but do not transfer ownership. CI runs controlled disposable infrastructure for integration suites. |
| Scout HTTP E2E fixtures | Test harness | Squid, TLS fixture, DNS fixture and blocked sink containers | Isolated E2E network and explicitly generated config/cert/IPs; host control ports loopback. Short-lived acceptance. |
| Scout egress sandbox | Protected-tool egress boundary / BC14 test topology | Squid proxy plus probe container | Proxy bridges controlled egress and tool-internal networks; probe sits on internal-only side. Targeting and lifecycle are via dedicated tooling; no direct-source bypass. |
| GitHub integration services | CI-owned infrastructure | Actions runner, Compose profiles | Disposable Postgres/Mongo/RustFS and fixture-only source; starts/stops are inside CI job, with volumes preserved until runner disposal. Artifact release checks have separate scoped identity and exact ID handoff. |

## Compose inventory

| File / project | Purpose and profile | Network/storage properties | Operational caution |
|---|---|---|---|
| `deployments/compose/postgres.compose.yaml` / `data-mozaic-scout-local` | Local PostgreSQL, unprofiled | Named persistent volume; loopback port; healthy check | `make db-down` must not be treated as data deletion. Avoid one shared root `.env` being interpreted as a platform-wide config contract. |
| `deployments/compose/mongodb.compose.yaml` | BC05 replica set | Dedicated `data-mozaic-bc05-mongo` network; named persistent volume; local keyfile mount; loopback port | Init service owns replica-set and app-user bootstrap; app URI and admin URI differ. |
| `deployments/compose/artifact-custody.compose.yaml` / `data-mozaic-bc06-local` | RustFS, BC06 service and one-shot utilities; `tests`, `operations` profiles | Storage network is internal; BC06/Postgres network is external and reuses local Postgres network; named RustFS volume; host ports loopback | `depends_on: service_healthy/completed_successfully`; static resource bounds and health checks exist. No `deploy.resources` blocks were found; do not change limits in an assessment. |
| `deployments/compose/acquisition-live.compose.yaml` | Gateway and controlled source; worker `test` and `operator` profiles | Worker-gateway network separated from source; gateway joins source, worker and egress; trusted/capability mounts; persistent gateway state | The `operator` profile is not an authorization substitute. `GATEWAY_TEST_STATIC_AUTHORIZATION` default is fixture-only; production authorization must remain BC04 enforced. |
| `deployments/compose/scout-http-e2e.compose.yaml` | Controlled HTTP E2E | Squid, test HTTPS, test DNS, blocked sink; fixed isolated subnet supplied by harness | Generated addresses/config are per acceptance; do not run statically outside its wrapper. |
| `deployments/compose/scout-tool-sandbox.compose.yaml` | Scout controlled tool egress | Squid spans egress and internal networks; tool probe is on internal side | Two-network proxy boundary is security-relevant. Any network/profile change requires adversarial direct-route tests. |

### Lifecycle and resource observations

- Compose profiles segment selected test, operator, test-service and reconciliation processes. They are not a complete environment/profile taxonomy: unprofiled services start as ordinary project services, and Make selects files, env files and profiles.
- `depends_on` health/completion expresses local startup order, not application-level readiness, distributed availability or recovery guarantees.
- Named volumes persist data across local container recreation. `.local` contains host-side secret material such as Mongo keyfiles and generated config. The G3 checkout’s ignored state remains preserved.
- Most service ports bind `127.0.0.1`; egress fixtures are explicitly network-scoped. Do not generalize this to every local tool process.
- Service `mem_limit`, `cpus` and `pids_limit` are legacy Compose-level settings; no Compose `deploy.resources` was found. CI invokes separate opt-in environments and does not use the operator profile.
- Gateway spool default in Compose (64 MiB) is independent of worker memory (64 MiB). Neither is evidence for the unexplained Scrapy subprocess issue; live throughput or memory impact is unmeasured here.
- Host tools remain valuable for Make, uv, Go, actionlint, static checks, build coordination and some local operator commands. Containers are appropriate for bounded services, protected execution and integration dependencies. Move a process only when its isolation, reproducibility or lifecycle requirement justifies the cost.

## Alternatives and target

**A — Keep owner/use-case Compose files and publish a topology/runbook index (recommended first).** Small change, preserves boundaries, helps operators see profiles, external networks, env files and persistent data. Acceptance: metadata table can be checked against Compose; each mutating target identifies start/stop/migration/data effects; no network changes.

**B — One merged Compose model with overlays.** Reduces duplicated fragments and may simplify commands, but profile activation, interpolation sources, project names, service discovery, external-network sharing and persistent-volume identities change together. Requires proof rendered models preserve isolation and a safe volume/network migration. Not justified before topology requirements and regression fixtures exist.

**C — Move all execution into one container/developer environment.** Rejected: host tools, tests, runtime workers and local operator utilities have distinct trust and lifecycle. A single environment can expose mounted credentials or operational data to tools that do not need them.

No resource-limit or container-image changes are recommended in R2.3.2 or this assessment. A Compose topology change must preserve Gateway enforcement, protected worker network reachability, BC04 run authority, BC05 publication, BC06 custody, CI BotBuild/Release identity and artifact verification.
