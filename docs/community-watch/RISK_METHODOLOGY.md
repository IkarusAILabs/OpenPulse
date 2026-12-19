# Community Watch: risk methodology

**Status: Phase 1 (decision 26, approved 2026-12-19).** Community Watch makes no risk decision of its own. Whether a dependency is affected is decided by the existing verdict model (`docs/METHODOLOGY.md`, `core/risk/check.py`), unchanged. This page says how Community Watch names, labels and orders what that model found.

## What becomes a finding

One finding is one fact about one dependency in one repository: every cause `check` retained on a verdict, except `UNKNOWN` (no evidence) and `NOT_AFFECTED` (a clearance).

| Fact kind | Fact id | From |
|---|---|---|
| `security` | the advisory id (CVE first, else the OSV id: GHSA, MAL, …) | OSV, through `core.discovery` |
| `lifecycle` | event type and release cycle(s), e.g. `EOL:4.2` | a lifecycle event (EOL, EOS, DEPRECATION, SUPPORT_CHANGE) with a version scope |
| `change` | the event id | a registry or repository change built for the dependency |
| `event` | the event id | any other upstream event |

The naming is the detection ledger's (`durable_fact_from_cause`), applied to every relationship, so a fact keeps its identity when a later run moves it from RELATED to AFFECTS_VERSION.

**Fingerprint:** SHA-256 of the RFC 8785 canonical JSON of repository (lowercase), ecosystem, normalised package name (PEP 503 for PyPI, `group/artifact` for Maven), fact kind and fact id. The version and the commit are recorded but not hashed.

## Separate fields, never one score

| Field | What it says | Never |
|---|---|---|
| Severity | The impact the advisory or event states, copied with its source | Recomputed |
| Exposure | `exact_version_in_lockfile`, `version_declared`, `image_reference` or `not_established`, plus a scope where the format records one. Reachability is always `not_assessed` | A claim that vulnerable code runs |
| Review label | Below | A probability |
| Existing reports | `ARCHITECTURE.md` §5 | Decided from text matches alone |

## Review label

Derived from fields the verdict already carries (`community_watch/records.py: review_label`):

| Label | When |
|---|---|
| **ready_for_review** | AFFECTS_VERSION or AFFECTS_ARTIFACT, an exact version in the inventory, COMPLETE inspection coverage, identity not REVIEW_REQUIRED or UNVERIFIED, and evidence confidence above UNVERIFIED |
| **needs_verification** | RELATED or AFFECTS_PROJECT (an association, not impact); or an affected verdict that fails any condition above (package-level match, no version, PARTIAL coverage, untrusted identity, a single unverified source). Every failed condition is listed |
| **internal_only** | Anything else, and facts OpenPulse never reports as a risk on their own: PROJECT_ARCHIVED, MAJOR_RELEASE, MAINTAINER_CHANGE |

A stale negative is already RELATED in the verdict model (`--max-evidence-age` semantics), so staleness lands in needs_verification without a separate rule.

"Ready for review" means a person should look, not that a report should be filed. Phase 1 reports nothing (`REPORTING_POLICY.md`).

## Order in the review report

1. Review label (ready, needs verification, internal only).
2. Fact kind: lifecycle, change and other events before security advisories, which the project's own tooling (Dependabot, Renovate) is more likely to have reported (CW-D9).
3. Severity as stated: CRITICAL, ACTION, REVIEW, WATCH, INFORMATIONAL, unstated.

## Known limits

- The inventory flattens lockfile entries: direct and transitive, production and development dependencies look alike for most formats (`ASSESSMENT.md` §2). Exposure says "in the lockfile", never "in production".
- Lifecycle findings need a lifecycle event for the dependency. `assess` uses what `discover` produces (repository and registry changes, OSV advisories) plus any curated events passed with `--event`; it does not query endoflife.date per dependency.
- Package names are compared as the verdict model compares them; npm scopes and Go module paths are not canonicalised beyond that.
