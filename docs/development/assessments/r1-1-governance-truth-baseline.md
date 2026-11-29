# R1.1 — Governance truth baseline implementation report

**Change inventory prepared before implementation.**

## Scope and starting evidence

Initial HEAD was `aa54420504c5edaf682838dd0e0bd243bfbbfb5f` on `main`, subject `feat(acquisition): establish sustainable operational acquisition baseline (#31)`, dated 2026-11-28. Tracked files were clean; no staged/unstaged changes. One principal worktree was registered. The existing untracked R0–R0.2 assessment tree and 50 ignored entries were present and preserved. Created branch `refactor/governance-truth-baseline` without changing the checkout contents.

Evidence review: R0.2 recommends R1.1 as a documentation-only governance baseline. Git HEAD is the PR #31 commit and its diff includes current acquisition application, Gateway, custody, live worker, operations and M9 evidence files. The checked-in M9 assessment is a pre-merge snapshot and explicitly says final remote validation was pending at its snapshot. This report will state integration and snapshot provenance separately; it will not infer a current CI run or production readiness.

## Change inventory

| File | Current problem / evidence | Proposed correction | Scope / compatibility | Required validation |
|---|---|---|---|---|
| `README.md` | Opening describes an earlier Scout-only/local-adapter state and sends readers to a dated repository baseline and stale roadmap as if they were current. HEAD includes integrated M9 acquisition work. | Make README a concise entrypoint to current architecture, implementation posture, development checks, operations, ADRs and historical/rebaseline evidence. State controlled integration and production limitations. | Navigation/status prose only; keep documented demo and commands only if still valid; no code/contract change. | Local Markdown link checker; compare claims with current HEAD, ADR index and M9 evidence. |
| `AGENTS.md` | Transient M9 feature-branch exception says review/integration are pending, contradicting HEAD PR #31. Some Git flow is duplicated. | Remove temporary milestone/branch state; retain durable ownership, security, contract, human ADR approval, testing, Git/worktree and deterministic execution rules. Link to architecture authority. | Agent instruction text only; does not alter security or Git permissions. | Check all links; scan for volatile branch/milestone text; review retained rules. |
| `docs/architecture/README.md` | Long chronological index begins with a status paragraph focused on Scout S1/M8; authority and where-to-find-current facts are implicit. | Add compact current posture, source-of-truth hierarchy and category navigation; preserve dated links and Proposed ADR status. Clarify no R1.1/R0.2 recommendation auto-accepts ADRs. | Additive navigation/policy; existing index remains canonical entrypoint; no bulk move. | Local link checker; verify each linked category/path exists; inspect ADR index status. |
| `docs/roadmap/implementation.md` | Header is dated Nov 26; “current” Codex/M3/BC06 and next multi-bot sections are now historical; M9 is described as still in progress despite PR #31 at HEAD. | Update snapshot/status top; relabel completed increments; convert stale branch-state paragraphs into clearly dated historical snapshots; record M9 integration with explicit pre-merge report limitation. | Preserve technical history and assessments; only status, headings, chronology and links change. No roadmap initiative implementation. | Compare merge/history and actual component paths; local Markdown links; scan current-tense status and branch claims. |
| `docs/development/standards.md` | Refers to a temporary Authorized Live Acquisition Foundation worktree exception and makes current consolidation state time-sensitive. | Replace exception with durable sequential checkout/worktree preservation rules and link to root guidance; no current milestone state. | Contribution-process prose only; preserve PR/review, toolchain and test guidance. | Local Markdown links; check against root AGENTS policy. |
| `docs/development/assessments/r1-1-governance-truth-baseline.md` | No implementation report exists for this increment. | Record inventory, source-of-truth rules, validation, preserved history and deferred backlog as implementation evidence, not a competing architecture source. | New dated assessment only. | Ensure every report statement corresponds to changed paths and executed validation. |

Not in scope: old dated assessments, Proposed ADR bodies/statuses, skills without stale branch references, dated deployment-host observations, operational command semantics, code/contracts/config/CI/Compose, archive/moves, new metadata tooling, and the Rust CLI. Existing operational guides remain owner instructions; dated status in an assessment remains evidence for that date.

## Documentation authority to establish

- Current behavior is evidenced by current code, configuration, contract consumers and tests; successful execution requires a run record or explicit dated assessment.
- Architecture index and owner-maintained architecture/component docs describe responsibility and current topology; they link to evidence instead of repeating it.
- ADRs express decisions: repository currently lists all 34 as Proposed. Only human-reviewed status is approval; merge or assessment does not promote an ADR.
- Contract schemas are normative only at their explicit owner/version/lifecycle; `draft` and implementation-internal schemas are not promoted by navigation text.
- Operations guides describe operator procedure and side effects; verify against current executable command before running.
- Dated assessments/implementation reports remain immutable historical evidence. Newer summaries may supersede current-status claims but do not rewrite the historical result.
- RFCs propose unresolved design options; R0.2 records the future Scrapy/DSL RFC as planned, not published. No empty RFC directory will be added.
- Temporary and ignored local files are not canonical documentation or source of truth.

## Validation plan and current outcome

- Inspect `docs-check` implementation before execution: it runs `tooling/check_docs.py`, which reads Markdown and checks local links/fenced code; no filesystem writes, external requests, containers or data-store access are defined. The checker can be run directly with Python to avoid `uv run` environment synchronization.
- Run the local link/fence checker after edits and a scoped accuracy scan for stale current-state language.
- Check ADR index still records all ADRs as Proposed; no ADR files or status changed.
- Hash-compare all pre-existing R0–R0.2 assessment files after implementation.
- Confirm only the six listed paths changed/added and tracked code, contracts, CI, config and Compose remain unchanged.
- No infrastructure-dependent tests are required for this documentation-only increment.

## Final result

### Implemented corrections

- Root README now routes contributors to the current architecture, domain, contracts, development standards, ADR register, operations and historical assessments. It describes M9 as integrated through PR #31 while retaining the controlled-scope and production-readiness limits.
- Root `AGENTS.md` no longer records the transient M9 feature branch exception. It retains durable ownership, authorization, contract, deterministic execution, Git/worktree safety and verification instructions.
- The architecture index states document authority and lifecycle boundaries, provides concise navigation, records current controlled acquisition status and preserves its existing historical index.
- The implementation roadmap identifies its current navigation snapshot and corrects M3, BC06, BC04, M7 and M9 status language. The BC04 pre-merge description remains explicitly historical. The M9 assessment remains unchanged and is identified as a pre-merge evidence snapshot.
- Development standards now describe durable checkout/worktree preservation rules without a milestone-specific exception.

### Validation results

- `python3 tooling/check_docs.py` initially passed locally while seeing 138 Markdown files, including the pre-existing untracked R0–R0.2 tree. A clean tracked snapshot exposed links to that local-only tree in README, the architecture index and roadmap. Those links are removed; the audit tree remains preserved and unstaged. Revalidation passes locally on 138 Markdown files and in a `git archive` snapshot with the current documentation changes overlaid on 92 tracked Markdown files.
- `git diff --check` — **PASS**.
- `shasum -a 256 -c /tmp/r11-prior-assessment-sha.txt` — **PASS**; all 72 entries captured from the pre-existing R0–R0.2 assessment tree matched after the edits.
- ADR index inspection — **PASS**; all 34 listed ADRs remain `Proposed`; no ADR status or body was changed.
- Scoped stale-state scan — **PASS** for the reviewed root guidance and current roadmap statements. Remaining references to historical branches appear only in clearly labeled implementation snapshots.
- The local commit hook's repository `make check` and Conventional Commit header check both passed. The first PR CI run on `539c69ffcec53e8755c9242024960429785fb40d` reported Quality Gate and Integration Security Gate failures; the former is consistent with tracked-snapshot links to untracked assessments and is corrected in this delivery. The latter failed at BC04 protected Scrapy execution Linux E2E and is outside this documentation scope; record its completed log and rerun result before deciding integration.
- No application source, test, contract, CI, configuration, Makefile, Compose, skill or prior assessment file was modified. The existing untracked assessment tree and ignored local files were preserved.
- No application tests were run separately for the documentation changes. Repository tests run by the local commit hook passed; CI failures/passes are tracked against their exact PR heads.

### Deferred governance backlog

1. **R1.2 — documentation lifecycle checks:** propose lightweight validation for canonical navigation, document status metadata if adopted, broken references and ADR lifecycle consistency. First agree on the minimum metadata format; do not create a general documentation framework.
2. **Scoped agent guidance:** review `.agents/skills` and MCP instructions for future ownership and navigation improvements. No broad hierarchy redesign was needed for R1.1.
3. **Historical disposition:** retain dated assessments as immutable evidence; decide document-by-document whether an explicitly superseded notice or archive disposition is useful. No bulk archive or historical rewrite is authorized here.
4. **Architecture RFC and contracts:** the next Scrapy/DSL RFC and contract compatibility work remain separate planning items; this navigation change neither resolves CapturePlaybook v3 nor changes runtime compatibility.

### Final Git snapshot

The increment was initially committed as `539c69ffcec53e8755c9242024960429785fb40d` and published in PR #32. This report was corrected after the PR's tracked checkout exposed links that had only resolved from the local untracked audit tree. The follow-up correction remains within the same six documentation paths. The original R0–R0.2 assessment tree and ignored developer state remain preserved; no runtime or infrastructure change was performed. Record the final correction commit, PR head, remote checks, formal review and integration outcome after the PR is unblocked.
