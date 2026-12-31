# Prevalence study: upstream source changes among widely used packages

A pre-specified, cross-sectional measurement of how often the most
depended-upon packages of npm, PyPI and Go have an archived, relocated or
unreachable source repository, how exposed their dependents are, and
whether a dependency tool could see it in registry, advisory or lifecycle
data. It answers TR-2026-01's Q1 with data, and uses no OpenPulse code or
data, so it is not an evaluation of OpenPulse.

Target venue: *Empirical Software Engineering* (research article).

## Files

| File | Role |
|---|---|
| `PROTOCOL.md` | Research questions, sample, measures, validation and analysis, written before collection; amendments are logged at its end |
| `RATING_GUIDE.md` | The human rating tasks of the validation (§6), written before any rating |
| `collect.py` | Collector: frame, sample and measures. Standard library only |
| `analysis.py` | The pre-specified analysis; writes `RESULTS.md` for a run |
| `rating.py` | Rating kit for §6: picks the items (`data/rating/items.jsonl`), snapshots the text each item shows into one page per task, checks filled sheets and reports Cohen's κ. Standard library only |
| `test_collect.py`, `test_rating.py` | Tests for the repository-URL rule and the rating kit. Outside the repository's `tests/`, so CI doesn't run them: `python -m pytest papers/prevalence/` |
| `paper/main.tex` | Manuscript draft. Numbers come from `paper/results.tex`; what is still missing is a red `[RESULT: …]` placeholder |
| `paper/tables.py` | Writes `paper/results.tex` (tables and named values) from a run, with the definitions of `analysis.py` |
| `data/pilot-v1/`, `data/pilot-v2/` | Instrument pilots (top 100 per ecosystem). **Not results**: they were used only to fix the measures (see below) |

## Status

| Step | State |
|---|---|
| Protocol drafted | done |
| Instrument pilot | done: v1 found two gaps in the repository-URL rule (PyPI keys, Go vanity paths); v2 confirmed the fix |
| Protocol frozen | done: `data/FREEZE.md` (tag `prevalence-freeze-2026-10-31`) |
| Main collection | done 2026-10-31: `data/main/` (6,000 packages, `RESULTS.md`); `raw.jsonl.gz` (615 MB) goes to Zenodo |
| Ratings (§6) | items fixed (`data/rating/items.jsonl`: Task A 208, Task B 97 matched + 100 unmatched; a 40% subsample for an independent rater, amendment 1); packets built; rating not started. Needs one rater who is not the author; the two raters settle disagreements by discussion (amendment 2) |
| Paper results | done from the frozen run via `paper/tables.py` → `paper/results.tex` (checked in CI); validation ratings and Discussion still open |

## Data licence

The `.jsonl` files in `data/` contain data from
[ecosyste.ms](https://packages.ecosyste.ms/) and are shared under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), not under the
project's Apache licence. [`NOTICE`](../../NOTICE) says what we changed. If you
reuse them, credit ecosyste.ms and keep the same licence.

## Running

Python 3.11+, no dependencies. GitHub requests use `GITHUB_TOKEN`, or
`gh auth token` when it is unset. The full run takes about 90 minutes at
the documented rate limits.

```bash
python collect.py frame   --out data/main --max-rank 20000
python collect.py sample  --out data/main --top 1000 --tail 1000 --seed <seed from FREEZE.md>
python collect.py measure --out data/main
python analysis.py data/main/measures.jsonl > data/main/RESULTS.md
```

`measure` resumes where it stopped: it skips packages already in
`measures.jsonl`.

### Ratings

```bash
python rating.py items   --run data/main --out data/rating   # seed from FREEZE.md
python rating.py packets --out data/rating                   # resumes, like measure
python rating.py check   sheet-A.csv                         # a filled sheet
python rating.py kappa   sheet-A-first.csv sheet-A-second.csv
```

`packets` writes `packets-A.html` and `packets-B.html` (what a rater reads),
blank `sheet-A.csv` and `sheet-B.csv` (what a rater fills in) and the
snapshot behind them, plus `-subsample` versions holding only the 40%
subsample (PROTOCOL.md, amendment 1) and `-practice` versions with five
uncounted practice items each. Each rater gets the two pages and the two blank
sheets, and nothing else: no rank, no dependent count, no other rater's
sheet. Every rater reads the same snapshot, so agreement doesn't depend on
when each rated; archived repositories are read-only, so their README is
the one measured. The snapshot quotes third-party READMEs and advisories,
so it is archived on Zenodo with the ratings rather than kept in git.

## Data

`frame-*.jsonl`, `sample.jsonl` and `measures.jsonl` are kept in git.
`raw.jsonl.gz`, every HTTP response with its URL, status and time, runs to
hundreds of megabytes at full scale. It is archived on Zenodo with the
frozen run instead (see `papers/ZENODO.md`).
