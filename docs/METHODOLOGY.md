# Methodology — how OpenPulse knows what it claims (schema v0.7.0)

The monthly reports produced with this method are published at [openpulse.ikaruslabs.net](https://openpulse.ikaruslabs.net/) (generated reports: [`reports/`](../reports/)).

## Sources

Upstream: GitHub releases + repo metadata, official blogs/changelogs.
Security: OSV.dev, NVD, MITRE CVE, CISA KEV, GitHub Advisories,
Exploit-DB (link only). Lifecycle: endoflife.date. Ecosystems: Maven,
npm, PyPI, Docker/OCI (initial).

## Source authority tiers

Sources are not equal. Tiers, strongest first:

- **official** — the vendor/project itself (announcement, changelog,
  advisory, repo). Alone sufficient for CONFIRMED. Derived, never taken
  on trust: a source counts as official only when its URL is https and
  names a location on the project's allowlist in
  `data/official_domains.yaml` (a host and its subdomains, or a host
  with a path, such as `github.com/django`). Any other source claiming
  official is read as secondary, and the gate names the reason.
- **primary** — lifecycle databases (endoflife.date), registries
  serving protocol truth (tag lists, digests). Strong but narrow:
  endoflife.date proves dates, never distribution intent.
- **secondary** — reputable press, mirrors, aggregators. Corroborates;
  never confirms alone.
- **tertiary** — rumors, single discussions. Context at most.

endoflife.date is a primary lifecycle source — one input among many,
not the definition of OpenPulse. A lifecycle database answers "when
does software reach EOL"; OpenPulse answers "what is changing upstream,
and does it affect what I depend on".

## Identity hierarchy

`docker.io/redis` ≠ `docker.io/bitnami/redis`, always. Resolution
order: curated overrides → catalog aliases → Bitnami-namespace rule →
normalized fallback (`core/entities/resolve.py`). Typed identity refs
(`core/entities/identity.py`: project, package, artifact, repository,
registry_artifact, purl, cpe) record *why* two names were treated as
the same thing. Same identity evidence = same thing; same name is
never enough.

Every resolution carries an identity status: VERIFIED (curated
mappings and self-identity), REVIEW_REQUIRED (heuristic rules or
flagged catalog entries, e.g. broad aliases), UNVERIFIED
(explicitly distrusted). Catalog entries that need it declare an
`identity:` block (status, source, reviewed_at, maintainer,
confidence, note) — never mechanically, only where ambiguity lives
(aliases, forks, renames, distributions, namespace collisions).
Affected verdicts that rely on REVIEW_REQUIRED/UNVERIFIED mappings
are capped at EMERGING confidence: unverified identity can never
silently elevate impact. Exact artifact equality needs no mapping
and is never capped.

## Vulnerability correlation methodology

NVD `keywordSearch` is **discovery**, never applicability. Findings
carry `relationship` + `match_method` + `identity_evidence`:

- `osv_package` — OSV query scope (package/ecosystem identity).
- `osv_package+version_range` / `cpe_version_range` — plus an evaluated
  version range → `AFFECTS_VERSION`.
- `cpe_vendor_product` — normalized exact product equality only.
  Token overlap (`spring` vs `spring-shell`) is NOT identity.
- `keyword_only` — capped at `REVIEW`, never `AFFECTS_VERSION/_ARTIFACT`.
- KEV `exact`/`strong` sets `in_kev`; `weak` never does. KEV +
  uncertain applicability → `REVIEW`, never `CRITICAL`.

## Version applicability

`core/versions.py` evaluates OSV events
(introduced/fixed/last_affected) and NVD CPE range attributes
(versionStart/EndIncluding/Excluding) plus exact versions. Result is
`True`/`False`/`None` — `None` (unknown version, exotic scheme) keeps
the ceiling at `AFFECTS_PACKAGE` or `RELATED`. Uncertainty never
strengthens a conclusion.

An OSV range is a **union of intervals**: events are walked in
version order, `introduced` opens an interval and `fixed` (exclusive)
or `last_affected` (inclusive) closes it, so `introduced 1.0, fixed
1.2, introduced 2.0, fixed 2.3` covers `[1.0, 1.2)` and `[2.0, 2.3)`.
Only `SEMVER` and `ECOSYSTEM` ranges are evaluated. `GIT` ranges need
commit-graph reasoning: an entry with only `GIT` ranges is `None`, and
one that also has a version range is decided by the version range. Any
other range type is `None`, and so is any version at or past a `limit`.
An advisory is cleared for a
version only when **every** affected entry decides `False`; one
undetermined entry withholds the clearance. Withdrawn advisories
assert nothing. Versions carrying an epoch (`1:2.3`, `1!2.3`) are not
comparable: an epoch outranks every release number, so it is never
read as one more dotted segment. The only comparable form is a dotted
numeric core with at most one known prerelease marker (`dev`, `a`,
`b`, `rc`, `pre` and their long forms) and an optional number:
`2.0.0-rc.1`, `1.0b2`. The number orders within a marker (`rc1 <
rc2`). A bare numeric or build suffix (`1.0.0-1`, `2.4.1-1`,
`1.0.0+5`) is not comparable, because ecosystems disagree on it: SemVer
reads `1.0.0-1` as a prerelease below `1.0.0`, Debian as a revision
above it. Accepting a form is not enough: it must be ordered as the
range's scheme orders it. So each OSV range is compared under its own
scheme. `SEMVER` ranges use SemVer 2.0 precedence, where prerelease
identifiers order lexically (`1.0.0-dev` above `1.0.0-beta`).
`ECOSYSTEM` ranges use the advisory's ecosystem: PyPI the generic
grammar above, npm/Go/crates.io SemVer, and anything else plain dotted
numbers only, with padding-only equality (`1.0` vs `1.0.0`)
undetermined.

Event version scopes name **release lines** (endoflife.date cycles such
as `4.2`, `13`, `18`), while dependencies pin releases. A line covers
every version whose leading segments equal it (`versions.in_release_line`):
`django==4.2.11` and `postgres:13.5-alpine` are inside cycles `4.2` and
`13`; `4.20.1` is not inside `4.2`. A version that cannot be compared is
`RELATED` (not established), never `NOT_AFFECTED`.

## Evidence, claims, independence

Every claim names supporting evidence (`Claim.evidence_refs`); an
official-but-unrelated source never satisfies a claim. Corroboration
counts independent families, folding `derived_from` chains. A family is
also derived from each source's URL: its registrable domain, or the
host plus owner on shared hosts such as `github.com/bitnami`. Two
pages on one site are one source, whatever families their producer
declares; a declared family can merge sources but never split them.
The monthly report counts families, not labels: NVD + OSV share the
vuln-data family, and OpenPulse's own correlation never counts as an
independent source (`source_family_count`,
`corroborating_family_count`). Contradicting evidence stays visible
(`⚠️ CONTRADICTS`); unresolved conflict blocks `ACTION`/`CRITICAL`.
High-impact conclusions require official/primary authority or hashed
provenance.

## Confidence

- CONFIRMED: official announcement (vendor blog, repo release, EOL page).
- CORROBORATED: 2+ independent sources.
- EMERGING: single credible secondary.
- UNVERIFIED: weak/rumor — never triggers ACTION alone.

Match strength and evidence strength are separate axes
(`core/risk/check.py`): an exact artifact match answers *what
matches*; the event's evidence answers *how trustworthy the claim
is*. Final verdict confidence is the conservative minimum of the
two — a precise match on a weak claim stays weak. Official evidence
proves the statement *from that source*; it does not automatically
prove the user's dependency is affected. Impact coupling is enforced
by the gate.

Finding confidence follows the same ladder at analyst level
(`AFFECTS_*` from ≥2 sources → CORROBORATED, else EMERGING;
`RELATED` → UNVERIFIED unless KEV-confirmed-exploited → EMERGING).
Weakly established findings (EMERGING/UNVERIFIED) cap at REVIEW:
weak evidence never enters an ACTION-level channel (`check --strict`
fires only on ACTION/CRITICAL causes).

## Popularity

GitHub stars inform reach, never risk: ≥50k very high, ≥10k high,
≥1k medium, else low, unknown → unranked. The facet stays
informational (always 🟢) — popularity never promotes an impact.

## Impact

INFORMATIONAL < WATCH < REVIEW < ACTION < CRITICAL. Findings also
carry severity (CVSS band), urgency, and recommended_action. No opaque
single score — facets stay separate.

## Intelligence semantics

An analyst `impact` is a proposal, not a conclusion. Reports place
findings through impact eligibility (`core/risk/impact.py`):

- `PROJECT_SIGNAL` — something exists (unscoped, unconfirmed).
- `PROJECT_CHANGE` — scoped ecosystem change (what changed, with
  versions/artifacts/dates). Never impact on a user's environment.
- `AFFECTS_DEPENDENCY` — a linked inventory entry matches.
- `ACTION_REQUIRED` — affected + effective + strong confidence. Only
  here does EOL (or any change) become action for *your* software.

Eligibility ladder for public reports: scoped effective EOL and
distribution model changes may be ACTION-framed (with disclaimer);
archived upstreams, vanished repositories/tags, and support ends are
REVIEW at most; upcoming EOL and routine registry churn are WATCH.
EOL detected never equals ACTION_REQUIRED — that needs inventory.

## Lead time

Upcoming changes carry their warning in days: effective −
first_detected_at, per finding (`core/leadtime.py`). First detection
is the first trustworthy OpenPulse detection of the change —
re-observations never stand in, and an unknown first detection means
no lead-time claim (never estimated). Unknown or already-past
effective dates print nothing — silence, not a number. Temporal
roles are never conflated: published/announcement (source claims),
first detection (our discovery), last observation (confirmation),
effective (applies). Lead times are never averaged, ranked, or
marketed: the metric stays instrumented but unclaimed until
independently measured incidents exist.

### Durable detection ledger

Sweep findings derive first detection from observation history, but
lifecycle and security findings had no persisted history — warning
windows died with the process. Watchlist runs (`openpulse check`)
now record durable first detections under `.openpulse/detections/`
(`core/detections/ledger.py`): one JSON entry per fact, keyed by
stable identity — (project, class, subject, scope) where lifecycle
facts use (project, `EOL`/`EOS`/`DEPRECATION`, sorted cycle versions)
and security facts use (project, CVE id). The store reuses the
observation-history trust model: atomic writes (temp + rename),
per-project OS advisory locks, and (unkeyed) content hashes over
identity and the sighting dates, verified on every read so an
edited entry degrades to unknown instead of being trusted. No hash
chain: an entry is a standalone earliest-witness record, so its own
content hash meets the integrity need, and absence — deleted or
never written — is
indistinguishable from never-detected, which is exactly the
"unknown means unknown" rule. An entry's first sighting is fixed
when it is created: a later stamp never overwrites it, and an earlier
stamp is not taken, because the ledger never witnessed it. Every
stamp must also lie within five minutes of UTC wall-clock time when
it is recorded, so a caller cannot backdate a detection to inflate a
lead time; a stamp outside that bound is refused and nothing is
written (clock trust, finding L7).
Deleting the ledger degrades to per-run behavior — no claims, never
invented dates.

## Research window and freshness

OpenPulse researches the last 12 months (`core/freshness.py`).
Freshness derives from the effective date, never the observation
date: a 2024 EOL re-observed today is background knowledge
(`BACKGROUND`), not news. Findings effective over a year ago sink in
rankings and carry the background label, but stay narrated with full
evidence — freshness demotes and labels, never deletes. Unknown
effective dates are `UNKNOWN` freshness, never assumed old.
Reports segment background explicitly so monthly briefings cannot
present last year's changes as this month's.

## Date semantics

Five temporal roles, never substituted for one another
(`core/freshness.py:_finding_dates`, `core/leadtime.py`):

- Announced — when the upstream project publicly communicated the
  change. Used only with provenance: `official` (NVD/CVE
  publication, OSV publication, KEV catalog addition, GitHub release
  publication) or `unknown`. Inferred dates are marked inferred with
  their provenance retained; without a trustworthy date the report
  shows "Announcement: Unknown" — dates are never fabricated from
  file times, commit dates, scan dates, or report generation dates.
- Effective — when the change takes (or took) effect.
- First detected — when OpenPulse first observed sufficient
  evidence. Re-observations never stand in.
- Last verified — when OpenPulse most recently confirmed the
  evidence (`last_observed_at`, else `observed_at`).
- Reported — the reporting period that included the finding.

## Freshness policy (`core/freshness.py`)

Event-temporal classification is deterministic date arithmetic —
no LLM, no heuristics beyond the documented rules:

- `UPCOMING` — effective date in the future. Announcement age never
  hides a future consequence.
- `NEW` — announced within the recency window and not yet past effect.
- `RECENTLY_UPDATED` — old announcement with a recent first
  detection or verification: the update is treated as new intelligence.
- `ACTIVE` — ongoing dateless conditions, recently verified.
- `EXPIRED` — effective date past with no recent update; moves to
  the Historical appendix, never deleted.
- `UNKNOWN_DATE` — no dates at all; narrates only when
  REVIEW/ACTION-eligible.

The recency window defaults to 90 days (`OPENPULSE_REPORT_FRESHNESS_DAYS`
overrides): three monthly reporting cycles, matching typical OSS
disclosure-to-impact spans. Effective-date rules always take
precedence over the window; a 365-day research window backstops
unknown-announcement cases.

### Bundled events (maintainers)

The curated events shipped with OpenPulse (`CURATED_EVENTS` in
`core/agent_tools.py`) stop clearing dependencies once their newest
evidence is more than 90 days old. The `event-age` workflow runs this
every Monday and fails when an event needs a refresh; it never runs on a
pull request. Run it before each release too:

    python scripts/check_event_age.py

It lists the last day each event can clear a dependency and warns
21 days ahead. It always exits 0. To refresh an event, fetch every cited
source again, correct what changed, and set `fetched_at` only for the
sources fetched. If the registered evaluation replays the event, first
keep the old file unchanged in `evaluation/frozen_events/`.

## Public/internal/debug information boundary

Monthly Markdown reports are website-facing. Every report field is
classified:

| Class | Content | Examples |
|---|---|---|
| PUBLIC | Evidence, sources, dates with provenance, scope, assessment vocabulary, confidence | finding titles, summaries, references, observation/content/chain hashes, `Announced/Effective/First detected/Last verified/Status` lines |
| INTERNAL | Trust machinery legible only with codebase context | analyst names, impact proposals, parser versions, match methods, `_refs`, evidence-link internals, lifecycle states, store paths |
| DEBUG | Diagnostics, never rendered | tracebacks, raw payloads, lock files, credentials (never collected) |

`tests/test_public_report.py` enforces the boundary by token scan.
Assessment and eligibility labels (`PROJECT_CHANGE`, `ACTION`,
`REVIEW`, `WATCH`) are PUBLIC domain vocabulary, defined in the
report Methodology section — not cryptic codes.

## Registry observations

What the registry exposed at time T: repository state, tag→digest
map, content hash (`core/observations/`). Tags are mutable pointers,
never identities. First sighting is a baseline; changes derive only
from observation diffs. History lives in git-ignored local JSON —
portable, no server.

Observations are corruption-detecting without a history key and
tamper-evident (keyed) with one (below): every persisted record carries a
chain hash `H[n] = SHA256(canonical_fields(n) + H[n-1])` over
observation id, source, entity, timestamps, content hash, parser
version, and predecessor link; the first record links to an explicit
`genesis` marker. Histories verify VALID / BROKEN / UNKNOWN —
a broken chain is never diffed against (no findings, no append;
the corrupt predecessor stays on disk as evidence). Sealed records
are frozen; concurrent writers serialize on a per-repository OS advisory lock
(`core/filelock.py`, released by the OS if the holder dies)
with atomic writes, and history is ordered by chain links, never
filenames. Threat model: the chain defeats silent corruption,
partial edits, and fork anomalies. Rollback and downgrade are refused,
never adopted silently: a tip pointer that disagrees with the data
(ROLLBACK), a chained history whose tip is missing
(ROLLBACK_SUSPECTED), and an unchained record after chained ones or an
unkeyed record after keyed ones (DOWNGRADE) all stop diffing and
appending. Only `openpulse observe --rebaseline --reason "..."` accepts
such a history: a rollback is accepted at its current tip, anything
else is moved to a `quarantine-*` folder and restarted, the reason is
logged in `rebaselines.json` (MACed under the history key), and no
change claims cross the re-baseline. A full wipe of the repository's
folder, tip included, still looks like a first run to the store
itself; an anchor kept outside it detects that (below). It does not resist an adversary who
recomputes the whole suffix, unless a history key is set.

Repository observations (v0.20.0) keep GitHub repository facts the same
way: `openpulse observe-github --repo owner/name` records the queried
path and the path GitHub answers with, `archived`, GitHub's license id,
the last push and the default branch, under `github.com/<owner>/<name>/`
in the same store, with the same chain, tip, refusals, re-baseline,
history-key MACs and anchor coverage. A 404 is recorded as `missing`
(deleted, or not visible to the token); any other failure, such as a
rate limit, records nothing, because it is not a fact about the
repository. Paths are stored lower-case, as GitHub's are
case-insensitive. A first observation is a baseline.

Changes come only from two comparable records of one history (never
across a genesis or a re-baseline). A new license id is a
`LICENSE_CHANGE`; archiving is `PROJECT_ARCHIVED`; a new owner is
`OWNERSHIP_CHANGE` (a same-owner rename stays silent, as in the snapshot
rule). Each finding names the window between the two observations,
because the change happened somewhere inside it; `effective_at` is when
OpenPulse first saw it. A license that GitHub stops recognising (none,
`NOASSERTION`) is lost evidence, not a relicense. An unarchive, a 404 and
a restored repository are reported as changes but are not findings: a
404 can mean a token that cannot see the repository. As with registry
changes, `first_detected_at` is published only from a keyed history.

## License changes between releases

npm and PyPI record a license for each release, so a relicense can be
checked without any history of OpenPulse's own (`openpulse
release-license`, `core/release_license.py`). Releases are ordered by
version precedence (semver for npm, PEP 440 for PyPI), not by publish
time, so a backport of an older line never reads as a change back;
prereleases and versions that do not order are left out, and a release
without a usable license is skipped. npm's packument carries every
release's license. PyPI's project document describes only the latest
release, so two releases are compared, and a finding says when the
releases between them were not. PyPI records a license three ways (PEP
639 expression, the free-text field, classifiers); values of different
kinds count as the same license when their text matches and are
otherwise not compared. A change is a `LICENSE_CHANGE` for review, dated
by the publish time of the release that carries the new license: it is
what the publisher declared to the registry, not a reading of the
license file.

## Deprecated and withdrawn packages

Three flags are set by the package's publisher on the registry itself
(`openpulse deprecation`, `core/registry_deprecation.py`): npm's
`deprecated` message, a yanked PyPI release (PEP 592) and the PyPI
classifier "Development Status :: 7 - Inactive". npm is read through
the `latest` version document and, when you name one, your version's;
a deprecation on `latest` covers the package, one only on your version
covers that release, and an empty message is a lifted deprecation. A
PyPI release is yanked when all its files are; every release yanked, or
the inactive classifier on the latest, covers the package. Each flag
is a `DEPRECATION` for review carrying the publisher's message, bounded
and single-line. The registry keeps no date for a flag, so
`effective_at` is empty: OpenPulse knows when it saw the flag, not when
it was set. A classifier is moderate evidence, as it describes the
release it was published with and is rarely kept up to date.

## Evidence rules for change evidence

Each finding from repository history, release licenses and registry
flags states its `confidence` and what it rests on (`evidence_basis`):

- **A difference OpenPulse observed** (`observed_difference`): two
  repository observations, or two releases' declared licenses. One
  credible source: `EMERGING`.
- **The publisher's own statement** (`publisher_statement`): npm's
  `deprecated` and a PyPI yank are set by the publisher on its own
  package: `CONFIRMED`. The Inactive classifier is also the publisher's,
  but describes the release it shipped with: `EMERGING`.
- **GitHub's license id** is a heuristic over the license file. A
  license change it reports becomes `CORROBORATED` only when the
  registry's license for the latest release of one of the project's
  npm or PyPI packages names the new license (case, an SPDX `-only`
  suffix and a trailing "License" ignored; nothing else). A registry
  that still declares the old license leaves the finding `EMERGING`:
  it may simply not have released since.

First detection is recorded where a keyed history proves it (repository
changes); release licenses and registry flags have no history of
OpenPulse's own, so they carry none. Lead time is claimed for
lifecycle events only: a relicense, an archive or a deprecation flag
has no date it takes effect that OpenPulse could have warned ahead of.

A class is claimed only with a verified, replayable case in
`docs/DISCOVERIES.md` (`VERIFIED_CASES`); each finding carries
`support: verified` and its cases, or `support: experimental`. Repository
history is experimental until a real change is observed twice.

With a history key (`OPENPULSE_HISTORY_KEY` or `--history-key-file`,
made by `openpulse history-key generate`), every new observation
record and detection-ledger entry also carries an HMAC-SHA256 under
that key. The observation MAC covers the chain hash and
`first_detected_at`; the ledger MAC covers the entry's content hash.
Histories then verify VALID_KEYED (every MAC verifies), VALID_UNKEYED
(hashes verify, but some record has no MAC), BROKEN or UNKNOWN (a MAC
whose key was not supplied). An edit whose hashes were recomputed
without the key is BROKEN under the key. A keyed history is never
appended to without its key, and records written before the key stay
unkeyed rather than being MACed after the fact. The key never lives in
`.openpulse/`. Rotation keeps retired keys verify-only
(`OPENPULSE_HISTORY_KEYS_PREVIOUS`, `--history-previous-keys-file`): the
first observation written under a new key is a handover record, MACed
by the retired key too, and a ledger rotation log (`rotations.json`,
MACed by both keys) records when each key was retired. After a
handover, a record under the retired key, a key change without a
handover, or a ledger sighting under the retired key dated after its
rotation is BROKEN, so a leaked retired key cannot extend history.

History written before the key is adopted, never re-MACed as if it had
always been keyed. In an observation chain, unkeyed records followed
only by keyed ones verify VALID_KEYED: the first keyed record's chain
hash pins them, and its `observed_at` is the adoption time. A ledger
entry first written without a key gets `adopted_at`, under the MAC, the
next time a keyed run writes it. Nothing before adoption is proved, so
a lead time counts from the later of the first detection and the
adoption: a lower bound, never an overstatement. Lead times in
`digest`, `warnings`, `report` and `check` come only from VALID_KEYED
ledger entries, and a sweep publishes a change's `first_detected_at`
only from VALID_KEYED observation history; without a history key
neither is published, and the output says so.

Deletions that take their own evidence with them (a repository's whole
history folder, a ledger entry, the rotation log) cannot be seen from
inside the store. `openpulse anchor` writes a checkpoint: each
history's tip, record and re-baseline counts, one leaf per ledger entry
(`first_seen`, `adopted_at`) with an RFC 6962 Merkle root, and the
rotation log, MACed under the history key. Kept outside `.openpulse/`
(a git commit, a CI artifact), it is checked with `openpulse verify
--anchor`: an anchored tip no longer in its chain, a wiped history, a
deleted or backdated ledger entry, or a dropped log entry is a
violation; growth after the anchor is not. A re-baseline after the
anchor is a notice only when its log entry verifies under the key.
With a history key, regular anchors stored out of reach, and `verify`
in the schedule, local history is tamper-evident: an edit fails its
MAC, and a rollback or deletion fails the anchor. Without a key, it is
corruption-detecting only.

Every registry-derived finding retains first-class observation
evidence (`observation_evidence`: observation ids, hashes, chain
links, timestamps, the exact diff fact). The public Hub URL is
reader context; the observation identity is the machine evidence.
Diffs are candidate changes with explicit evidence strength
(observed fact: moderate; namespace heuristic: weak) — weak
evidence caps report placement at REVIEW and can never become
ACTION_REQUIRED, however precise the dependency match.

## Image inventories and the tag-vs-digest pinning policy

Container image inventories (`openpulse check --images`, one ref per
line or a simple YAML list) are a deployment-side input: the refs a
team actually runs. Entries map through the same identity semantics
as watchlist refs (`split_image_ref`/`tag_of` in `core/risk/match.py`)
and produce identical verdicts to the same refs via `--watchlist`
— there is no second matching engine.

Identity is digest-aware while inventories name tags, so pinning
forms carry an explicit policy (`tag_vs_digest_policy`):

- **Pinned digests match exactly.** Two refs that pin the same
  digest are the same immutable bytes — AFFECTS_ARTIFACT, the only
  form of exact artifact identity besides tag equality.
- **Different digests of one repository are RELATED, not a
  clearance.** Different bytes, but OCI object levels are not
  recorded: one digest may be an image index and the other one of
  its platform manifests -- the same image. Until levels are
  resolved, digest inequality never clears. Every artifact the event
  names is compared; any equal digest is AFFECTS_ARTIFACT. (A digest
  of a *different repository* is still decisively outside.)
- **A digest on one side and a tag on the other is RELATED, never
  AFFECTS_ARTIFACT and never NOT_AFFECTED.** The refs agree on the
  repository, but a tag can move onto (or away from) the pinned
  digest at any time; the uncertainty is reported, not resolved.
- **Tags match by current registry-scope semantics** (`match.py`),
  unchanged; comparing tags says nothing about bytes.

A moving tag never reports digest-level certainty — enforced by
tests (`tests/test_image_inventory.py`), not just documented.

## Repository inspection coverage (schema 0.5.0, contract v1.1)

A GitHub repository input (`--github-repo`) is read at one pinned
commit; every dependency file is fetched by the blob SHA its tree
declares, and the returned bytes must hash back to that SHA. Each
inspection states `inspection_coverage`: COMPLETE, PARTIAL (with
reasons - a skipped, oversized or unreadable file) or FAILED. Absence
of dependency files under PARTIAL or FAILED coverage is never "no
dependencies": it is an inspection limit, carried on the verdict, in
`check`/`attest` output and in the evidence contract. The same rule
holds inside a file: a manifest that declares dependencies but yields
none must refuse or record skips, never return a silent empty set
(the namespaced pom.xml regression, #112).

Files OpenPulse recognises but cannot read, such as `bun.lockb`,
`pylock.toml`, `gradle.lockfile`, `Gemfile.lock` and `*.fsproj`, are listed as
not inspected, so coverage is PARTIAL (v0.16.0 S1). Only names are matched, so
a file that declares no dependencies is listed too. A `Pipfile` is also listed
unless a `Pipfile.lock` in the same directory covers it, and a
`requirements.in` unless a `requirements.txt` does. A `Gemfile`, `mix.exs`,
`pubspec.yaml` or `Chart.yaml` beside its lockfile is one gap, listed under the
lockfile's name.
A `go.sum` is a list of checksums. It can name versions the build never uses,
so its lines are never read as dependencies. It is covered by the `go.mod` in
the same directory when that file has `go 1.17` or later, because it then lists
indirect modules too. Coverage is PARTIAL, with the reason, when the `go` line
is older or missing, when a `replace` names another module (the build uses that
one, and it is not inspected), or when there is no `go.mod` beside it.
A `.csproj` is never read, because a `Version` in it is a minimum, not a pin.
It is covered by a `packages.lock.json` in the same directory that was read.
Coverage is PARTIAL, with the reason, when there is none, when it was not read,
or when several `.csproj` files share the directory.
Requirements variants (`requirements-*.txt`, `requirements_*.txt`,
`constraints*.txt`, any `.txt` in a `requirements/` directory) are read
with the requirements parser (v0.18.0 S2). A `-r` or `-c` include pulls
in lines from another file: coverage stays COMPLETE only when that file
is itself in the repository and was inspected. An include of a URL, an
absolute path, a path outside the repository or a file that was not
inspected makes coverage PARTIAL and names it. A constraints file is read
as pins: it decides the version of whatever installs those packages.

Every inspection also states what it searched (v0.18.0 S3): the ref and
commit, the file patterns read, the recognised names not read, the
directories skipped with how many files each held, the limits and which
applied, and how many dependency files were found and read. `check` and
`attest` print it as one line, and evidence contract 2.4.0 carries it as
`inspection_coverage.scope`. COMPLETE means complete over that search.

No summary reads as an all-clear over PARTIAL or FAILED coverage
(v0.18.0 S4). Every one that could (`check`, `digest`, `warnings`, the
webhook body, the SARIF notification and the job summary) names what was
not inspected by category, with counts, before the details: unsupported
dependency files, requirements includes not inspected, files over the
size limit, the repository size cap, the file-count cap, a truncated
tree, unsafe paths, Go modules not fully listed, and files that could
not be fetched or parsed. The SARIF run carries them as `inspection_coverage_categories`. `check`'s
closing count says when it is over PARTIAL or FAILED coverage. Whether
`--fail-on` should also fail on PARTIAL by default is open (decision 15);
today that needs `--fail-on-partial`.

Monorepos (v0.18.0 S5): every member is found and read, or listed as not
inspected. `packages/`, the conventional monorepo directory, is searched;
only NuGet's restore folder under it (`packages/<Id>.<version>/`) is
skipped. A `package-lock.json`, `npm-shrinkwrap.json`, `pnpm-lock.yaml`, `yarn.lock` or
`bun.lock` covers the `package.json` in the same directory. When a directory has
both npm files, both are read: npm up to version 11 uses `npm-shrinkwrap.json`,
npm 12 ignores it, and the repository does not always say which npm it uses. It also covers the workspace members it
names itself: npm `packages` keys, pnpm `importers` (`projects` in version 13.0), Bun `workspaces` and Yarn
Berry `workspace:` resolutions. The lockfile must have been read, and must name
that exact directory; a folder layout or a glob such as `packages/*` is never
enough. A Yarn v1 lockfile names no members, so each member's `package.json`
makes coverage PARTIAL there. A `package.json` with neither form of coverage is
listed as not inspected. pnpm and Yarn Berry (v2+)
lockfiles usually don't record which registry a package came from (it is set
in `.npmrc` or `.yarnrc.yml`), so a package from a private default registry
is read as the public npm package of the same name; Yarn v1 records the URL
of each tarball, and anything not from the public registry is skipped. `bun.lock`
records any registry other than the public one, and those packages are skipped. OpenPulse reads `uv.lock` and `Pipfile.lock`
wherever it finds them in the search scope. A Cargo
workspace root is read (`[workspace.dependencies]`, or a note for a
virtual manifest that declares none), as are its members and Cargo.lock.
Poetry projects, Go modules and Maven modules in subdirectories are read
where they are; a Maven version inherited from a parent POM is recorded
as skipped, never guessed.

## Advisory query coverage

`discover` asks OSV about each package by its own ecosystem and name, at
most `--max-packages` (default 500) of them, one request each. A bundle file
is written only for a package with advisories, so `discover` also writes
`_queries.json` into the bundles folder. It lists every package OSV covers
as `queried`, `over_limit` or `failed`. The folder is written even when no
package has an advisory.

Every command that takes `--raw-bundle-dir` for an inventory (`check`,
`digest`, `warnings`, `attest`) compares its packages with that record:

| Package | Reported as | `--strict`, `--fail-on` (`check`, `attest`) | `--fail-on-partial` |
|---|---|---|---|
| Queried, nothing applies | `evaluated, no applicable evidence` | pass | pass |
| Over the limit, query failed, not in the record, or its bundle is missing | not queried or not evaluated, with the reason | **fail** | fail |
| In an ecosystem OSV is not queried for | not queried, with the ecosystem | pass | fail |
| No bundle, in a folder without a record (0.26.0 and earlier, or made by hand) | not recorded whether it was queried | pass | fail |

A gap never changes a relationship. The package stays UNKNOWN, or keeps the
verdict an event gave it, and the reason says its advisories were not
evaluated. It is not in the evidence contract: `attest` states it on stderr,
in SARIF and in the job summary. The record has no freshness bound; each
entry carries the time of its query (`at`). Two lockfiles can be discovered
into one folder: a package keeps its entry until a later run names it.

A package that only shares a name with a project in the catalog (npm
`mongodb`, the Node.js driver, and the MongoDB server) is queried as itself.
Its bundle carries its ecosystem (`npm%3Amongodb.json`) and is never read as
the project's.

## Uncertainty handling

Unknown version → no version claim. Unknown identity → RELATED, not
AFFECTS. Unknown applicability + KEV → REVIEW, not CRITICAL.
Conflicting evidence → visible + blocking for strong actions.

## Limitations — what OpenPulse does not know

- No auto-remediation; not a SAST/SCA replacement.
- English sources first; no private-registry visibility.
- Version comparison is best-effort numeric (exotic schemes → unknown).
- CPE data depends on NVD configuration quality.
- Popularity informs reach, never risk (stars bands, always 🟢).
- `latest` moves constantly — pin digests in production.
- License/support-model changes are curated events for now (Bitnami,
  iText fixtures): no automated license collector exists yet, so the
  pipeline cannot *discover* them — only validate, gate, and match
  them once recorded with evidence.

## Core distinctions (design principles)

- RELATED ≠ AFFECTED — association is not impact.
- AFFECTS_PROJECT ≠ AFFECTS_VERSION — project ties are contextual.
- UNKNOWN ≠ NOT_AFFECTED — unevaluated is not cleared.
- OBSERVATION ≠ CLAIM ≠ EVENT — facts, assertions, and gated
  intelligence are separate layers.
- Detection (what was observed) ≠ assessment (what evidence
  establishes) ≠ recommendation (what to investigate). Recommendations
  never feed back into impact calculations.
- SOURCE SIGNAL ≠ CHANGE ≠ AFFECTED DEPENDENCY ≠ ACTIONABLE
  INTELLIGENCE. A lifecycle date is a signal; a scoped, dated change
  is intelligence; impact requires a dependency.
- Public intelligence (what changed in OSS) ≠ dependency-specific intelligence
  (does it affect my software). Public reports never assert the second.
- MATCH STRENGTH ≠ EVIDENCE STRENGTH — precise identity answers
  "what matches", never "how trustworthy is the claim".
- HEURISTIC DETECTION ≠ AUTHORITATIVE EVIDENCE — discovery leads
  stay capped until confirmed.
- OBSERVED DATE ≠ FIRST DETECTED DATE — re-observation is
  confirmation, not discovery.

## Webhook security boundary (`core/notify.py`)

Digest webhooks POST to operator-supplied URLs, but OpenPulse runs
automated — so delivery enforces an SSRF policy: https by default
(http needs `--webhook-allow-http` opt-in), no credentials in URLs,
every resolved IP checked (loopback, link-local incl. the cloud
metadata range, RFC1918/ULA, CGNAT, multicast, reserved, and named
metadata endpoints all rejected — one blocked address refuses the
whole delivery), redirects never followed, short timeout, bounded
response body, failures never log secrets: delivery errors report the
HTTP status and the scheme + host only, because for Slack/Teams/Discord
incoming webhooks the URL path is the credential, and shared redaction
strips webhook paths, `Bearer` credentials and GitHub/Slack token
shapes. Prefer `OPENPULSE_WEBHOOK_URL` over `--webhook` so the URL
stays out of the process list. DNS is resolved once and the
connection is pinned to the checked addresses (v0.10.0, #242), so a
rebinding resolver cannot steer delivery elsewhere.

With a webhook secret (`OPENPULSE_WEBHOOK_SECRET` or
`--webhook-secret-file`, v0.11.0), every post is signed
(`core/webhook_signing.py`): `X-OpenPulse-Timestamp` (Unix seconds) and
`X-OpenPulse-Signature: v1=<hex>`, an HMAC-SHA256 over
`"<timestamp>." + body` on the exact bytes sent. A receiver verifies
over the raw body in constant time and rejects a timestamp more than
300 seconds from its clock, which bounds replay. The secret is never
printed or stored.

## Alert digest — the first M6 early-warning surface (`core/digest.py`)

`openpulse digest` joins three things that already exist — the
dependency inputs the user just checked, the events the check
ran against, and the durable first-detection ledger `openpulse
check` records into — and renders one ranked briefing: what is
changing in MY software, and by when. It computes nothing new and
stores nothing: it is a read-only projection over the same stores,
so there is no second source of truth to drift.

Rules the digest inherits rather than reinvents:

- **Dependency evidence is required.** An entry exists only for a
  dependency the caller declared with an impact-asserting verdict.
  Public intelligence never implies user impact.
- **Deadlines come from event evidence only.** `days_until_effective`
  is the evidence-declared effective date minus today; an affected
  dependency whose event declares no effective date has no deadline
  to count down to and stays in `check` output, out of the digest.
  The derivation is `core.leadtime.event_effective_day` — the same
  one the evidence contract's dates block pins — not a re-derivation.
- **Lead time is never estimated.** It comes from the ledger's
  `first_seen` for the exact fact (project, class, subject, scope),
  read through the same `durable_fact_from_cause` identity the
  writer uses, so a fact can never be recorded under one identity
  and surfaced under another. No record → no lead-time claim. A
  missing or unreadable entry renders as that statement, never as
  an exception: the digest is a briefing a cron schedule depends on
  rendering.
- **The window is symmetric around today.** Default 90 days each
  way: upcoming deadlines count down, and changes that just became
  effective (days_until_effective negative, rendered with an
  OVERDUE marker) lead the briefing — a weekly digest must not
  drop a change the day it crosses zero. History older than the
  lookback is the monthly report's to narrate.
- **Security findings are excluded on purpose.** They carry CVE
  ids, not event deadlines: a CVE fix is available the moment it
  is published, so there is nothing to count down to. They keep
  their severity and their home in `check` output.
- **Ranking is deterministic and explained.** Soonest effective
  date first, then dependency, then event id — no mystery score,
  no unexplained ordering.

The rendered briefing is two urgency bands (Act this cycle /
Watch), one headline plus an evidence line per entry, and a clean
“nothing upcoming or newly-effective” message for an empty window — which makes
no claim about dependencies outside the window. `--output json`
emits the same entries as structured documents for machine
consumption.

## Verdict decision matrix (`core/risk/check.py`)

AFFECTS_ARTIFACT > AFFECTS_VERSION > AFFECTS_PACKAGE >
NOT_AFFECTED > RELATED > AFFECTS_PROJECT > UNKNOWN.
`affected` is True only for ARTIFACT/VERSION/PACKAGE. The text output
of `check` shows a PACKAGE verdict that rests only on advisories as
"PACKAGE MATCH, version not confirmed"; it is still `affected`. Within one
event, an evaluated negative beats RELATED/UNKNOWN. Across events, a
clearance never outranks an unresolved association: while any cause
is RELATED or AFFECTS_PROJECT, the headline is that cause, not
NOT_AFFECTED (`winning_cause`). UNKNOWN causes ("matches nothing in
this event") do not block a clearance. Every cause stays in
`verdicts`.

**When a negative is admissible.** NOT_AFFECTED requires (1) a
scope the producer *declares* complete (`Scope.exhaustive: true`).
Completeness is opt-in: unspecified means partial, and outside a
partial scope is RELATED. Analysts declare it only where the scope
is the event itself (one release line reaching EOL/EOS, one
repository's distribution or registry change); curated events
declare it explicitly, and a catalogue-wide change is stated with
namespace elements (`docker.io/bitnami/*`), not example images. Each
artifact element has a role. A plain namespace is an *envelope*: it
bounds the affected set, so membership is only RELATED ("possibly in
scope") while exclusion from it is decisive. Every other element is
*exact*, and membership is a positive. Tag predicates make exact
namespace elements expressible: `:<version>` covers version-like tags
(not `latest`) and `:*` every tag, so the Bitnami move is
`docker.io/bitnami/*:<version>` (exact) plus `docker.io/bitnami/*`
(envelope). A named artifact's literal tag establishes that tag only.
Nothing verifies a declaration, but every declaration must record
its basis (`Scope.basis`: definitional, announced, corroborated,
verified); `exhaustive` without a basis never clears. Withdrawn and
superseded events are not evaluated, and an event whose own evidence
contradicts it can associate but never clear. An optional freshness
bound (`as_of`, `max_evidence_age`) turns negatives from events with
older evidence into RELATED. (2) Every scope element evaluated
and decisively excluded, with no early return on the first element.
(3) An identity exclusion ("this ref is another project") resting on
a VERIFIED resolution. A heuristic mapping such as the generic
Bitnami namespace rule is RELATED, never an exclusion, and so is any
unmapped ref that resolves only to itself, whatever its name
(`github.com/etcd-io/etcd` against etcd, or a mirror called
`zzz/kvstore`): its identity is unresolved, not another project. Only
a curated mapping to a different project gives "no association" or an
identity exclusion; the OpenTofu fork, for example, is curated as its
own project so terraform events exclude it. Registry hosts are
canonical before any comparison: `index.docker.io` and
`registry-1.docker.io` are `docker.io`. The match implies a confidence *ceiling*
(ARTIFACT → CONFIRMED, VERSION/NOT_AFFECTED → CORROBORATED, PACKAGE →
EMERGING, project/related → EMERGING/UNVERIFIED, unknown →
UNVERIFIED); the verdict takes the minimum of that ceiling and the
evidence behind the event. NOT_AFFECTED carries the explicit
NOT_AFFECTED assessment (informational/cleared) — a negative is never
combinable with an AFFECTS_* assessment.
