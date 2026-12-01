# Monorepo and developer tooling

## Verified layout

| Concern | Current implementation | Recommendation / compatibility |
|---|---|---|
| Python project | Root tools project plus 11 explicit Python application/library workspace members in `pyproject.toml`; shared `uv.lock`; Python `>=3.12`, `.python-version` 3.12, CI uv 0.9.8. | Keep one uv workspace while packages share resolution and named consumers. Each member keeps its own project metadata and owner. Any member/dependency change updates lock and tests workspace resolution. |
| Python boundaries | Apps include Scout, collector engineering, worker, BC04, BC05, acquisition application/lifecycle and BC13; libraries include BotBuild, contract resolution and observability. | Current layout aligns with code ownership; no package move or new shared library. Library maturity and promotion gates already exist in `docs/architecture/libraries.md`. |
| Go modules | `apps/acquisition-gateway` and `apps/artifact-custody`, each with independent `go.mod` and `go.sum`, Go 1.27.0 language directive and toolchain 1.27.4. No `go.work`. | Keep independent modules and module-local dependency manifests. No evidence of cross-module source import. CI should continue testing each module independently; a temporary local workspace is an experiment only if repeated co-edit friction is documented. |
| Other languages | No tracked Rust application/library manifest or Cargo workspace; no TypeScript package/workspace was found. Scrapy is a Python dependency/runtime, not a separate language workspace. | Do not add scaffolding for prospective languages. Cross-language domain interchange remains versioned wire contracts and owner adapters. |
| Contracts | `contracts/` contains versioned/draft JSON and examples with component owners. | Keep schemas language-neutral; consumer models and persistence models remain owner-local. A generated language binding would need compatibility and consumer tests. |
| Generated/build output | Go binaries/images and Python builds are produced under module/container workflows; no universal generated-code directory contract found in current evidence. | Inventory output directories per package when a build artifact becomes part of a published distribution. Never check in machine-local generated secrets/config. |

uv workspaces deliberately share a lockfile and resolution across members; root standards say the workspace root is development tooling and explicit membership is intentional. A Go `go.work` would make local multi-module resolution differ from consumer module resolution; current CI/tooling has no proven use case requiring that difference. See the official [uv workspace guide](https://docs.astral.sh/uv/concepts/projects/workspaces/) and [Go multi-module workspace tutorial](https://go.dev/doc/tutorial/workspaces/).

### Module/library decision alternatives

| Decision | Alternative A | Alternative B | Assessment |
|---|---|---|---|
| Go | Independent modules (current) | Tracked root `go.work` | Keep A. It matches two independently built deployables and preserves consumer-facing module resolution. B is only useful for coordinated source edits and risks masking missing module declarations; any local experiment is untracked/ignored and CI uses `GOWORK=off`. |
| Python | Explicit workspace members and owner-local metadata (current) | Separate uv lock/project for each app | Keep current until dependency conflicts, release isolation or consumer installation requirements demonstrate need. Separate locks increase update drift; shared lock constrains compatible resolution. |
| Shared libraries | Promote only narrow packages with named consumers (current rule) | Create general shared/common package for repeated helpers | Keep current. Similar syntax/algorithms do not prove shared lifecycle, error semantics, security policy or ownership. No generic bucket. |
| Cross-language use | Wire contracts and adapters (current architecture) | Direct source-level shared package or DB access | Keep contracts/adapters. Direct imports cannot bridge Go/Python safely and shared persistence would violate ownership boundaries. |

Fork consumers should be able to add private packages/apps under documented ownership without editing platform contracts or weakening checks. The fork guidance should explain uv membership/lock implications, independent Go modules, secret/template ownership, and which paths are extension points versus platform-owned. Do not promise a stable package distribution API where none exists.

## Developer command surface

`Makefile` is a common facade, but it combines several classes:

| Class | Examples | Effect |
|---|---|---|
| Governance/quality | `make governance-check`, `make check`, format/lint/ADR/docs/naming/architecture targets | Local static checks and offline tests; no Docker according to engineering standards. |
| Package verification | `test-libraries`, Go format/vet/test/race/build/vuln targets, Scrapy conformance | Owner tests and compiler/build commands; dependencies are uv or Go. |
| Integration harness | `test-integration`, BC05/BC06/M9 acceptance targets, Scout HTTP/E2E | May start Compose infrastructure, generate fixtures, run migrations and exercise persistence; opt-in and side effects vary by target. |
| Developer service lifecycle | `db-up/status/down`, Mongo, artifact-custody, Scout setup/status | Starts/stops containers, provisions roles or generates local files. `down` can preserve volumes; inspect recipes/runbook before use. |
| Operational/acquisition | preflight, inspect, reconcile, release, authorized-live, resource benchmark | Reads local settings, capability files, DB/object store, and in some targets performs bounded acquisition or writes operational records. Not safe to infer effect from target name alone. |

Make uses `uv run --locked` broadly and Go module commands for Go. Recipes explicitly source multiple env files and set per-command overrides; some tools invoke external `python`/`python3`, shell, Docker Compose and `go`. The local shell's interpreter availability was not normalized by this assessment. Exact host portability should be tested, not inferred from source spelling. Paths in targets are generally repo-relative and assume invocation from repository root; scripts sometimes derive root from `__file__`, so caller behavior is mixed.

Verified ergonomic gap: the same database/config scope is assembled in Make, helper scripts, Compose and application code. The Make target inventory is large, and high-impact operator targets sit beside static checks. However, this is not by itself proof of poor maintainability. A requirements-led improvement is to classify targets by owner, prerequisites, network/data effects, env files, and safe command status, then expose `make help` examples that use that metadata. Do not deduplicate behavior until duplicate sources of truth are demonstrated.

### CLI alternatives, including Rust

| Choice | Convenience | Cost / risk | Fit now |
|---|---|---|---|
| Keep Make and component Python tools (recommended) | Existing commands; no extra installation in current CI | Help/side-effect metadata needs improvement; interpreter and shell portability vary by host | Best current fit because operations are owner-specific and most workflows already use Python. |
| Dedicated Python repo tool | Better typed inventory/report APIs; reuse uv dependencies | Still requires Python/uv bootstrap; can become a second dispatcher and duplicate owner tools | Candidate only if multiple read-only governance commands share stable metadata/API. |
| Go utility | Single binary, native Go parsing/runtime available | Adds another Go package and cross-platform builds; weak fit for Python/Compose owner operations | No demonstrated requirement; Go modules are for product deployables. |
| Rust CLI | Static/native distribution and strong typed parsing for a bounded read-only API | Adds a third systems toolchain, Cargo/dependency audit, binaries per platform, signing/update/support, CI and contributors’ setup; no current performance bottleneck | **REQUIRES_REQUIREMENTS**, not approved. Only a read-only deterministic inventory validator might qualify after supported OS, install channel, ownership and adoption requirements are explicit. |

No Rust CLI, `go.work`, package moves or shared-library extraction belongs in the first configuration increment. A future CLI evaluation must compare clean-checkout bootstrap time, installation/distribution friction, deterministic output, maintenance burden, portability, security surface and actual active users. Speed alone is not a justification for repo metadata work.

## Safe first improvements and tests

1. Add an owner-reviewed target catalog to the existing developer guide: command, class, prerequisites, env files, network access, data mutations, cleanup semantics and CI equivalent.
2. Verify scripts on a declared macOS/Linux matrix using the documented `uv`, Make, shell and Go versions. Test paths with spaces and execution from outside repo root where supported.
3. Test `make check` in a clean checkout with no local `.env`, Docker daemon or live credentials. Keep integration commands explicitly opt-in.
4. Validate workspace builds and independent Go module resolution. Add `GOWORK=off` to the module gate only if it is not already enforced in the effective workflow.
5. Document fork extension points and ownership approval; do not classify every new path as a public API.
