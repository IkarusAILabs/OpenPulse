# Community Watch: design decisions

**Status: binding for Phase 1 since decision 26 was approved on 2026-12-19.** CW-D14 and CW-D15 were made while implementing it. Owner decisions are numbered in `docs/NEXT_PHASES.md`; these are design records (CW-D*).

| # | Decision | Alternatives considered | Why |
|---|---|---|---|
| CW-D1 | Community Watch is an orchestration layer over the existing engine, in its own `community_watch/` package; no second scanner | A separate service; changes inside `core/` | Reuses tested verdict logic, and keeps existing users and the frozen evaluation unaffected |
| CW-D2 | Phase 1 is read-only; nothing writes to a third-party repository | Draft issues via the API with a "pending" label | Trust first. Writing anywhere public before a measured pilot is irreversible |
| CW-D3 | Candidates come from a curated, version-controlled list; no discovery engine in Phase 1 | GitHub search with eligibility scoring | For about 20 repositories, a reviewer's judgement is cheaper and better. Discovery rules should be tuned on pilot outcomes |
| CW-D4 | The review label is derived from the existing verdict, completeness and freshness model, not a new confidence scale | An independent High/Medium/Low classifier | A second judgement could disagree with the verdict it describes |
| CW-D5 | Severity, exposure, review label and priority are separate fields; reachability is never claimed | A combined risk score | OpenPulse has no reachability or usage evidence; a score would hide that |
| CW-D6 | Fingerprint = repository, ecosystem, package, fact kind and fact id; version and commit are recorded but not hashed | Including the version | A version bump that stays affected is the same problem, not a new one |
| CW-D7 | Failed or rate-limited existing-report checks give `insufficient_evidence`, never `new` | Treat failure as "not found" | An outage must not create a duplicate report |
| CW-D8 | Publication is by a person in the browser, from their own account; the system holds no write token | A bot account with human approval | Avoids bulk-automation risk under GitHub's rules, and keeps accountability with a person |
| CW-D9 | Lifecycle and upstream-change findings rank before CVE findings the project likely knows about | CVE severity first | Dependabot already reports CVEs; OpenPulse's distinct evidence is lifecycle and upstream change |
| CW-D10 | No new runtime dependency and no database in Phase 1; per-run JSON in a private store | SQLite or a hosted database | Twenty repositories don't need one; the hash-and-file pattern already exists |
| CW-D11 | No model in the decision path; repository text is data | LLM triage of findings | Roadmap principle, and the prompt-injection surface (`THREAT_MODEL.md` T2) |
| CW-D12 | Remediation PR preparation and target test execution are not planned | Phase 4 as proposed | Needs sandboxed execution of third-party code; out of proportion to the evidence role |
| CW-D13 | File names follow this repository's convention (`THREAT_MODEL.md`, not `THREAT-MODEL.md`) | Hyphenated names from the proposal | Consistency with `docs/` |
| CW-D14 | The repository ships only a fictional example candidate file; the real pilot list is chosen and committed by a reviewer | Committing a list chosen by the implementer | Choosing candidates is the human judgement the pilot measures, and the brief forbids hard-coding repository identifiers |
| CW-D15 | Existing-report precedence: an open pull request, then an open issue or published advisory, then closed matches only; a failed read blocks only `new` | Any failure gives `insufficient_evidence` | A positive match is evidence whatever else failed; only "nothing found" needs every read to succeed |
