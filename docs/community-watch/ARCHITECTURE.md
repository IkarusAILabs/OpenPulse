# Community Watch: architecture

**Status: Phase 1 approved (decision 26, 2026-12-19) and implemented in `community_watch/`; what exists is listed in `IMPLEMENTATION_STATUS.md`.** It builds on `ASSESSMENT.md`, which records what the engine already had.

## 1. Principle: an orchestration layer, not a second scanner

Community Watch adds no dependency reader, advisory matcher or verdict logic. It runs OpenPulse's existing pipeline against a list of repositories and keeps one record per (repository, finding) across runs. Everything that decides *whether* a dependency is affected stays in the existing engine and its tests.

```mermaid
flowchart LR
    subgraph new["Community Watch (new, read-only in Phase 1)"]
        C[Candidate list<br/>community-watch/candidates.yaml] --> A[Assess batch]
        A --> F[Finding records<br/>fingerprint + state]
        F --> K[Existing-report check<br/>target issues, PRs, advisories]
        K --> R[Review report<br/>internal, private]
    end
    subgraph existing["Existing OpenPulse engine (unchanged)"]
        G[github_reader<br/>inventory at a pinned commit] --> D[discover<br/>OSV bundles, repository events]
        D --> X[check<br/>verdicts, coverage, evidence contract]
        X --> L[detection ledger<br/>durable fact identity]
    end
    A -- "for each repository" --> G
    X -- "verdicts + contract" --> F
    L -- "fact identity" --> F
    R -. "Phase 2: draft, human approval, manual publication" .-> P[Maintainer]
```

## 2. Modules: the proposal's nine against what is needed

| Proposed module | Decision | Where it lives |
|---|---|---|
| Project Discovery Engine | **Deferred.** Phase 1 uses a curated, version-controlled list (`ASSESSMENT.md` §4.2). A search-based *suggester* may come later and only proposes candidates | Later: `community_watch/discovery.py` |
| Repository Eligibility Evaluator | **Folded into the candidate list.** Checks that need no judgement are run at assessment time and recorded: public, not archived or disabled, has dependency files OpenPulse reads, and inspection coverage | `community_watch/assess.py` |
| Dependency Assessment Orchestrator | **New, thin.** It calls `github_reader` → `discover` → `check` per repository, the same path as `check --github-repo` with `--raw-bundle-dir` | `community_watch/assess.py` |
| Risk Verification Engine | **Existing.** The verdict model, completeness, freshness and the evidence contract. Community Watch only *maps* the existing result into a review label (§4) | `core/risk/check.py` (unchanged) |
| Existing Issue and Advisory Detector | **New.** It searches the target's issues, PRs and published advisories for the finding's identifiers | `community_watch/existing.py` |
| Finding Prioritisation Engine | **Folded into the review label and the report's sort order** (§4). No separate scoring model | `community_watch/review.py` |
| Maintainer Engagement Manager | **Phase 2, drafts and approval records only.** No API write path | Later |
| Remediation Tracking Engine | **Phase 3.** Re-assessment compares the current dependency state with the recorded finding | Later |
| Community Watch Reporting Engine | **Phase 4, through the existing report generator**, aggregate only | Later |

Package placement: a new top-level `community_watch/` package that depends on `core/` and never the other way round. That way no existing command, contract or default changes, and the package can be removed without touching the engine.

## 3. Data model (Phase 1)

A **finding record** is one dependency fact in one repository:

| Field | Source |
|---|---|
| `repository`, `commit` | the assessment run (pinned commit from `github_reader`) |
| `ecosystem`, `package`, `version` | the inventory |
| `fact_kind` and `fact_id` | the detection ledger's durable fact identity: a lifecycle event for a release cycle, an advisory id (OSV/GHSA/CVE), or a registry or repository change |
| `verdict`, `completeness`, `freshness` | `check` |
| `evidence` | the contract's `evidence_refs` (source, URL, `fetched_at`) and its content hash |
| `coverage` | the repository inspection's COMPLETE / PARTIAL and its reasons |
| `existing` | the existing-report check's result (§5) |
| `review_label` | §4 |
| `state` | `detected` in Phase 1 (later states in `ROADMAP.md`) |

**Fingerprint** = SHA-256 of the canonical JSON (the project's JCS, `core/jcs.py`) of `repository`, `ecosystem`, normalised `package`, `fact_kind` and `fact_id`. The **version and the commit are not in the fingerprint**. So the same advisory in the same package keeps one identity when the project bumps to another still-affected version, and a re-run is idempotent. The version is recorded in the record and compared on re-assessment: "still affected", "now fixed".

**Storage:** one JSON file per run under a private, git-ignored store directory chosen by the operator. Raw third-party file contents are never stored; only the derived inventory and citations are. No database is added.

## 4. Severity, exposure, confidence and priority

These four stay separate fields. None of them is a new scoring model.

- **Severity:** what the source says (the advisory's severity, KEV membership, or "end of life reached"). Copied with its source, never recomputed.
- **Exposure:** only what is verifiable (`ASSESSMENT.md` §4.5): the exact version pinned in a lockfile on the default branch, and a runtime scope where the format records one. Anything else is `not_established`. Reachability is never claimed.
- **Review label** (the proposal's "confidence"), *derived* from the existing model:
  - **ready for review:** the verdict is `AFFECTS_VERSION` (or an effective end of life or support end) with an exact version, COMPLETE coverage for that file and a fresh source;
  - **needs verification:** `RELATED`, envelope-only scope, PARTIAL coverage, stale evidence, or conflicting sources;
  - **internal only:** unknown, insufficient evidence, or a fact OpenPulse never reports as a risk on its own (archived, deprecated without a successor).
- **Priority** (sort order in the review report): first the review label, then the finding class (lifecycle and upstream change before CVEs the project shows signs of knowing, `ASSESSMENT.md` §4.3), then severity.

## 5. Existing-report check

For each finding, the check searches the target repository, read-only:

1. **Issues and PRs**, open and closed: GitHub search (`repo:o/r is:issue` and `is:pr`) for the advisory id(s) and aliases (CVE, GHSA, OSV), and for the package name with the release line. Dependabot and Renovate PRs are recognised by author and branch prefix (`dependabot/`, `renovate/`).
2. **Repository security advisories** published by the project (`GET /repos/{o}/{r}/security-advisories`, public ones only).
3. **The current dependency state**: a closed issue is never taken as a fix. The current default-branch version is compared with the advisory's fixed version.

Result classes: `already_reported`, `remediation_in_progress` (an open PR bumps the package), `already_fixed` (current state), `reported_unresolved` (closed issue, still affected), `new`, `insufficient_evidence` (search failed or rate-limited; never read as `new`).

Matching is on structured identifiers first. Text matching on the package name only *adds* candidates for the reviewer to look at; it never decides `new`.

## 6. Failure handling and isolation

- Each repository is assessed independently. One failure records its error and the batch continues, the same way the collectors already record errors.
- Search or API failure gives `insufficient_evidence`, never `new`, so an outage cannot produce a duplicate report.
- Rate-limit headers are honoured (stop and record, no hot retry). Phase 1 uses a token with no write scopes.
- Phase 1 changes no existing command, default, exit code, contract version or frozen evaluation file. The package is importable only by its own CLI subcommand.

## 7. Interfaces (Phase 1)

```
openpulse community-watch assess --candidates FILE --store DIR [--github-token-file F] [--event FILE ...] [--max-repositories N] [--max-requests N]
openpulse community-watch review --store DIR --out REVIEW.md [--run ID]
```

`assess` reads the candidate file, runs the batch and writes finding records. Tests replace the networked engine steps and the GitHub transport with recorded answers (`community_watch.assess.Engine`, `httpx.MockTransport`); there is no offline-bundle option, because `check --raw-bundle-dir` already covers offline checking of one repository. `review` renders the private review report, one row per finding with its evidence, existing-report result and review label. Neither command writes to GitHub.
