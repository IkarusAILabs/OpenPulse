# Publication roadmap — Ikarus AI Labs research programme

Revised 2026-11-30 (second revision the same day, after #367), from OpenPulse `main` at `8255a3f` (v0.22.0) and SafeAI `main` at `261f444` (v2.17.0). First written 2026-11-15. It covers both repositories. It supersedes the "Next 8–16 weeks" list in `docs/ROADMAP.md` (dated 2026-10-30) for research work; it changes no product plan.

This file plans the **full papers** (A–E below) and the people and owner steps they need. The **shorter pieces** (blog posts, practitioner articles, short papers), each with its gate, are listed in OpenPulse `docs/PUBLICATIONS.md` (O-1 to O-11) and SafeAI `docs/research/PUBLICATIONS.md` (S-1 to S-10, and the programme pieces X-1 to X-3). Those two lists replace the earlier local draft `ESSAY_ROADMAP.md`, whose items were folded into them.

Status: proposed; the owner confirms or removes each item.

**Changes since 2026-11-15**

- **#367 (owner, 2026-11-29):** decisions 17 and 18 taken (register Track T Part A under the owner's name; StarScout lists as local, aggregate-only labels). **The TR-2026-01 journal version is set aside**: R-A2 is not archived, R-C's held-out study and R-D wait with it, and TR-2026-01 stays a technical report. Paper D below is set aside accordingly, and its 167 labelled pairs leave the recruitment. Track T registration (TR5) now waits only on the Zenodo DOI.
- The stranded research round is on `main`: #365 (D16, F-04 to F-06, F-17, invariants I1–I8, the mutant campaign, the draft manuscript), released in v0.22.0. The "one machine" risk below is closed.
- SafeAI v2.17.0: signed provenance bundle instead of the hand-written statement (#350); an incomplete analysis warns by default (#349); G-6 decided (required checks, no required review while there is one maintainer).
- SafeAI C-2: the first run's outputs were lost unread on 2026-11-28 and the run was restarted on 2026-11-29 with the same pre-registered scanner (#347). Still no counts published.
- Still open: Zenodo DOI, arXiv posting, F-03 (how the TR reviews and pilot labels were produced), Track T registration (decided, not yet archived), and every step that needs two independent people.

## 1. What the review found

**The code moved; the papers did not.**

| | OpenPulse | SafeAI |
|---|---|---|
| Releases since 2026-10-31 | v0.9.0 to v0.21.0 (15 releases in 12 days, counting the patch releases v0.11.1 and v0.16.1) | v2.8 to v2.16, then the credibility track |
| Research work since then | `papers/` last changed 2026-10-31. Track T study tooling built (TR1–TR4, TR6 ready) | Credibility track opened 2026-11-07: protocols, tooling, C-5 census run, C-2 targets confirmed, C-3 search, C-8 ledger, G-1 and G-2 |
| What every open research step waits for | A person | A person |

Every research item that is still open in either repository waits on one of two things:

- **an owner-only step** (an account, a signature, a decision), or
- **two people who can label independently** and settle their disagreements by recorded discussion (no third person is needed since 2026-12-21; see §3).

None waits on code. The 15 OpenPulse releases did not move a paper, and more releases will not.

**Open owner-only steps** (nobody else is needed):

| Step | Where it is written | Open since |
|---|---|---|
| Zenodo: switch on the integration, upload v0.8.0, get a DOI | `papers/ZENODO.md` | 2026-10-31 |
| arXiv: post TR-2026-01 (needs the AI-review wording settled, and an endorser) | `papers/tr-2026-01/ARXIV.md` | 2026-10-31 |
| Track T study Part A: register, tag, run (decisions 17 and 18 taken 2026-11-29; waits on the Zenodo DOI) | `docs/research/TRACK_T_REGISTRATION.md` | 2026-11-03 |
| ~~R-A2: fill and archive the TR-2026-01 registration~~ Set aside 2026-11-29 (#367) | `evaluation/REGISTRATION.md` | — |
| SafeAI G-6: process decisions (DCO, required review, old "scan and share" issues) | SafeAI `docs/research/CREDIBILITY_TRACK.md` | 2026-11-14 |

**Open steps that need two independent people:**

| Step | Units to label | Repository |
|---|---|---|
| Prevalence study validation (§6) | About 200 signal-matching packages, and the 208 archived Top-stratum repositories | OpenPulse |
| C-5 census human check | 30 repositories, 5 attributes each | SafeAI |
| C-2 change study | Every reported change in 1,599 commits, plus a 10% sample of silent commits (count known after the run) | SafeAI |
| C-3 incident verification | Batches of 20 from 183 candidates, until 10 are verified as visible | SafeAI |
| C-1 pending corpus review | 44 cases (one reviewer from outside) | SafeAI |
| ~~TR-2026-01 retrospective labels~~ Set aside with the journal version (#367) | 167 pairs | OpenPulse |
| R-B7 independent oracle (optional now; it strengthens O-5 and X-4, no paper waits on it) | One engineer, from `conformance/independent/SPEC.md` alone | OpenPulse |

**The Zenodo DOI is the single owner step that unblocks the most:** the arXiv posting of TR-2026-01 (O-1), the Track T registration (paper B, and O-7 after it), the raw prevalence data (paper A and the O-4b post). It comes first in Stage 0.

*Closed 2026-11-30 by #365 (kept as the record of why Stage 0 began with it):* **Research work existed only on one machine.** The research-readiness round of 2026-10-31 to 2026-11-01 is one unpushed commit (`90d8cc3`) and 53 uncommitted files on the local branch `pr-148`, which is 329 commits behind `main`. It holds:

- the D16 fix (an untrusted identity mapping can drop an association). `main` still has the pre-fix condition at `core/risk/match.py:548`. Checked by reading the code, not by running the tests on `main`;
- the statistics fixes F-04 to F-06 (`evaluation/registration.py`), also absent from `main`;
- the agent-cause fix F-17, decision invariants I1–I8, and the 23-mutant campaign;
- a draft journal manuscript (`research/paper/`), the label-sensitivity analysis and the AI-panel labelling run.

A disk failure loses all of it. A known P0 defect is fixed locally and not in fifteen releases. *(Corrected 2026-12-28 from "thirteen", which left out two patch releases. Counted as the version tags after the audit of 2026-10-31 that do not contain #365 (`c32ff9a`): v0.9.0 to v0.21.0, including v0.11.1 and v0.16.1. The seven tags before the audit, v0.5.0 to v0.8.0, give the same wrong answer for the audit's example, `docker.io/bitnami/postgresql:16` against a project-wide event.)*

**Deadlines for the current conference cycle have passed.** MSR 2027 technical papers closed 2026-10-23, FSE 2027 research papers 2026-10-02, and ICSE 2027 is closed. Still open: the MSR 2027 industry track (2026-12-18) and the FSE 2027 industry track (2027-01-23). Dates are from the conference sites on 2026-11-15; check them before relying on them.

## 2. What "credibility" means here

Product maturity is not what reviewers ask for. The recommendation on TR-2026-01, the audit (F-02) and SafeAI's credibility track all name the same gap: **no number in either project comes from labels the author did not write.** The main software-engineering venues review double-anonymously (MSR's technical track does), so an unknown single author is not the obstacle. Self-labelled evaluation is.

Three rules follow. SafeAI already has them; OpenPulse adopts them:

1. **No claim before the number** (SafeAI rule 6). README and website wording follow published measurements.
2. **People label.** No AI output counts as a label, a review or peer review. The AI-panel run is a sensitivity check and is reported as one. The thirteen review rounds on TR-2026-01 are AI-assisted reviews and are described as such.
3. **Every paper discloses its AI assistance** in the manuscript, and the venue's AI policy is read before submission. An AI is never an author or the accountable registrant.

## 3. One change of approach

`evaluation/REGISTRATION.md` offers the TR-2026-01 protocol to "independent teams, who register it in their own name". In two weeks nobody has taken it, and an outside team has little reason to run a protocol for a tool it does not know.

**Amended 2026-12-21:** paper A's ratings and SafeAI's studies run with two people, the author and one co-author who takes no part in building either tool. There is no separate adjudicator: disagreements are settled by recorded discussion, κ is computed before it, and results are also reported from the independent person's answers alone (`papers/prevalence/PROTOCOL.md` amendment 2; SafeAI `docs/research/CREDIBILITY_TRACK.md` Rule 2). Each paper says that one of the two is the author. The plan below is the earlier one.

**Revised:** recruit two annotators and one adjudicator as **co-authors who take no part in building either tool**, and say so in each paper. Authorship is agreed in writing before any result is seen and does not depend on the outcome; annotators work blind to the tool's output where the protocol requires it. (Since #367 the R-A2 protocol is set aside; the route below serves paper A's ratings and SafeAI's studies.) This is the ordinary standard for labelled-data studies. The open protocol stays open; it is no longer the only route.

One recruitment serves every row of the second table in §1. Where to look, in order:

1. **An academic collaborator** in a software-engineering or security group. This also brings an arXiv endorsement, venue experience and a second institution on the paper.
2. **External contributors** to either repository who have not written scanner or engine code. They know the domain and are already credited.
3. **Paid annotators** with the domain knowledge, named in the acknowledgements.

Write the offer down before asking: what is labelled, the hours expected, and whether it earns authorship or an acknowledgement.

## 4. The papers, in the order they can be finished

| # | Paper | Repository | Needs people? | What is left | Venue |
|---|---|---|---|---|---|
| A | **Prevalence of upstream source changes** (6,000 packages; npm, PyPI, Go) | OpenPulse `papers/prevalence/` | One rater who is not the author | §6 ratings; Discussion; one `[RESULT]` placeholder; raw data on Zenodo | *Empirical Software Engineering* (journal, no deadline) |
| B | **Track T study, Part A** (star-history, package indicators, provenance coverage) | OpenPulse | No: labels are StarScout's and OSV's | Decisions 17 and 18; DOI; freeze tag; one run | Technical report first; venue chosen from the result |
| C | **Agent authority evidence, measured** (census C-5, change study C-2, incident replay C-3, corpus C-1) | SafeAI | Two labellers, one of them not the author | C-2 run (machine), then labelling; C-5 check; C-3 verification; C-4 protocol | Technical report first (credibility Phase 3 exit); then MSR or ESEM, or a security venue, by the result |
| D | ~~**TR-2026-01, journal version**~~ **SET ASIDE 2026-11-29** (#367) | OpenPulse | — | Resumes only by owner decision; the technical report stays published | — |
| X-4 | **Auditing our own evidence** (experience report; SafeAI `docs/research/PUBLICATIONS.md`) | Both | No | Draft from committed evidence | FSE 2027 Industry Papers (23 Jan 2027) or Ideas, Visions and Reflections (12 Feb 2027) |
| E | **Combined authority and dependency evidence** (M9, flagship) | Both | Yes | Stays deferred until C and D have published numbers | — |

Why this order:

- **A is the strongest paper today.** Its protocol was frozen before collection, it uses no OpenPulse code, so it is not an evaluation of our own tool, and its result is clear: 8.7% to 21.5% of measured packages have an archived, relocated or unreachable repository. For archived packages, *matched* signal records cover 3.5% to 46.8%, depending on ecosystem and stratum; whether a matched record actually says so waits on the §6 Task B ratings, so that range is not yet a result (as in `docs/PUBLICATIONS.md` O-4b). It also motivates TR-2026-01's approach.
- **B needs nobody** once the Zenodo DOI exists. It is the only study that can finish this month.
- **C is one recruitment away**, and its smallest part (the C-5 check, 30 repositories) can be published as soon as two people have done it.
- **D is set aside** (#367). TR-2026-01 goes to arXiv as a technical report; the journal version may be resumed later, from the open protocol.

## 5. Work in order

**Stage 0 — this week, owner alone**

1. ~~Push the stranded round and bring D16, F-04 to F-06 and F-17 to `main`.~~ Done: #365, v0.22.0.
2. **First:** create an ORCID. Switch on Zenodo for both repositories, upload v0.8.0, record the DOI in `CITATION.cff`. Reserve the DOIs for the Track T registration and the prevalence raw data at the same time.
3. ~~Take decisions 17 and 18.~~ Done 2026-11-29 (#367). Register Track T Part A with its DOI, tag the freeze, run it once.
4. Settle the AI-review wording in TR-2026-01 (F-03), find an endorser, post to arXiv.
5. Write the one-page call for annotators (§3) and send it.
6. SafeAI: let the C-2 rerun finish, keep its outputs outside temporary folders, and publish its counts (counts only, as the protocol allows). G-3 is merged.
7. Draft X-4 for the FSE 2027 industry deadline (23 Jan 2027). Then start the other short pieces marked READY in the two `PUBLICATIONS.md` lists; they need no one else and keep results public while the papers wait on people.

**Stage 1 — when two people are available** (smallest first, so a result is public early)

1. C-5 check (30 repositories), then publish the census.
2. Prevalence §6 ratings, then finish and submit paper A.
3. C-2 labelling and scoring.
4. C-3 verification and replay; C-1 review.

**Stage 2 — writing**

1. Paper A to *Empirical Software Engineering*.
2. Track T Part A results as TR-2026-02 on arXiv.
3. SafeAI technical report with every number, miss and correction, then paper C.
4. X-4 to FSE 2027 (Industry Papers, 23 Jan; or Ideas, Visions and Reflections, 12 Feb).

**Not planned here:** HaltAI has no research study designed and is not in this roadmap.

## 6. Product work alongside

The owner's decision of 2026-11-01 stands: product development is not frozen. Two limits keep it from costing the papers:

- Owner time goes to Stage 0 first. Those steps are the bottleneck, and nothing else can do them.
- A new OpenPulse signal ships as experimental until it is measured, as track T already does. SafeAI's rule applies to both: a new signal adds one more thing that has not been measured.

The frozen evaluation (`evaluation/`, `build_v1_contract`, the freeze tags) stays untouched, as before.

## 7. Corrections to make in the repositories

Status 2026-11-30 (second revision): items marked *done* were made in the same pull request as this revision.


- *Done:* OpenPulse `docs/ROADMAP.md`: "Next 8–16 weeks" replaced with a pointer here.
- OpenPulse `docs/ROADMAP.md` track R: add the prevalence study and the Track T study as research items. (R-C2 no longer needs changing: R-C is set aside, #367.)
- *Done:* SafeAI `docs/research/CREDIBILITY_TRACK.md`: recruitment route named in "Phase 2 — what is left".
- Both READMEs: no wording change until a number is published.
- *Done:* OpenPulse `conformance/REPORT.md`: a dated note at the top gives the current figures (6,195 cases; 23 of 23 re-injectable mutants) and leaves the original record unchanged, as F-14 leaves it to the authors.
- **Owner's judgement, not changed:** `papers/tr-2026-01/main.tex` says 22 mutants. That may be right for the v0.8.0 audit the report describes (23 includes D16, found later). If the report is meant to describe the current state, use FINAL_REPORT M5's wording, "26 known, 23 re-injectable, 23 caught".
- *Done:* SafeAI `VALIDATION_REPORT.md` blind spot 5 now gives 7 and 5 true positives.

## Sources for the deadlines

Re-checked 2026-11-30: MSR 2027 Industry Track 18 Dec 2026, Mining Challenge 23 Dec 2026; FSE 2027 Industry Papers 23 Jan 2027, Tool Demonstrations 26 Jan 2027, workshop papers 11 Feb 2027, Ideas, Visions and Reflections 12 Feb 2027. A SafeAI tool demonstration (26 Jan) needs no labels; its claims stay within what is measured.


- MSR 2027 dates: <https://conf.researchr.org/dates/msr-2027>
- MSR 2027 technical papers: <https://2027.msrconf.org/track/msr-2027-technical-papers>
- FSE 2027 dates: <https://conf.researchr.org/dates/fse-2027>
- Submission dates listing: <https://conf.researchr.org/submissiondates>
