"""Finding records, the fingerprint and the review label (CW3, CW5).

A finding record is one dependency fact in one repository, built from the
causes ``core.risk.check`` already retained on each verdict. Nothing here
decides whether a dependency is affected: that stays in the verdict model.
This module only

- names each fact the way the detection ledger does (security advisory id,
  registry or repository change event id, lifecycle event type and release
  cycle), so the same fact keeps one identity across runs and sources;
- fingerprints (repository, ecosystem, package, fact kind, fact id). The
  version and the commit are recorded but left out, so a bump to another
  still-affected version is the same finding, and a re-run is idempotent;
- maps the existing verdict onto a review label
  (``docs/community-watch/RISK_METHODOLOGY.md``). It is not a second
  confidence scale.
"""

from __future__ import annotations

import hashlib
from pathlib import PurePosixPath
from typing import Any

from collectors.errors import strip_unsafe
from core.detections import ledger
from core.entities.catalog import package_name_key
from core.entities.identity import package_trust
from core.github_reader import SUPPORTED_LOCKFILES
from core.jcs import canonicalize
from core.risk.check import DependencyVerdict
from core.schema.models import OSSEvent

READY = "ready_for_review"
NEEDS_VERIFICATION = "needs_verification"
INTERNAL_ONLY = "internal_only"
REVIEW_LABELS = (READY, NEEDS_VERIFICATION, INTERNAL_ONLY)

#: Fact kinds, named as the detection ledger names its finding classes.
SECURITY = ledger.SECURITY
LIFECYCLE = ledger.LIFECYCLE
CHANGE = ledger.CHANGE
EVENT = "event"

_AFFECTED = ("AFFECTS_ARTIFACT", "AFFECTS_VERSION", "AFFECTS_PACKAGE")
_ASSOCIATED = ("RELATED", "AFFECTS_PROJECT")
#: Relationships that make no finding: no evidence, or a clearance.
_NO_FINDING = ("UNKNOWN", "NOT_AFFECTED")
_RANK = {"RELATED": 1, "AFFECTS_PROJECT": 2, "AFFECTS_PACKAGE": 4, "AFFECTS_VERSION": 5,
         "AFFECTS_ARTIFACT": 6}
_UNTRUSTED_IDENTITY = ("REVIEW_REQUIRED", "UNVERIFIED")
#: Facts OpenPulse never reports as a risk on their own (ASSESSMENT.md §4.3).
_CONTEXT_ONLY_EVENTS = ("PROJECT_ARCHIVED", "MAJOR_RELEASE", "MAINTAINER_CHANGE")
MAX_ALIASES = 5
MAX_REASON = 500


def fingerprint(repository: str, ecosystem: str, package: str, fact_kind: str, fact_id: str) -> str:
    """SHA-256 of the canonical JSON (RFC 8785, ``core.jcs``) of the identity."""
    payload = {
        "repository": repository.strip().lower(),
        "ecosystem": ecosystem.strip().lower(),
        "package": package,
        "fact_kind": fact_kind,
        "fact_id": fact_id,
    }
    return "sha256:" + hashlib.sha256(canonicalize(payload)).hexdigest()


def _image_name(ref: str) -> str:
    base = ref.strip().lower().split("@", 1)[0]
    head, _, tail = base.rpartition("/")
    tail = tail.split(":", 1)[0]
    return f"{head}/{tail}" if head else tail


def dependency_key(dep: dict[str, Any]) -> tuple[str, str]:
    """(ecosystem, normalised package) as the fingerprint spells it."""
    if dep.get("kind") == "image":
        return "container", _image_name(str(dep.get("ref") or ""))
    return package_name_key(str(dep.get("ecosystem") or ""), str(dep.get("package") or ""))


def fact_of(cause: dict[str, Any], events_by_id: dict[str, OSSEvent]) -> tuple[str, str] | None:
    """(fact_kind, fact_id) for one retained cause, or None when it names nothing.

    The same naming as ``core.risk.check.durable_fact_from_cause``, but for
    every relationship that makes a finding, so a fact keeps its identity
    when a later run moves it from RELATED to AFFECTS_VERSION.
    """
    event_id = str(cause.get("event_id") or "")
    if not event_id:
        return None
    if cause.get("cause") == "security_vulnerability":
        return SECURITY, event_id
    if event_id.startswith(ledger.CHANGE_EVENT_PREFIXES):
        return CHANGE, event_id
    event_type = str(cause.get("event_type") or "")
    event = events_by_id.get(event_id)
    if event_type in ledger.LIFECYCLE_EVENT_TYPES and event is not None and event.scope:
        versions = sorted({str(v) for v in event.scope.versions or []})
        if versions:
            return LIFECYCLE, f"{event_type}:{','.join(versions)}"
    return EVENT, event_id


def exposure(dep: dict[str, Any]) -> dict[str, Any]:
    """Only what the inventory shows; reachability is never claimed."""
    if dep.get("kind") == "image":
        basis = "image_reference"
    elif PurePosixPath(str(dep.get("path") or "")).name in SUPPORTED_LOCKFILES and dep.get(
        "version"
    ):
        basis = "exact_version_in_lockfile"
    elif dep.get("version"):
        basis = "version_declared"
    else:
        basis = "not_established"
    out: dict[str, Any] = {"basis": basis, "reachability": "not_assessed"}
    if dep.get("scope"):
        out["scope"] = str(dep["scope"])
    return out


def review_label(
    cause: dict[str, Any], dep: dict[str, Any], coverage: str
) -> tuple[str, list[str]]:
    """Map the existing verdict onto a review label, with every reason."""
    relationship = str(cause.get("relationship") or "")
    if relationship in _ASSOCIATED:
        return NEEDS_VERIFICATION, [f"{relationship}: an association, not established impact"]
    if relationship not in _AFFECTED:
        return INTERNAL_ONLY, [f"{relationship or 'no relationship'}: no established impact"]
    if str(cause.get("event_type") or "") in _CONTEXT_ONLY_EVENTS:
        return INTERNAL_ONLY, [f"{cause.get('event_type')}: context, not a risk on its own"]
    reasons = []
    if relationship == "AFFECTS_PACKAGE":
        reasons.append("the affected version is not established (package-level match)")
    if dep.get("kind") != "image" and not dep.get("version"):
        reasons.append("no exact version in the inventory")
    if coverage != "COMPLETE":
        reasons.append(f"repository inspection coverage is {coverage}")
    identity = str(cause.get("identity_status") or "VERIFIED")
    if identity in _UNTRUSTED_IDENTITY:
        reasons.append(f"package identity is {identity}")
    if str(cause.get("evidence_confidence") or "UNVERIFIED") == "UNVERIFIED":
        reasons.append("evidence is a single unverified source")
    if reasons:
        return NEEDS_VERIFICATION, reasons
    return READY, ["affected version, complete coverage, verified identity"]


def _aliases(
    dep: dict[str, Any], fact_id: str, bundles: dict[str, dict[str, Any]]
) -> list[str]:
    """Other ids the advisory is known by (CVE, GHSA, OSV), from its OSV record."""
    if dep.get("kind") != "package":
        return []
    slug = package_trust(str(dep.get("package") or ""), dep.get("ecosystem"))["slug"]
    names: set[str] = set()
    for record in (bundles.get(slug) or {}).get("osv") or []:
        if not isinstance(record, dict):
            continue
        ids = {str(record.get("id") or "")} | {str(a) for a in record.get("aliases") or []}
        if fact_id in ids:
            names |= ids
    names.discard(fact_id)
    names.discard("")
    return sorted(names)[:MAX_ALIASES]


def records_from_verdicts(
    repository: str,
    commit: str,
    deps: list[dict[str, Any]],
    verdicts: list[DependencyVerdict],
    events: list[OSSEvent],
    bundles: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """One record per fingerprint; the strongest cause wins a collision."""
    events_by_id = {event.id: event for event in events}
    by_fingerprint: dict[str, dict[str, Any]] = {}
    for dep, verdict in zip(deps, verdicts, strict=True):
        coverage = verdict.inspection_coverage
        ecosystem, package = dependency_key(dep)
        for cause in verdict.verdicts:
            relationship = str(cause.get("relationship") or "UNKNOWN")
            if relationship in _NO_FINDING:
                continue
            fact = fact_of(cause, events_by_id)
            if fact is None:
                continue
            fact_kind, fact_id = fact
            key = fingerprint(repository, ecosystem, package, fact_kind, fact_id)
            label, label_reasons = review_label(cause, dep, coverage)
            record = {
                "fingerprint": key,
                "repository": repository,
                "commit": commit,
                "dependency": verdict.dependency,
                "ecosystem": ecosystem,
                "package": package,
                "version": dep.get("version"),
                "paths": sorted(
                    {str(p) for p in dep.get("_source_paths") or [dep.get("path")] if p}
                ),
                "fact_kind": fact_kind,
                "fact_id": fact_id,
                "aliases": _aliases(dep, fact_id, bundles) if fact_kind == SECURITY else [],
                "relationship": relationship,
                "match_method": cause.get("match_method"),
                "event_type": cause.get("event_type"),
                "severity": {"value": cause.get("impact"), "source": "advisory or event impact"},
                "exposure": exposure(dep),
                "coverage": {
                    "status": coverage,
                    "reasons": list(verdict.inspection_coverage_reasons),
                },
                "evidence": [str(e) for e in cause.get("evidence") or []],
                "evidence_confidence": cause.get("evidence_confidence"),
                "identity_status": cause.get("identity_status"),
                "reason": strip_unsafe(str(cause.get("reason") or ""))[:MAX_REASON],
                "review_label": label,
                "review_label_reasons": label_reasons,
                "existing": None,
                "state": "detected",
            }
            held = by_fingerprint.get(key)
            if held is None or _RANK.get(relationship, 0) > _RANK.get(held["relationship"], 0):
                by_fingerprint[key] = record
    return sorted(by_fingerprint.values(), key=lambda r: r["fingerprint"])
