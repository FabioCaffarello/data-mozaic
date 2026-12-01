# G3 PR Backlog Closure, Main Stabilization, and R2.3 Readiness

Date: 2026-12-01

Status: **Complete** for the authorized G3 integration scope

Final integrated `main`: `ded53df975d74f92990a8042043b3637f2ba4075`

## Initial reconciliation

The principal checkout began on `fix/ci-artifact-attempt-identity` at `a1bf56756b53b1d494a5a3dc45305eb786157c0c`, with the artifact identity implementation staged in the workflow, focused tests, and G2.2.2-F.4 assessment. PR #36 and PR #37 were open. The checkout also contained the untracked local corpus `docs/architecture/assessments/rebaseline-r0/`; it was preserved throughout and remains untracked. No additional worktrees existed.

The required integration order was:

```text
PR #38 artifact identity correction
  -> consolidate main
  -> PR #37 BC13 acceptance compatibility
  -> consolidate main
  -> PR #36 controlled Scrapy diagnostics
  -> consolidate main
```

The active `main-required-ci-and-pull-requests` ruleset required pull requests and the `Quality Gate` plus `Integration Security Gate` contexts, enforced strict base freshness, allowed squash, and had no bypass actors. It required zero approving reviews. Each merge below waited for all seven CI jobs, including the two required contexts.

## Integration ledger

| PR | Purpose | Head SHA validated | Merge SHA | Final verification |
|---|---|---|---|---|
| [#38](https://github.com/FabioCaffarello/data-mozaic/pull/38) | Bind release download to the upload action's artifact ID | `ebd8f1986a86ba0e326b668a6ec3e4fdf6ce3460` | `cc4017d2ee43ed683865a4bf610a80729017186c` | PR run `46545245551` and main push `46548922979`: seven jobs passed |
| [#37](https://github.com/FabioCaffarello/data-mozaic/pull/37) | Accept the BC13 malformed-response diagnostic through the integration wrapper | `76a9e2c87256f6cff6f5cbf6f9e69c4759578562` (normal merge of updated main into the PR branch) | `a4736dc178ac850541d89aab0dfa925182153a77` | PR run `46552180138` and main push `46555815475`: seven jobs passed |
| [#36](https://github.com/FabioCaffarello/data-mozaic/pull/36) | Preserve bounded Scrapy subprocess diagnostics and parse its wrapped status output | `0dc05d97094a6cb7ec66c298b100fae2d2c7d23b` | `ded53df975d74f92990a8042043b3637f2ba4075` | Run `46564444501`, attempt 2: all seven job results passed (six existing successes plus the rerun security gate); main push `46568340424`: seven jobs passed |

PR #36's branch incorporated current main through ordinary merge commits. Its original patch and prior commits were preserved; no rebase, force push, or destructive history rewrite occurred. PR #36 was squash-merged only after the exact-ID artifact evidence and all required checks passed.

## CI matrix and recovery record

The seven-job matrix verified on each final integration and on final main was:

1. `Quality Gate`
2. `BC05 MongoDB Integration Gate`
3. `BC06 Go Unit, Race, and Vulnerability Gates`
4. `Acquisition Gateway Go Format, Static Analysis, Unit, Race, and Build Gates`
5. `Controlled Acquisition Gateway Container Network Boundary`
6. `BC06 PostgreSQL/RustFS and BC05/MongoDB Interoperability`
7. `Integration Security Gate`

Relevant failed attempts remain part of the evidence:

| Run | Result and classification | Follow-up |
|---|---|---|
| `46455095909` (#37, before #38) | Name-based selection chose a previous attempt's artifact: upload attempt 2 was ID `15420702832`, while download selected attempt 1 ID `15397320225`; manifest binding failed. | #38 removed ambiguous name selection and introduced exact upload-ID handoff. |
| `46558818078` (#36, first combined validation) | M9 reached the raw v4 `media-type` negative case, but the acceptance wrapper reported `observed=None` for a valid worker failure status containing single-quoted Python values. | #36 added wrapped stdout parsing and a focused regression test. |
| `46561580683` (#36, head `22be432`) | The same M9 `media-type` case still returned `observed=None`; this disproved the first parser adjustment. | A second focused change in `0dc05d9` extracts the Python string literal for `stdout_tail` and parses the contained status JSON. Malformed JSON and text appended inside the status record remain rejected. |
| `46564444501`, attempt 1 (#36, head `0dc05d9`) | Upload finalized as ID `15446164410`, digest `d16583aedaa1945f522698385897c273214c15dd50541681a8b85f816554341b`. Immediate exact-ID download found zero artifacts. After run completion, the run artifact list contained that same ID. There was no digest or manifest mismatch; independent verification did not run in attempt 1. | One bounded rerun of the failed Integration Security Gate on the same commit. Attempt 2 passed exact-ID download and independent verification. No fallback or retry was added to production workflow behavior. |

The #36 combined M9 job passed on head `0dc05d9`, including BC13 malformed input and raw artifact media-type rejection. The sole failed job on attempt 1 was the diagnosed artifact-availability event; attempt 2 passed. The underlying immediate artifact-visibility delay remains a reliability risk and is not claimed to be fixed by the identity handoff.

## Artifact identity and integrity evidence

The workflow now passes the upload action's returned artifact ID to the download action. The pinned upload action (`actions/upload-artifact@b7c566a772e6b6bfb58ed0dc250532a479d7789f`) exposes the finalized artifact ID and archive digest; the pinned download action (`actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333`) selects by artifact ID and fails when it cannot find that ID. Missing or malformed IDs and digests fail closed; there is no name-based fallback and no retry. The change retained the existing seven jobs, triggers, permissions, job identities, immutable action pins, extraction paths, archive digest check, manifest binding, source commit/tree binding, and independent bundle verification.

| Run / source | Upload ID = download ID | ZIP SHA-256 | Manifest SHA-256 | Commit / Git tree | Independent verification |
|---|---:|---|---|---|---|
| `46545245551` / PR #38 | `15438821676` | `ad45ce222090bca3f85309a90119257c6a187438bff31b650741c1943628dd19` | `256aac317538af565b11ce9483afb162f807119a08011d2a7e4960935419c2af` | `ebd8f1986a86ba0e326b668a6ec3e4fdf6ce3460` / `0c133d615533c92d9aa07ebee1dbc7cacc191ba9` | 124 files; image `sha256:7a1ebba9bb35390a5193ab68225649355ed4b7870a1ea539f4d6e013d6fed137` |
| `46552180138` / PR #37 | `15442535044` | `7a76aed6ff57787727dff535aaaeed6d40d8d7a4869df0ca6f3311efadbe4428` | `6bd05effbcedd395bec64f4173fda689feefb44a0fcf899445e3941abbd88572` | `76a9e2c87256f6cff6f5cbf6f9e69c4759578562` / `dc2e8ebc4198dadd42dd10a8a1d43e4ad41f931b` | 124 files; image `sha256:acc07c6d6ae278ae9ba7600888dbb78d0d193a3060eccf7de22ba91c656aced6` |
| `46564444501`, attempt 2 / PR #36 | `15449242671` | `ac29bfd421bf01eb8e7fe7fd8799767efaa388bab0385f2455ff7337a33f395e` | `586df7159ae5fcef602c5594e6d8d082d7d7f2a6855a6e308326a6cc15bd1d00` | `0dc05d97094a6cb7ec66c298b100fae2d2c7d23b` / `ec252dbe319febd3371449486b264a81e801161a` | 124 files; image `sha256:e9a8a9d9203011ff81aca221bc78e571b0ccc8d015dd6105aca5549aee0e59d4` |
| `46568340424` / final main push | `15448234736` | `956331226ebbedb3ce9108cadcfb96f136707f643c86e4cf34593fc833624b6d` | `1d533bce9704f8d5f3d9233755ecc6aff90b261f960c97f25185595e01d1e645` | `ded53df975d74f92990a8042043b3637f2ba4075` / `ec252dbe319febd3371449486b264a81e801161a` | 124 files; image `sha256:e052ed9c410fa7b9a9ab1e14193cdf3706bd8f1d3dfcfa6d95992be2042a7626` |

## BC13 and Scrapy outcomes

On the consolidated source, BC13 inputs A, B, and C completed through the three-input parameterized acquisition acceptance. Input D malformed JSON was rejected with exact classification `JSON_DOCUMENT_INVALID`; the output recorded `publication_receipt: null`. The same negative-path result passed in final main CI.

The raw v4 `media-type` case rejected evidence typed `text/plain` when `application/pdf` was required, with classification `GATEWAY_EVIDENCE_INVALID` and `publication_receipt: null`. This passed after the wrapped-status parser correction. Existing Scrapy success/failure decisions, bounded stdout/stderr reporting, timeout behavior, retry behavior, and authorization behavior were retained.

The original intermittent Scrapy subprocess failure that motivated the diagnostic work remains unexplained. PR #36 improves evidence available on future failures; it does not claim to fix the underlying intermittent failure.

## Final repository and preservation state

- Local `main`, `origin/main`, and HEAD were equal at `ded53df975d74f92990a8042043b3637f2ba4075` after fast-forward reconciliation.
- Final main-push run `46568340424` completed successfully with all seven jobs.
- Local `make governance-check`, `make check`, `actionlint .github/workflows/ci.yml`, and Git whitespace checks passed. `make check` ran 301 tests with 26 skips; the Scout HTTP transport test logged a non-failing AnyIO `ClosedResourceError` during cleanup.
- The tracked working tree on main was clean. The preserved untracked local `rebaseline-r0/` corpus remains present; ignored configuration and local data were not altered.
- The existing worktree was retained; no branches were deleted. Open PR inspection returned no open PRs after the three milestone merges.
- No force push, reset, clean, rebase, branch deletion, database cleanup, or security-gate bypass was performed.

This report is committed on a separate local review branch, `docs/g3-integration-closure`, based on final main. It has not been pushed or opened as a PR; main therefore remains at the verified integration SHA above.

## Remaining risks and modernization backlog

**Known reliability risk:** GitHub's artifact service did not expose the newly finalized artifact ID to an immediate download in PR #36 attempt 1, then exposed the artifact after the run. The bounded attempt 2 verified the exact-ID handoff. Keep the failure in the record; do not add a name fallback or weaken integrity checks. The original intermittent Scrapy subprocess failure is also unresolved.

**Out-of-scope backlog:** R2.3 configuration ownership and environment contracts; Docker Compose service topology and isolation; Python and Go workspace boundaries; reproducible developer tooling and bootstrap; documentation authority, archive/migration policy, ADR lifecycle, agent instruction hierarchy, and documentation fitness functions. No R2.3 behavior was implemented here.

## R2.3 entry baseline and first architectural increment

Use final main SHA `ded53df975d74f92990a8042043b3637f2ba4075` as the entry baseline, alongside the tracked architecture index and domain model, engineering standards, accepted/relevant ADRs, and existing R0, R0.1, R0.1b, R0.2, R2.1, and R2.2 assessments. The local `rebaseline-r0/` corpus is untracked working evidence, not canonical repository documentation; reconcile its provenance and proposed status before relying on it.

**Recommended first R2.3 increment: read-only evidence and ownership reconciliation.** Inventory only the active configuration files, Compose definitions, Python/Go module metadata, Make entry points, CI commands, canonical docs, agent instructions, skills, and MCP configuration. For each, record owner, consumers, precedence/defaults where applicable, local-versus-CI/runtime boundary, and evidence. Produce a small decision-question matrix; do not change runtime behavior in this increment.

Questions requiring architectural or owner decisions before implementation include:

- Configuration ownership, precedence, defaults, validation, secret boundaries, and environment naming.
- Compose service/profile topology, host/container boundaries, health/startup dependencies, networks, volumes, resource limits, and test isolation.
- Python workspace and Go module/`go.work` responsibilities, shared dependency ownership, and cross-language entry points.
- Makefile scope, shell and Python executable portability, reproducible bootstrap, and local-versus-CI command ownership.
- Canonical documentation authority, archive/migration policy, ADR status lifecycle, `AGENTS.md` hierarchy, skill/MCP ownership, and documentation checks.

Any new architecture decisions require owner review. A Proposed ADR must not become Accepted without explicit human approval. Do not create a Rust CLI, a Go workspace, new shared libraries, new services, or a Compose redesign before the evidence and decisions justify bounded implementation increments.
