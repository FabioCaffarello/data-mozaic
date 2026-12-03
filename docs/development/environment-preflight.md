# Developer environment preflight and command effects

This guide summarizes the prerequisites and local effects of selected developer workflows. It complements the [engineering standards](standards.md) and [component configuration guide](configuration.md). The preflight is diagnostic only; it does not install tools, create files, start services, or run Make recipes.

## Evidence and support status

The checked-in repository does not declare a broad officially supported developer OS matrix. The support levels below distinguish observed automation from recommendations.

| Environment or requirement | Evidence | Classification |
|---|---|---|
| Linux, Ubuntu 24.04 runner | All seven jobs in `.github/workflows/ci.yml` use `ubuntu-24.04`. The workflow does not explicitly assert the runner CPU architecture. | CI_VERIFIED |
| macOS ARM64 | The R2.3.3 host reported Darwin/arm64 on 2026-12-01, and focused plus full repository checks passed there. This is one locally verified host, not a project-wide support commitment. Other macOS architectures remain best-effort. | LOCALLY_VERIFIED (arm64 host only) |
| Other Linux distributions | No separate distribution matrix is declared. | UNDETERMINED |
| Windows | The repository uses Unix shell recipe syntax and does not declare a native Windows workflow. | UNDETERMINED |
| Python | `.python-version` selects 3.12 and the root plus Python workspace members require Python >=3.12. | Declared minimum: 3.12 |
| uv | CI installs uv 0.9.8. Developer standards require compatibility with the lock but do not declare a minimum. | CI version known; developer minimum UNDETERMINED |
| Go | Both Go modules declare `go 1.27.0` and `toolchain go1.27.4`. Make selects `GOTOOLCHAIN=go1.27.4`; Go may obtain that toolchain when module commands run. | Module toolchain known; host executable policy depends on Go's toolchain selection |
| Make and Git | Both are used by repository workflows. No minimum versions are declared. | Presence required for Make workflows; minimum UNDETERMINED |
| Docker Compose | Opt-in infrastructure recipes use `docker compose`; no minimum Docker/Compose version is declared. | Required only for infrastructure workflows; minimum UNDETERMINED |
| GitHub CLI (`gh`) | Useful for local PR work, but not used by repository verification commands. | Optional |

The current assessment host was macOS arm64, Python 3.12.12, uv 0.9.8, GNU Make 3.81, Git 2.39.5, Go 1.26.5 and Docker CLI 28.5.1. These are observations on that host, not minimum versions or a support promise. In particular, the Go executable may select the repository toolchain when a Go target runs; preflight does not trigger that behavior.

## Run preflight

Use `make help` to find the curated public developer commands; it intentionally omits internal Make helpers. Review the command effect catalog and the owning runbook before choosing any service, integration, migration, or acquisition command.

`make preflight` checks the governance capability. Select a narrower or broader capability by invoking the stdlib-only script directly:

```sh
python3 tooling/dev_preflight.py --capability governance
python3 tooling/dev_preflight.py --capability python-development
python3 tooling/dev_preflight.py --capability go-development
python3 tooling/dev_preflight.py --capability local-infrastructure
python3 tooling/dev_preflight.py --capability controlled-acquisition
python3 tooling/dev_preflight.py --capability governance --format json
```

The command catalog is [`config/development/command-capabilities.json`](../../config/development/command-capabilities.json). It records a reviewed subset of public developer commands; it is not generated from Make and does not claim to cover every internal target.

`PASS` means the check met a declared requirement or verified platform level. `FAIL` identifies an absent required executable/file, a known version below its minimum, or an explicitly unsupported platform. `WARN` is non-blocking, such as an absent optional tool or a best-effort platform. `UNKNOWN` means the repository has not established a policy or a probe could not classify the result. `NOT_APPLICABLE` marks tools that were not probed because the selected capability does not need them. Only `FAIL` produces exit status 1; invalid metadata or a requested capability that does not exist exits 2. `UNKNOWN` is not a pass.

The executable probes run only each tool's version command, with a two-second timeout. File checks examine presence only. They do not read environment values. Docker daemon reachability, service readiness, credentials, network policy and source authorization are not tested. No network requests, installs, synchronization, builds, environment creation, service lifecycle, migration, or application commands occur.

## Capability prerequisites

| Capability | Required tools | File presence checks | Notes |
|---|---|---|---|
| `governance` | `python3`, `uv`, `make`, `git`; `gh` optional | Root Make/Python lock metadata | Preflight only. Running governance targets through `uv run` may populate the local environment/cache or download missing dependencies. |
| `python-development` | `python3`, `uv`, `make`, `git` | Root Make/Python lock metadata | Python >=3.12 is declared. `make check` runs offline tests and does not require Docker/PostgreSQL, though tools may populate caches. |
| `go-development` | `go`, `make`, `git` | Both independent Go module manifests | Make selects Go 1.27.4; module/toolchain resolution may access the network when Go targets are executed. |
| `local-infrastructure` | Docker CLI with Compose plugin, `make`, `uv`, `python3` | PostgreSQL Compose file and `.env` presence | `.env` contents are never read. Preflight does not inspect the Docker daemon or start PostgreSQL. |
| `controlled-acquisition` | Docker CLI with Compose plugin, `make`, `uv`, `python3` | `.env` plus BC04, BC13, MongoDB and BC06 environment file presence | `.env` is required by the BC13 acceptance setup in this capability. Presence is not validity, authorization, or readiness. These workflows may migrate databases, provision stores, write durable records and contact authorized sources. |

An absent environment file is a diagnostic only; create or update local files through their component-owned instructions. Never commit local secret-bearing `.env` files.

## Command effects and safe use

The machine-readable [command catalog](../../config/development/command-capabilities.json) is the maintained source for selected commands, prerequisites, multiple effects, CI applicability and safe-use guidance. It covers governance and quality, dependency synchronization, PostgreSQL lifecycle/migration/integration, BC13 acceptance, authorized acquisition and release-evidence inspection. Effects include indirect effects of prerequisites where verified: for example, `uv run` may populate the local environment/cache, `db-up` starts services and may write volumes, and migration/acceptance commands mutate databases. Controlled acquisition requires explicit source/release authorization and can produce durable platform state. `UNKNOWN` requires case-specific review.

The catalog includes the reviewed local PostgreSQL, MongoDB, BC06 custody, Scout E2E/sandbox and controlled Gateway Compose lifecycle commands, as well as migrations, BC13 acceptance, authorized acquisition and release-evidence inspection. It does not statically analyze arbitrary Make expansion, shell behavior, dynamic scripts or all downstream services. Its source references let reviewers trace each classification. Effects marked `UNKNOWN` remain advisory and never become executable through preflight. The [Compose topology guide](compose-topology.md) summarizes the files and persistent/network boundaries without duplicating per-command metadata.

## Configuration and reporting gaps

BC04 and BC13 examples and current precedence evidence live in the [component configuration guide](configuration.md). Preflight checks only environment-file names selected for a capability; it does not parse `.env`, validate secret values, resolve effective precedence, connect to services, or prove authorization. If a tool is missing or a policy is `UNKNOWN`, report the capability, host OS/architecture, command, redacted diagnostic and relevant version text. Do not send environment contents, tokens, connection strings or authorization headers.

## R2.3.4 entry prerequisites

Before restructuring Compose topology, map each existing Compose profile to its owning workflow, network exposure, volume lifecycle, health checks, resource limits and CI caller. Keep development infrastructure, integration tests and protected acquisition distinct. Establish per-profile acceptance tests and rollback before changing topology; do not infer that a preflight result means a service is safe to start.
