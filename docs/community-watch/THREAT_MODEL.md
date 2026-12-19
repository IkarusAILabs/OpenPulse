# Community Watch: threat model

**Status: Phase 1 controls implemented (decision 26, 2026-12-19); see `IMPLEMENTATION_STATUS.md`.** It covers the Community Watch layer. The engine's own threat model and controls (bounded I/O, untrusted-text handling, gate bypass routes) are in `docs/ARCHITECTURE_REVIEW.md` and `docs/TRUST_POLICY.md`, and are reused, not repeated.

## Assets

1. **Maintainers' trust** in OpenPulse and Ikarus AI Labs. This is the main asset; it is lost by one wrong or unwanted report.
2. Correctness of findings and of their evidence.
3. The GitHub token(s) used.
4. Unpublished findings about third parties (may include not-yet-public weaknesses).
5. Availability of OpenPulse for its existing users.

## Threats and controls

| # | Threat | Control | Phase |
|---|---|---|---|
| T1 | **Malicious repository content**: oversized or crafted manifests and lockfiles | Existing reader bounds (`core/bounded_io.py`, `MAX_FILES`, per-file and total byte caps, `yaml.safe_load`, no TOML or YAML code execution). Nothing from a target is executed: no install, no build, no scripts | 1 (existing) |
| T2 | **Prompt injection** through README, issue text or metadata | No model is in the decision path (roadmap principle). Issue and PR text read by the existing-report check is only *matched* against identifiers and never rendered into commands. In the review report it is quoted as data, length-capped and escaped | 1 |
| T3 | **Package scripts** (npm `postinstall`, `setup.py`) | Never run: OpenPulse reads lockfiles and manifests as data. Phase 4's PR preparation would need a sandbox and is a separate decision | 1 |
| T4 | **Untrusted API responses** (GitHub, OSV, NVD, endoflife.date) | Existing collector validation and error records. A malformed answer is an error, never a finding | 1 (existing) |
| T5 | **SSRF / unsafe URLs** | Only fixed API hosts are contacted. URLs from a target (e.g. a lockfile `resolved` URL) are parsed and compared, never fetched | 1 |
| T6 | **Token compromise / excess permission** | Phase 1 token: a fine-grained token, public repositories, read-only, no organisation scope. Phase 2 publication is by a person in the browser; no write token exists in the system. Tokens come from a file or the environment, never the candidate file or the store | 1–2 |
| T7 | **Rate-limit abuse / API ToS** | Paced requests, rate-limit headers honoured, a request budget per run, no anonymous scraping. Search is the scarce resource (30/min) | 1 |
| T8 | **Duplicate or unwanted reports** | Fingerprint plus the existing-report check. Unknown means `insufficient_evidence`, never `new`. Human approval, manual publication, and a per-repository contact limit (`REPORTING_POLICY.md`) | 1–2 |
| T9 | **Incorrect security reports** | Only findings with the "ready for review" label (`ARCHITECTURE.md` §4) can be drafted. A reviewer checks every claim against its cited source. Each draft states its limits. Retractions are public and prompt | 2 |
| T10 | **Premature disclosure** of a not-yet-public weakness | Community Watch reports only facts that are already public: published advisories, published lifecycle dates. Anything suggesting an *undisclosed* issue in the target's own code is out of scope and goes, if at all, through the project's `SECURITY.md` or private vulnerability reporting | 2 |
| T11 | **Data integrity** of the store | Per-run files with content hashes, written atomically. The existing hash-chained store pattern (`core/observations/store.py`) can be reused if history matters | 1 |
| T12 | **Privacy** of third parties | Public repositories only. No raw file contents stored. No personal data beyond public GitHub logins in issue references. The store is private and git-ignored. Per-project findings are never published in aggregate reports (`REPORTING_POLICY.md`) | 1 |
| T13 | **Resource exhaustion** | Per-run repository and request budgets. Each repository is processed in isolation; one huge repository records PARTIAL coverage instead of stalling the batch | 1 |
| T14 | **Supply chain of Community Watch itself** | No new runtime dependency in Phase 1. Locks and CI checks are unchanged (`requirements.lock`, `pip-audit`, CodeQL) | 1 |
| T15 | **Impact on existing users** | Separate package and subcommand. No change to existing commands, defaults, exit codes, contracts or the frozen evaluation (`ARCHITECTURE.md` §6) | 1 |

## Residual risks

- A correct finding can still be unwelcome. Only the reporting policy and the reviewer's judgement address that.
- GitHub search is incomplete (indexing delay, result caps), so "no existing report found" is a weaker statement than "not reported". Drafts say so.
