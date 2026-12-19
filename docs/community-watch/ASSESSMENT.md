# Community Watch: repository assessment

**Status: written 2026-12-19 as the proposal; decision 26 approved Phase 1 the same day, and the owner chose to start it before A1 (Phase 1 is read-only). The capability table below is the engine before Community Watch; what Community Watch added is in `IMPLEMENTATION_STATUS.md`.** Every status below was checked against the source on `main` (commit `124456a`, 2026-12-19), not against the documentation.

Status words: **Implemented** (code and tests on `main`), **Partial** (some of the capability exists), **Missing**, **Not supported** (deliberately out of scope).

## 1. What Community Watch asks for

The proposal has six steps:

1. Find emerging open-source projects, AI-native ones first.
2. Assess their dependencies.
3. Verify the findings.
4. Check whether each project already knows about a finding.
5. Report to maintainers after human review.
6. Track remediation and publish aggregate results.

## 2. Capability matrix

| Capability | Status on `main` | Where | Gap | Priority |
|---|---|---|---|---|
| **Project discovery** (find candidate repositories) | **Missing.** `core/discovery.py` is *inventory-driven* discovery: it finds the upstream repositories that a project's dependencies name. It does not find projects to assess. The only GitHub search call is in a benchmark recorder (`benchmarks/record_young_set.py`, `search/repositories`, sorted by stars) | — | A candidate source: a search query or a hand-curated list, eligibility rules and a registry of candidates | P0, but see §4.2: start with a curated list |
| **Dependency inventory** of a third-party repository | **Implemented.** `check --github-repo owner/repo` reads a repository at a pinned commit through `core/github_reader.py`. Manifests, eight lockfile formats, SBOMs and image lists are read, with stated inspection coverage (COMPLETE / PARTIAL, `core/coverage.py`). It has limits (`MAX_FILES` 200, 50 MB) and token handling (`get_github_token`: CLI arg > token file > `GITHUB_TOKEN` > `GH_TOKEN`) | `core/github_reader.py`, `core/lockfile_reader.py`, `core/manifest_reader.py`, `core/sbom_reader.py` | Direct vs transitive and production vs development are **not** distinguished: the lockfile readers flatten every entry, and Pipfile `develop` and Composer `packages-dev` are merged with production. Only pyproject optional groups and Maven `scope` are read. This is the main gap for "project exposure" | P0 |
| **Vulnerability intelligence** | **Implemented** for OSV, which includes GitHub Security Advisories for the ecosystems OSV indexes. `core/discovery.py` `osv_packages` + `discover` build OSV bundles for an inventory's packages, and `check --raw-bundle-dir` applies them per exact version. NVD (`collectors/nvd`, paced to the rate limit), MITRE CVE (`collectors/cve`) and CISA KEV (`collectors/kev`) enrich by CVE | `collectors/osv`, `collectors/nvd`, `collectors/cve`, `collectors/kev`, `core/discovery.py` | No separate GHSA integration is needed: OSV carries GHSA records. No exploit-availability source beyond KEV | P0 (reuse) |
| **Lifecycle intelligence** | **Implemented**, with more than one source: endoflife.date (now with the corrected `support` reading, #409), registry deprecation (`core/registry_deprecation.py`), repository archival and moves (`core/observations/repository.py`, `core/repository_moved.py`), licence changes (`core/release_license.py`), and curated, evidence-gated events | as named | Release lines that endoflife.date does not catalogue have no lifecycle source except deprecation and archival | P0 (reuse) |
| **Trust checks** (pre-install) | **Implemented** (track T): malicious-package records, registry existence, provenance, repository linkage, dependency confusion, lookalike names, reputation indicators | `core/malicious.py` and the other track T modules | None for Community Watch | P1 (reuse) |
| **Risk verification** | **Implemented** as OpenPulse's verdict model. Each finding has an applicability verdict (`AFFECTS_VERSION`, `RELATED`, not affected, unknown) with scope typing, a completeness basis and freshness. The evidence contract (JSON Schema, JCS content hash) cites sources. The insufficient-evidence outcome (v0.23.0) covers "could not establish" | `core/risk/check.py`, `core/evidence_contract.py`, `core/verdict_meaning.py`, `core/policy_outcome.py` | No *reachability* or *usage* evidence. A per-finding confidence label for review exists only implicitly (in the verdict and completeness); see `ARCHITECTURE.md` §4 | P0 (reuse + a thin mapping) |
| **Seen-before / repeat suppression** | **Implemented** for OpenPulse's *own* runs. The detection ledger (`core/detections`, `core/new_detections.py`) records each durable fact's identity (lifecycle event for a cycle, a CVE, a registry or repository change) and returns only what is new | `core/new_detections.py`, `core/detections/` | Its identity is per fact, not per (target repository, fact) | P0 (extend) |
| **Issue deduplication against the target's own issues and PRs** | **Missing.** `core/new_delivery.py` finds and updates *one* OpenPulse-owned issue in the user's own repository, by fixed title and body marker, trusting only issues the repository or its bot opened. Nothing searches a third party's issues, PRs or advisories | `core/new_delivery.py` (pattern to reuse) | Search of target issues and PRs (including Dependabot and Renovate PRs), with a structured match on package, version and advisory id | P0 |
| **Maintainer engagement** | **Missing** for third parties, deliberately: nothing writes to a repository OpenPulse does not run in | — | Draft generation, a human approval record and a reporting policy. Publication stays manual (§4.4) | P1 (drafts only) |
| **Remediation tracking** | **Partial building blocks.** Scheduled watch (v0.21.0, `docs/SCHEDULED_CHECKS.md`) re-runs checks, and the ledger tells new from known | — | Per-finding states across re-assessments of a third party, and a "resolved by current dependency state" check | P2 |
| **Community reporting** | **Partial.** The monthly intelligence and lifecycle reports (`reports/`, `openpulse report`, `lifecycle-report`) cover OpenPulse's catalog, not assessed third parties | `reports/` | Aggregate-only programme metrics, following the publication rules in `REPORTING_POLICY.md` | P3 |
| **Dashboards / hosted service** | **Not supported.** Held until a design partner asks (decision 21) | — | — | Out of scope |
| **AI in the decision path** | **Not supported** (roadmap principle: no AI in the decision path) | — | — | Out of scope |

## 3. Answers to the assessment questions

1. **Reuse directly:** the repository reader, the eight lockfile readers, the OSV/NVD/CVE/KEV collectors, the endoflife.date collector, the registry and repository observations, the verdict model, the evidence contract, the insufficient-evidence outcome, the detection ledger and the untrusted-text handling. Community Watch needs no second scanner.
2. **Needs modification:** the ledger's identity (add the target repository), and possibly an explicit `dev` flag in the lockfile readers (a reader change, so it goes through the usual reader review).
3. **Missing:** candidate registry and eligibility, existing-report detection on third parties, a review queue with approval records, report drafts, per-target re-assessment states and programme metrics.
4. **Duplicates in the proposal:**
   - "Vulnerability intelligence", "risk verification", "multi-source evidence" and "source provenance" already exist.
   - A new High/Medium/Low *confidence* scale would sit beside the verdict and completeness model and could disagree with it. It should be derived from that model, not added as a second judgement.
   - A separate GHSA integration duplicates OSV.
   - A "Community Watch reporting engine" duplicates the report generator.
   - A dashboard is held (decision 21).
5. **Architectural risks:** see `THREAT_MODEL.md` and `ARCHITECTURE.md` §6. The largest is not technical: one wrong public report to a maintainer costs more reputation than ten right ones earn.
6. **External services:**
   - Nothing new for Phase 1. It uses GitHub REST (repository contents, issue search), OSV, NVD (optional key) and endoflife.date.
   - A GitHub token for the reading component.
   - A separate, human-held account for any later publication.
7. **GitHub rate limits:**
   - REST allows 5,000 requests per hour with a token, and 60 without one.
   - Search allows 30 requests per minute, and a query returns at most 1,000 results.
   - One repository assessment costs one repository read, one tree read and one contents read per dependency file. A pilot of 20 repositories is a few hundred requests.
   - Issue search costs about one request per (repository, finding).
   - Both fit easily in one token's budget. Discovery by search is the only part that needs pacing.
8. **Security and privacy:**
   - Repository content is untrusted (file contents, names, README text). The readers already bound sizes and never execute anything.
   - Third parties never asked to be assessed. Keep raw contents out of storage: store only derived inventories, hashes and citations. Keep findings private until published under the reporting policy. See `THREAT_MODEL.md`.
9. **Operational cost:** compute is negligible (minutes per run on a free GitHub Actions runner). The real cost is **reviewer time**: about 20–40 minutes per finding to verify it, check the project's own history and edit a report. For a 20-repository pilot that is the budget to plan for.
10. **Minimum viable implementation:** see §4.2 and `ROADMAP.md` Phase 1. A curated list of about 20 repositories, a read-only batch assessment with the existing engine, the existing-report check, and an internal report with one row per candidate finding. No discovery engine, no publication, no new storage service.

## 4. Strategic criticism

### 4.1 It competes with the adopted 2027 direction

Decision 21 (2026-12-06) set the 2027 order: reach users (PyPI, Marketplace), agent attribution with SafeAI, the change-ledger dataset, SBOM lifecycle fields. It held new surfaces until a design partner asks. Community Watch is a new programme in that list's place. Two of its benefits match the direction: it puts OpenPulse in front of AI-native projects (the target users of the attribution work), and its verified outcomes are evidence for the ledger dataset. But it is not free. **Recommendation:** approve it as a *bounded pilot* (Phase 1 read-only, about 20 repositories), behind A1 (PyPI). Maintainers who receive a report should be able to `pip install ikarus-openpulse` and reproduce the finding themselves.

### 4.2 A discovery engine is premature

For 20 repositories, a reviewer can pick candidates by hand in an hour, with better judgement than an eligibility formula. Build discovery only after the pilot shows which candidates produced useful findings; the pilot data is what the eligibility rules should be tuned on. Phase 1 takes a version-controlled candidate list with its provenance (who added each and why). A search-based candidate *suggester* comes later and only suggests.

### 4.3 Lead with what others don't report

Dependabot and GitHub's dependency graph already tell maintainers about known CVEs in their manifests, and many AI-native projects have Dependabot or Renovate on. Another "your dependency has CVE-X" issue is noise, and it is exactly what makes a programme look like a bot. OpenPulse's distinct evidence:
- end of life and end of support for runtimes and frameworks;
- registry and distribution changes (the Bitnami case);
- deprecations;
- repository archival or moves upstream;
- licence changes;
- whether a CVE *applies to the exact pinned version* rather than being merely related.

Phase 1 should rank lifecycle and upstream-change findings first, and report CVE findings only when the project shows no sign of knowing (no open Dependabot/Renovate PR, no issue, no advisory).

### 4.4 Automate assessment, never publication

The proposal already requires human approval. Go further: in the pilot, publication is done by a person, by hand, from their own GitHub account, with the draft as a starting point. A bot account opening issues across many repositories risks GitHub's rules on unsolicited bulk content and maintainers' goodwill, whatever the review behind it. Automated publication is not on this roadmap.

### 4.5 "Project exposure" must stay honest

OpenPulse has no reachability analysis and does not distinguish direct from transitive or production from development dependencies (§2). Exposure in Phase 1 is limited to what is verifiable:
- the exact version is pinned in a lockfile;
- the file is in the default branch;
- the package is a runtime dependency only where the file format says so (Maven scope, pyproject groups).

Everything else is "not established" and says so in the draft.

### 4.6 Measure acceptance, not volume

The success metric is "verified findings that maintainers accepted and fixed". Programme metrics that count issues created, or rank projects publicly, are excluded (`REPORTING_POLICY.md`).

## 5. Recommendation

1. Approve Community Watch as a bounded pilot (decision 26), scheduled after A1 (PyPI) and A7 (the December report correction). OpenPulse should not contact maintainers while its own published reports carry a known error.
2. Phase 1: read-only batch assessment of a curated list of about 20 repositories, reusing the existing engine, with existing-report detection and an internal review report. No discovery engine, no publication, no new storage.
3. Phase 2 (after the pilot's review): report drafts and a human approval record, with publication by hand.
4. Re-decide discovery, remediation tracking and public reporting on the pilot's measured outcomes.
