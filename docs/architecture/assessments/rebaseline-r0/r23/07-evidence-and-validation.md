# Evidence and validation

## Baseline and G3 closure

- G3 closure documentation branch: `docs/g3-integration-closure`, original commit `9a73b467e242811e2a1fbbd829f3bb6cae1500a2`, parent `ded53df975d74f92990a8042043b3637f2ba4075`.
- G3 report PR: [#39](https://github.com/FabioCaffarello/data-mozaic/pull/39); head `9a73b467e242811e2a1fbbd829f3bb6cae1500a2`; squash merge `830a6268f3533a577b5d6a1372ac27d05281e3e7`.
- PR #39 run [46572392367](https://github.com/FabioCaffarello/data-mozaic/actions/runs/46572392367) succeeded with all seven jobs. Longest job, BC06 PostgreSQL/RustFS + BC05/MongoDB, completed in 21m18s. Integration Security Gate and Quality Gate passed. Final main push run [46575090358](https://github.com/FabioCaffarello/data-mozaic/actions/runs/46575090358) completed successfully with all seven jobs on baseline `830a6268` (longest BC06 interoperability job completed in 21m20s).
- Local checkout was fast-forward reconciled to `main` and `origin/main` at `830a6268f3533a577b5d6a1372ac27d05281e3e7`. The untracked historic assessment corpus remains untouched and unstaged. No runtime or production configuration files changed.

## Reused evidence

Tracked sources reviewed:

- `README.md`, `AGENTS.md`, `docs/architecture/README.md`, `domain.md`, `monorepo.md`, `libraries.md`, `contracts-security.md`, `docs/development/standards.md`, `docs/roadmap/implementation.md`, and ADR registry/template.
- Component documentation/manifests for Scout, Gateway, Artifact Custody, BC04, BC05, BC13, collector engineering, acquisition application and Python libraries.
- `pyproject.toml`, `uv.lock`, `.python-version`, the two Go module manifests, Makefile, `.github/workflows/ci.yml`, six Compose files, tracked env examples, `.codex/config.toml`, `config/scout/codex-requirements.example.toml`, `.agents/skills`.

Historical local evidence inspected read-only and preserved as untracked data: R0, R0.1, R0.1b, R0.2, R2.1 and R2.2 assessment directories under `docs/architecture/assessments/rebaseline-r0/`. These local files are not canonical documentation or part of the review candidate. The R0.1 correction is especially relevant: the old 128 distinct environment names combine runtime reads, declarations, Compose/examples, CI and shell/Make references; it explicitly does not prove 128 runtime reads, requiredness, defaults or complete ownership. Broad pattern false positives had already been corrected in R0.1, so the present assessment uses direct code/config evidence and does not repeat that count.

## Inspection and validation performed

Read-only inspections included Git branch/HEAD/status/ignored/untracked/worktree state; current open PRs and ruleset; PR #39 diff, mergeability and check contexts; current CI job/step state; tracked manifests and source; environment key names only; Compose service/profile/network/volume/health/resource declarations; Make target list and engineering standards; architecture decision statuses. No secret values were emitted. No local acquisition, Compose startup, migration, database mutation, or object-store operation was run.

Before publication, run and record exact results on the staged candidate:

```text
make governance-check
make check
actionlint .github/workflows/ci.yml
git diff --cached --check
```

`make check` is justified by the required docs, lock/architecture/governance baseline; standards state it is offline and does not start Docker. `actionlint` is a workflow integrity check; this assessment does not change workflows. Documentation candidate validation consumes staged paths/content; stage only the eight R2.3.1 docs and the deliberate architecture-index link. Do not stage the broader local rebaseline corpus.

Local validation on the staged candidate completed:

- `PATH=/tmp/data-mozaic-hook-bin:$PATH make governance-check` — passed: 107 Markdown files in the candidate snapshot; ADR identity/status/index, naming and architecture checks passed.
- `PATH=/tmp/data-mozaic-hook-bin:$PATH make check` — passed: lock check, Ruff lint/format, 17 migration-name checks, docs/ADR/naming/architecture checks, Go vet/tests for both modules, and 301 Python tests (`26 skipped`). The Scout HTTP test logged a nonfatal AnyIO `ClosedResourceError` from the standalone SSE writer during cleanup; the test and suite completed successfully. No live acquisition or local infrastructure target was run. This matches the nonfatal cleanup symptom recorded during G3.
- `actionlint .github/workflows/ci.yml` — passed.
- `git diff --cached --check` — passed after whitespace normalization.

The remote baseline CI gate passed before the assessment branch was published. The assessment PR still requires all seven jobs and both ruleset contexts. This report must be amended with its PR head, merge SHA, run IDs, final `main` SHA and post-merge run before milestone closure.

## Static inventory limits

- Python direct environment reads were inspected by source; Go `os.Getenv`/`LookupEnv`, Compose interpolation, env-file references and Make `source`/variable inputs were inspected separately. A textual environment name is not automatically a runtime setting. No value extraction was used.
- Dynamic f-string key names, `os.environ.copy()`, AWS SDK credential-chain behavior, environment inherited by subprocesses, external service defaults and generated commands make a static inventory incomplete. Mark unenumerated/test-only values rather than infer them.
- Compose structures were inspected statically; no `docker compose config` was run because local interpolation may expose secret values and starting infrastructure was out of scope. Rendered topology must be validated in a controlled future change using synthetic env and redacted output.
- Python architectural fitness checks cover static imports within registered roots, not all runtime/deployment dependencies. Go module metadata and tests prove compile/test status, not full ownership correctness.
- Markdown checker does not validate external URLs, semantic claims, Mermaid, or ADR approval. Current external official references were checked as architecture sources, but URL availability remains outside local docs-check.
