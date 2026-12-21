# Community Watch: implementation status

Status words: **Implemented**, **Partial**, **Planned**, **Experimental**, **Not supported**.

**As of 2026-12-20:** decision 26 approved Phase 1. Its code is in `community_watch/` with offline tests in `tests/test_community_watch.py`. It has **not yet been run against a real pilot list**: no candidate list has been chosen, and no finding about any third-party repository exists. The reused engine capabilities are listed with their verified status in `ASSESSMENT.md` §2.

| Item | Status | Where |
|---|---|---|
| Assessment and design documents | Implemented | this folder |
| CW1 candidate list: format, validation, fictional example | Implemented | `community_watch/candidates.py`, `candidates.example.yaml`, `DISCOVERY.md` |
| CW1 the real pilot list (about 20 repositories) | Planned: a reviewer chooses it (CW-D14) | |
| CW2 batch assessment (`openpulse community-watch assess`): eligibility, inventory, discovery, verdicts, per-repository isolation | Implemented | `community_watch/assess.py`, `community_watch/cli.py` |
| CW3 finding records, fingerprint, store, idempotent re-runs, `already_fixed` on re-assessment | Implemented | `community_watch/records.py`, `community_watch/store.py` |
| CW4 existing-report check (issues, pull requests, Dependabot and Renovate, published repository advisories) | Implemented | `community_watch/existing.py` |
| CW5 review label and private review report (`openpulse community-watch review`) | Implemented | `community_watch/records.py`, `community_watch/review.py`, `RISK_METHODOLOGY.md` |
| CW6 offline tests: each result class, false-positive cases, end-to-end batch, idempotency, "no write call", hostile text | Implemented | `tests/test_community_watch.py` |
| CW7 docs: `DISCOVERY.md`, `RISK_METHODOLOGY.md`, `OPERATIONS.md` | Implemented | this folder |
| GET-only GitHub client, rate-limit stop, search pacing, write-scope warning | Implemented | `community_watch/github.py` |
| Per-run request budget (THREAT_MODEL T7, T13) | Implemented: `--max-requests` (default 1000) for Community Watch's own GitHub client, with `--max-repositories`, the engine's file and target caps, and a hard stop at GitHub's rate limit. The engine's inventory and discovery reads are bounded by those caps, not counted in the budget | `community_watch/github.py`, `OPERATIONS.md` |
| Content hashes on stored runs (THREAT_MODEL T11) | Implemented: atomic writes under a lock, one file per run with a JCS SHA-256 content hash, the same hash in the index, verified when a run is loaded. Not keyed: it does not resist someone who can rewrite the whole store | `community_watch/store.py`, `OPERATIONS.md` |
| Lifecycle findings per dependency from endoflife.date | Not supported in `assess`: lifecycle facts come from events (`discover`, `--event`) (`RISK_METHODOLOGY.md`, Known limits) | |
| Report drafts and approval records | Planned (Phase 2, not approved) | |
| Remediation tracking beyond `already_fixed` | Planned (Phase 3, not approved) | |
| Aggregate programme reporting | Planned (Phase 4, not approved) | |
| Search-based discovery | Not supported (deferred; `ROADMAP.md`) | |
| Automatic publication | Not supported | |
| Remediation PRs, running target tests | Not supported | |
| Dashboard or hosted service | Not supported (decision 21) | |
| Reachability or exploitability analysis | Not supported | |
| Direct vs transitive, production vs development for every format | Not supported (lockfile readers flatten entries; `ASSESSMENT.md` §2) | |
