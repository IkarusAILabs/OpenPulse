# Publications — what we publish, when, and on what evidence

> Opened 2026-11-30 at v0.22.0. Status: **proposed**; the owner confirms
> or removes each item. Roadmap entry: `docs/ROADMAP.md` R-D4.
> Programme pieces that draw on both planes (pre-registration,
> AI-assisted labels, the four evidence planes) are listed once, in
> SafeAI `docs/research/PUBLICATIONS.md` §Programme pieces. The
> full-paper plan for both repositories (owner-only steps, the people
> each study needs, the co-author route for labellers, deadlines) is
> `docs/research/PUBLICATION_ROADMAP.md`.

Publication has so far been planned as three papers: TR-2026-01, the
journal manuscript in `research/paper/`, and the prevalence study. This
page adds the shorter pieces that the work already supports, and fixes
the gate each piece must pass.

## Rules for every publication

1. **Numbers from committed files only**, named with their commit.
   Manuscript numbers stay macros from `research/tables/numbers.tex`
   (`reproduce.py --check`); a blog post cites the same files.
2. **Say what kind of evidence it is**: design, implementation and
   tests, retrospective on developer labels, or registered study. A
   developer-labelled result is never written as an effectiveness
   claim (audit F-02).
3. **Misses with the same prominence as hits**, with intervals and
   denominators (`research/METRICS.md`).
4. **Disclose AI assistance** in drafting, reviewing and labelling
   (audit F-03), in the piece and following the venue's policy.
5. **Venue after the contribution** for papers (R-D3). Venues below are
   candidates to check.
6. **Frozen evaluations stay frozen.** No piece reports a re-run of a
   frozen evaluation as its result; post-fix numbers are labelled
   diagnostic, as TR-2026-01 does.
7. **Registered studies first.** No piece frames a question that a
   registered or to-be-registered study will answer before that
   protocol is archived (Track T Part A, the prospective study).

Status legend as in SafeAI `docs/research/PUBLICATIONS.md`: READY,
GATED, BLOCKED: people, LATER.

## Pieces

| # | Working title | Form | Rests on | Status |
|---|---|---|---|---|
| O-1 | **Evidence Before Impact** (TR-2026-01) | Technical report, arXiv + Zenodo | `papers/tr-2026-01/`, `ARXIV.md` | GATED: F-03 disclosure; Zenodo DOI |
| O-2 | Journal manuscript (tentative: *Beyond Vulnerability Advisories*) | Journal article | `research/paper/`, `research/` package | SET ASIDE 2026-11-29 (#367, owner) |
| O-3 | **False clears: the error dependency tools must not make** | Practitioner article (companion to O-1) | TR-2026-01 §§1, 4, retrospective; `research/paper/README.md` (companion suggested) | GATED: O-1 posted |
| O-4 | Prevalence of upstream source changes (npm, PyPI, Go) | Journal article | `papers/prevalence/` | BLOCKED: people (§6 ratings) |
| O-4b | **Archived, relocated, unreachable: the risk advisories don't record** | Blog | `papers/prevalence/data/main/RESULTS.md` | GATED: raw data on Zenodo; then READY for RQ1, RQ2, RQ4. RQ3 GATED on Task B ratings |
| O-5 | **Test against the specification, not against your past outputs** | Blog; part of SafeAI X-4 | `research/FINAL_REPORT.md`, `conformance/`, TR-2026-01 §Q2c | READY (F-14 note added to `conformance/REPORT.md` 2026-11-30) |
| O-6 | **What is documented, and what is not, in AI-agent supply-chain attacks** | Blog / evidence review | `docs/research/TRACK_T_PHASE0.md` threat-evidence table | READY |
| O-7 | **What provenance and lookalike signals look like on real packages** | Blog | `benchmarks/results/trust.json` (v0.15.0) | GATED: Track T Part A archived |
| O-8 | Track T registered study results | Paper | `docs/research/TRACK_T_STUDY_PROTOCOL.md` | LATER |
| O-9 | Agent dependency-decision experiment (E4) | Paper | ROADMAP E4 | LATER |
| O-10 | **Killing three of our own discoveries** | Blog; part of SafeAI X-4 | `docs/DISCOVERIES.md` (confirm-or-kill ledger, retracted cases 3–5), `docs/LEAD_TIME_CASES.md` | READY |
| O-11 | **Auditing the statistics in your own evaluation pipeline** | Blog; part of SafeAI X-4 | `research/RESEARCH_READINESS_AUDIT.md` F-04, F-05, F-06 (fixed on `main` in v0.22.0) | READY |

### O-1 — TR-2026-01

- **Gate.** F-03: the report states how its pre-submission reviews and
  the pilot labels were produced; the response files stop calling
  AI-produced reviews "external". Then the Zenodo DOI, then arXiv
  (`ARXIV.md`).
- Wording from the latest revision (FINAL_REPORT M5): "26 known, 23
  re-injectable, 23 caught", and *known-defect regression is not
  unknown-defect detection*.

### O-3 — False clears (practitioner companion)

- **Says.** The costly dependency-tool error is reporting *not
  affected* when a dependency is. On 27 historical events and 103
  in-scope references, a naive reading falsely cleared 35 (10 events),
  a binary reading of the same engine 26 (8 events), the
  completeness-aware engine none, at a cost: 64 of 167 unresolved, and,
  at the freeze tag, 12 silent misses (defect D-R1) and a false clear in
  the advisory path the study did not run (D-S1).
- **Must say.** Developer-labelled, purposive sample, H1 not decidable;
  the abstentions are the price.
- **Venue candidates.** *IEEE Software* (suggested in
  `research/paper/README.md`), or an equivalent practitioner venue.

### O-4b — Archived, relocated, unreachable (blog)

- **Says (measured directly, frame validated against GitHub at 99.6%).**
  Among the top 1,000 packages, 8.7% (npm), 8.8% (PyPI) and 14.5% (Go)
  point to a repository that is archived, relocated or unreachable;
  in the tail stratum, 17–21.5%. Affected top-npm packages have a median
  of about 2 million dependent repositories. After a recorded rename,
  8–34% of packages still publish the stale name.
- **Gate for RQ3** (how rarely advisories and lifecycle data record
  this): the Task B ratings, because a matched record must be read to
  know whether it says so. Until then, RQ3 is reported, if at all, as
  "matched records, not yet rated".
- **Must not** pre-empt the journal paper's discussion; the post links
  to the frozen data and the protocol.
- **Gate for the post.** The frozen data must be public before a post
  links to it: `raw.jsonl.gz` (615 MB) goes to Zenodo with the frozen
  run (`papers/prevalence/README.md`, `papers/ZENODO.md`). Check the
  target journal's policy on prior blog publication of results first.

### O-5 — Test against the specification

- **Says.** An audit against a written specification found 16 defects
  in TR-2026-01's audited release, 13 able to produce or display false
  clears, some encoded as correct by the regression suite. An oracle
  written from the specification (6,195-case matrix; 100,000 randomised
  cases), eight executable decision invariants (12,000 generated cases)
  and re-injected defects (23 of 23 re-injectable caught) now guard the
  decision path.
- **Must say.** This is conformance to the specification, not proof the
  specification is right; the oracle has not yet been re-implemented
  outside the team. D16 was caught only by the invariants, not by the
  matrix or the randomised differential; F1 (PyPI `redis` under a Redis
  EOL event) was invisible to all of them, because the oracle takes
  identity as given. Both belong in the piece.
- `conformance/REPORT.md` now opens with a dated note giving 6,195
  cases and 23 mutants (F-14), above the original record.

### O-6 — Evidence review of agent supply-chain threats

- **Says.** Which commonly cited threats are documented, and how
  strongly. Examples from Phase 0: `huggingface-cli` was registered by
  a researcher as a benign package, not by an attacker; no documented
  in-the-wild agent compromise through registry metadata was found;
  the Ultralytics releases went out through the project's own Trusted
  Publishing workflow, so provenance told the rounds apart but did not
  flag the first as malicious.
- **Before publishing.** Re-check each source on the day; mark any
  claim whose status has changed since Phase 0.

### O-7 — Trust signals on real packages

- **Says (descriptive, v0.15.0).** On 1,000 organic npm names the
  lookalike rule flagged 18.8% (9.7% without the scope rule);
  publisher-change flags were 0.7% of compared PyPI releases and 4.6% of
  npm releases; 42.6% of sampled PyPI releases and 21.5% of npm releases
  carried attestations.
- **Gate.** Part A of the Track T study is archived first, so these
  development-set numbers are not read as its result. "False positive"
  is written as "flagged among presumed-benign packages".
- The same gate covers the stargazer-availability finding from the
  Track T calibration (366 of 1,000 StarScout positives still answer;
  survival 82% for `low_activity`, 14% for `clustered`;
  `TRACK_T_STUDY_PROTOCOL.md`), which is a survivorship warning for
  anyone reusing star-fraud datasets.

### O-10 — Killing three of our own discoveries

- **Says.** Three "tag removal" discoveries (nginx, python, mongo) were
  artefacts of a five-tag window; all ten per-tag lookups returned 200,
  and the cases were killed, not argued for: they stay in the
  ledger, marked as killed, and are not counted. Lead times are reported
  per case and never averaged.
- **Must say.** Case studies, n = 3, no denominator.

### O-11 — Auditing the statistics in your own evaluation

- **Says.** Three faults in the evaluation code, each invisible in the
  headline result: Holm applied to rounded p-values (0.0004 where
  0.0005 is right), an empty population reported as `valid: true`, and
  an H1 rule in code that contradicted the registration.
- **Before publishing.** The frozen `evaluation/retrospective/REPORT.md`
  still says 0.0004 and has no erratum yet. The audit (F-04) asks for one
  to be appended, not for a rewrite; the piece may say so only once it is
  there.

## Order

1. Now: O-6. O-5, O-10 and O-11 go into SafeAI X-4 (experience paper,
   FSE 2027 Industry Papers, 23 Jan 2027), and the blog posts are cut
   from it. O-4b (RQ1, RQ2, RQ4) once the raw data is on Zenodo.
2. After F-03 and the DOI: O-1, then O-3.
3. After Track T Part A is archived: O-7.
4. As raters arrive: O-4. (O-2 set aside, #367.)
5. Later: O-8, O-9.

The critical path is the same as SafeAI's: independent labellers and
raters. One recruitment can serve both repositories.
