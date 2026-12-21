# Community Watch: roadmap

**Status, 2026-12-19: Phase 1 approved (decision 26) and implemented, not yet run against a pilot list. Phases 2–4 are not approved.** Each phase starts only after the owner approves it. Phase 1 is decision 26; later phases get their own decision, based on the previous phase's measured results.

Status words: APPROVED, PROPOSED, NEXT, LATER, DEFERRED.

## Prerequisites (before any maintainer is contacted)

- **A1:** `ikarus-openpulse` on PyPI, so a maintainer can reproduce a finding with one install command (decision 7).
- **A7:** correct the December 2026 reports. OpenPulse should not contact maintainers while its own published reports carry a known error.

Phase 1 is read-only and needs neither; Phase 2 needs both.

## Phase 0: assessment and design (this document set)

DONE as a proposal on 2026-12-19: `ASSESSMENT.md`, `ARCHITECTURE.md`, `THREAT_MODEL.md`, `DECISIONS.md`, `REPORTING_POLICY.md`, `IMPLEMENTATION_STATUS.md`. **Exit:** decision 26 taken.

## Phase 1: read-only pilot (APPROVED 2026-12-19; code in place, pilot run pending)

Scope:

| # | Item | Notes |
|---|---|---|
| CW1 | Candidate list format and loader (`community-watch/candidates.yaml`, schema-validated). Each entry has repository, why it was added, who added it, the date and a category | About 20 AI-native repositories (agent frameworks, MCP servers, AI coding tools) picked by a reviewer. Stars are not a criterion |
| CW2 | `community-watch assess`: batch assessment through the existing engine (`github_reader` → `discover` → `check`). Run-time eligibility checks (public, not archived, has readable dependency files, coverage) | No new matching logic |
| CW3 | Finding records and the fingerprint (`ARCHITECTURE.md` §3). Idempotent re-runs | Reuses the detection ledger's fact identity and `core/jcs.py` |
| CW4 | Existing-report check: issues, PRs (Dependabot and Renovate recognised), public repository advisories, and the current dependency state | `insufficient_evidence` on any failure |
| CW5 | Review label and the private review report (`community-watch review`) | Derived from the existing verdict model |
| CW6 | Tests: fixtures for each result class, false-positive cases, an offline end-to-end run, idempotency, and "no write call" | Uses recorded API answers, no network in CI |
| CW7 | Docs: `DISCOVERY.md` (candidate list), `RISK_METHODOLOGY.md` (the label, as a mapping onto `docs/METHODOLOGY.md`), `OPERATIONS.md` (token, store, budgets) | Written with the code, not before |

**Exit:** a review report for the pilot list. For each "ready for review" finding, a reviewer records whether it would be worth reporting and why. The pilot's useful-finding rate and false-positive rate decide Phase 2.

## Phase 2: drafts and human approval (LATER; needs A1, A7 and its own decision)

Report drafts from the template in `REPORTING_POLICY.md`, an approval record (who, when, what was edited), and publication **by a person from their own account in the browser**. Community Watch records the URL the reviewer gives it. No write token.

## Phase 3: remediation tracking (LATER)

Scheduled re-assessment of reported repositories, state transitions (the states below), and "resolved" decided from the current dependency state, never from issue closure.

States: `detected`, `under_verification`, `awaiting_review`, `approved`, `reported`, `acknowledged`, `remediation_in_progress`, `resolved`, `rejected`, `false_positive`, `no_response`, `unable_to_verify`.

## Phase 4: aggregate reporting (LATER)

Programme metrics (`REPORTING_POLICY.md` §5) in the existing report generator, aggregate only.

## Deferred (not planned)

- **Search-based discovery engine:** revisit with Phase 1 data. If built, it only suggests candidates.
- **Remediation PR preparation, compatibility analysis and running target tests:** needs a sandbox, has a large attack surface, and is closer to a service than to evidence. Not planned.
- **Automatic publication of any kind:** not planned.
- **Dashboard or hosted service:** held by decision 21.
