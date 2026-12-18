"""Change Analyst — lifecycle/distribution signals from raw collector output.

Pure functions: no network, deterministic. Consumes the raw dicts
produced by collectors (endoflife, registries, github) and emits
finding dicts. Findings are *proposals* — the Evidence Analyst and
the gate in core/evidence/policy.py decide what becomes an OSSEvent.

Every lifecycle finding carries machine-readable scope
(``scope.kind/versions``), a temporal state (``lifecycle_state``:
EFFECTIVE/UPCOMING), and change timestamps (``effective_at``,
``observed_at``). Registry findings additionally carry
``significance`` (low/medium/high) assessed from the observation
itself — never from assumed customer usage. Impact here is the
analyst's proposal; ``core.risk.impact.evaluate_impact`` decides
report eligibility downstream.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from core.endoflife_support import ENDED as SUPPORT_ENDED
from core.endoflife_support import support_state

EOL_WARN_DAYS = 180

#: How a registry finding was detected. ``namespace_heuristic`` fires on
#: naming patterns (e.g. *-legacy holding versioned tags) — useful for
#: discovery, never authoritative evidence. ``registry_observation``
#: records direct probe/diff facts. ``official_distribution_announcement``
#: is reserved for curated official findings (no producer yet).
DETECTION_REGISTRY_OBSERVATION = "registry_observation"
DETECTION_NAMESPACE_HEURISTIC = "namespace_heuristic"
DETECTION_OFFICIAL_ANNOUNCEMENT = "official_distribution_announcement"

#: Evidence strength carried by registry-diff findings. A directly
#: observed probe/diff fact is ``moderate`` — a real fact from one
#: source, not corroboration and not authority. Heuristic detections
#: (namespace patterns) are ``weak``: discovery leads, never evidence.
#: Only official distribution announcements (no producer yet) may be
#: ``strong``. ``core.risk.impact`` caps weak findings at REVIEW.
EVIDENCE_MODERATE = "moderate"
EVIDENCE_WEAK = "weak"
EVIDENCE_STRONG = "strong"

#: Lifecycle temporal states (P1 §8): announced/upcoming vs effective.
STATE_EFFECTIVE = "EFFECTIVE"
STATE_UPCOMING = "UPCOMING"


def _parse_date(value: Any) -> date | None:
    if value is True:
        return date.min  # endoflife.date uses `true` for "already EOL"
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def analyze_endoflife(
    entries: list[dict[str, Any]], today: date | None = None
) -> list[dict[str, Any]]:
    """Map endoflife.date cycles to EOL/EOS findings."""
    today = today or date.today()
    findings = []
    for e in entries:
        if e.get("error") or e.get("skipped"):
            continue
        cycle, product = e.get("cycle"), e.get("product", "?")
        eol = _parse_date(e.get("eol"))
        if eol is not None and eol <= today:
            findings.append(
                {
                    "analyst": "change",
                    "event_type": "EOL",
                    "signal": "lifecycle",
                    "title": f"{product} {cycle} is end-of-life",
                    "summary": f"Cycle {cycle} reached EOL {_lifecycle_when(e.get('eol'))}; "
                    "no further fixes. Plan upgrade or extended support.",
                    "impact": "ACTION",
                    "event_date": str(e.get("eol")),
                    "effective_at": (None if e.get("eol") is True else str(eol)),
                    "observed_at": str(today),
                    "lifecycle_state": STATE_EFFECTIVE,
                    "scope": {
                        "kind": "version",
                        "versions": [str(cycle)],
                        "exhaustive": True,
                        "basis": "definitional",
                    },
                    "affected_versions": [str(cycle)],
                    "affected_artifacts": [],
                    "supporting": [e],
                }
            )
            continue
        if eol is not None and (eol - today).days <= EOL_WARN_DAYS:
            findings.append(
                {
                    "analyst": "change",
                    "event_type": "EOL",
                    "signal": "lifecycle",
                    "title": f"{product} {cycle} EOL approaching ({e.get('eol')})",
                    "summary": f"Cycle {cycle} ends in {(eol - today).days} days. "
                    "Start migration planning now.",
                    "impact": "REVIEW",
                    "event_date": str(e.get("eol")),
                    "effective_at": (None if e.get("eol") is True else str(eol)),
                    "observed_at": str(today),
                    "lifecycle_state": STATE_UPCOMING,
                    "scope": {
                        "kind": "version",
                        "versions": [str(cycle)],
                        "exhaustive": True,
                        "basis": "definitional",
                    },
                    "affected_versions": [str(cycle)],
                    "affected_artifacts": [],
                    "supporting": [e],
                }
            )
        support_status, support = support_state(e.get("support"), today)
        if support_status == SUPPORT_ENDED:
            findings.append(
                {
                    "analyst": "change",
                    "event_type": "EOS",
                    "signal": "support",
                    "title": f"{product} {cycle} ended active support",
                    "summary": f"Active support for cycle {cycle} ended "
                    f"{_support_when(support)}; only security fixes, if any.",
                    "impact": "REVIEW",
                    "event_date": str(e.get("support")),
                    "effective_at": (str(support) if support else None),
                    "observed_at": str(today),
                    "lifecycle_state": STATE_EFFECTIVE,
                    "scope": {
                        "kind": "version",
                        "versions": [str(cycle)],
                        "exhaustive": True,
                        "basis": "definitional",
                    },
                    "affected_versions": [str(cycle)],
                    "affected_artifacts": [],
                    "supporting": [e],
                }
            )
    return findings


def _lifecycle_when(raw: Any) -> str:
    """Human rendering of an endoflife.date date-or-true field."""
    if raw is True:
        return "(date not published)"
    return f"on {raw}"


def _support_when(day: date | None) -> str:
    """Human rendering of an active-support end; a dateless end has none."""
    return f"on {day}" if day else "(date not published)"


def _is_legacy_ns(namespace: str) -> bool:
    """Heuristic marker for a legacy-holding namespace (generic mechanism).

    Matches ``bitnamilegacy``, ``*-legacy``, ``legacy-*``. A naming
    heuristic, not proof — recorded in the finding, never hidden.
    """
    ns = str(namespace or "").lower()
    return "legacy" in ns


def _is_empty_probe(entry: dict[str, Any]) -> bool:
    """True when a probe recorded the mainline serving zero tags.

    The collector emits ``tags_sample: []`` with ``truncated: False``
    only when the registry answered and carried no names (Hub 200 with
    ``count: 0``; the v2 protocol agrees -- docker.io/bitnami/spark,
    2026-10-07). The key must be present and the list empty: an entry
    without ``tags_sample`` is a synthetic/legacy shape, not an
    observed empty mainline, and never a missing-repo claim (that is
    the ``missing`` flag, a 404).
    """
    tags = entry.get("tags_sample")
    return (
        isinstance(tags, list)
        and not tags
        and not entry.get("truncated")
        and not entry.get("missing")
    )


def analyze_registries(
    entries: list[dict[str, Any]], today: date | None = None
) -> list[dict[str, Any]]:
    """Map registry probes to distribution findings.

    Generic engine: for one image name held in two namespaces where one
    side is latest-only and the other (legacy-marked) holds versioned
    tags, the versioned distribution moved behind a new model. Bitnami
    remains the golden scenario proving the generic logic — no
    Bitnami-specific branches below.
    """
    today = today or date.today()
    by_image: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        if e.get("error") or not e.get("repo"):
            continue
        by_image.setdefault(str(e.get("repo")), []).append(e)
    findings = []
    claimed: set[tuple[str | None, str | None]] = set()
    for image, repos in by_image.items():
        mainline = [e for e in repos if e.get("latest_only") or _is_empty_probe(e)]
        legacy = [
            e for e in repos if e.get("has_versioned_tags") and _is_legacy_ns(e.get("namespace"))
        ]
        if mainline and legacy:
            main, old = mainline[0], legacy[0]
            m_ns, o_ns = main.get("namespace"), old.get("namespace")
            if _is_empty_probe(main):
                mainline_state = (
                    f"{m_ns} mainline publishes no tags at all; versioned tags live in {o_ns}"
                )
                mainline_summary = (
                    f"docker.io/{m_ns} answers with an empty tag set while "
                    f"docker.io/{o_ns} holds versioned tags with no updates. "
                    f"Pinned {m_ns}/* references need a migration plan."
                )
            else:
                mainline_state = f"{m_ns} mainline is latest-only; versioned tags live in {o_ns}"
                mainline_summary = (
                    f"docker.io/{m_ns} serves only `latest` while "
                    f"docker.io/{o_ns} holds versioned tags with no updates. "
                    f"Pinned {m_ns}/* references need a migration plan."
                )
            findings.append(
                {
                    "analyst": "change",
                    "event_type": "DISTRIBUTION_CHANGE",
                    "signal": "distribution",
                    "title": mainline_state,
                    "summary": mainline_summary,
                    "impact": "ACTION",
                    "observed_at": str(today),
                    "effective_at": None,
                    "lifecycle_state": STATE_EFFECTIVE,
                    "significance": "high",
                    "detection_method": DETECTION_NAMESPACE_HEURISTIC,
                    "evidence_strength": EVIDENCE_WEAK,
                    "distribution_model_change": True,
                    "scope": {"kind": "project", "versions": []},
                    "affected_versions": ["*"],
                    "affected_artifacts": [
                        {"kind": "docker-image", "ref": f"docker.io/{m_ns}/{image}:<version>"},
                        {"kind": "docker-image", "ref": f"docker.io/{o_ns}/{image}:<version>"},
                    ],
                    "supporting": [main, old],
                }
            )
            claimed.add((m_ns, image))
            claimed.add((o_ns, image))
    for (ns, repo), e in {
        (e.get("namespace"), e.get("repo")): e
        for e in entries
        if not e.get("error") and e.get("repo")
    }.items():
        if (ns, repo) in claimed:
            continue
        ref = f"docker.io/{ns}/{repo}"
        if e.get("latest_only"):
            findings.append(
                {
                    "analyst": "change",
                    "event_type": "DISTRIBUTION_CHANGE",
                    "signal": "distribution",
                    "title": f"{ns}/{repo} publishes latest-only tags",
                    "summary": "Only the `latest` tag is published; version "
                    "pinning is impossible. Avoid in production.",
                    "impact": "WATCH",
                    "observed_at": str(today),
                    "effective_at": None,
                    "lifecycle_state": STATE_EFFECTIVE,
                    "significance": "medium",
                    "detection_method": DETECTION_REGISTRY_OBSERVATION,
                    "evidence_strength": EVIDENCE_MODERATE,
                    "scope": {
                        "kind": "artifact",
                        "artifacts": [ref],
                        "exhaustive": True,
                        "basis": "definitional",
                    },
                    "affected_versions": ["*"],
                    "affected_artifacts": [{"kind": "docker-image", "ref": f"{ref}:<version>"}],
                    "supporting": [e],
                }
            )
        if e.get("missing"):
            findings.append(
                {
                    "analyst": "change",
                    "event_type": "REGISTRY_CHANGE",
                    "signal": "distribution",
                    "title": f"{ns}/{repo} missing from registry",
                    "summary": "Repository not found — possible removal or rename. "
                    "Verify pulls and mirrors before treating this as removal.",
                    "impact": "REVIEW",
                    "observed_at": str(today),
                    "effective_at": None,
                    "lifecycle_state": STATE_EFFECTIVE,
                    "significance": "high",
                    "detection_method": DETECTION_REGISTRY_OBSERVATION,
                    "evidence_strength": EVIDENCE_MODERATE,
                    "scope": {
                        "kind": "artifact",
                        "artifacts": [ref],
                        "exhaustive": True,
                        "basis": "definitional",
                    },
                    "affected_versions": ["*"],
                    "affected_artifacts": [{"kind": "docker-image", "ref": ref}],
                    "supporting": [e],
                }
            )
    return findings


def analyze_github_meta(
    entries: list[dict[str, Any]], today: date | None = None
) -> list[dict[str, Any]]:
    """Repository metadata rules: archived repos, license visibility,
    ownership drift.

    Ownership drift compares the queried path (`repo`) with the API's
    actual path (`full_name`): a changed owner means the project moved
    (transfer or org rename) and recorded identity may be stale. A
    same-owner rename is routine and stays silent; archived findings
    still fire independently.
    """
    today = today or date.today()
    findings = []
    for e in entries:
        if e.get("error") or e.get("skipped") or e.get("kind") != "repo_meta":
            continue
        if e.get("archived"):
            findings.append(
                {
                    "analyst": "change",
                    "event_type": "PROJECT_ARCHIVED",
                    "signal": "lifecycle",
                    "title": f"{e.get('repo')} is archived on GitHub",
                    "summary": "The repository is read-only; no fixes will "
                    f"land. Last push {e.get('pushed_at')}. Teams depending "
                    "on it may need to migrate.",
                    "impact": "ACTION",
                    "observed_at": str(today),
                    "effective_at": None,
                    "lifecycle_state": STATE_EFFECTIVE,
                    "significance": "high",
                    "scope": {"kind": "project", "versions": []},
                    "affected_versions": ["*"],
                    # The archived repository is the observed thing: every
                    # reference to its path (a go.mod require, a remote)
                    # now names a read-only source. Scheme-free, the form
                    # manifests record, as for ownership drift below.
                    "affected_artifacts": [
                        {"kind": "source-repository", "ref": f"github.com/{e.get('repo')}"}
                    ]
                    if e.get("repo")
                    else [],
                    "supporting": [e],
                }
            )
        drift = _ownership_drift(e)
        if drift is not None:
            old, new = drift
            findings.append(
                {
                    "analyst": "change",
                    "event_type": "OWNERSHIP_CHANGE",
                    "signal": "ownership",
                    "title": f"{old} moved to {new} on GitHub",
                    "summary": f"Repository ownership changed from {old.split('/')[0]} "
                    f"to {new.split('/')[0]}. Recorded identity may be stale; "
                    "verify package registries and docs followed the move.",
                    "impact": "REVIEW",
                    "observed_at": str(today),
                    "effective_at": None,
                    "lifecycle_state": STATE_EFFECTIVE,
                    "significance": "medium",
                    "detection_method": "repository_observation",
                    "evidence_strength": EVIDENCE_MODERATE,
                    "scope": {"kind": "project", "versions": []},
                    "affected_versions": ["*"],
                    # The moved repository is the affected thing: every
                    # recorded reference to the old path -- go.mod
                    # requires, docs, CI checkout URLs -- now names a
                    # redirect, not a first-party source. The ref is
                    # scheme-free because that is the form manifests
                    # and remotes record (normalize_ref no longer
                    # collapses a scheme, but `https://github.com/x`
                    # and `github.com/x` would still be two identities).
                    # Naming the old path satisfies
                    # the gate's OWNERSHIP_CHANGE requirement that the
                    # finding state what moved -- and keeps the
                    # destination path a non-match, which is the whole
                    # discrimination this event exists to make.
                    "affected_artifacts": [
                        {"kind": "source-repository", "ref": f"github.com/{old}"}
                    ],
                    "supporting": [e],
                }
            )
    return findings


def _ownership_drift(entry: dict[str, Any]) -> tuple[str, str] | None:
    """(queried, actual) when the owner changed; None otherwise (including
    same-owner renames and missing actual paths). Case-insensitive."""
    queried = str(entry.get("repo") or "").strip()
    actual = str(entry.get("full_name") or "").strip()
    if not queried or not actual or "/" not in queried or "/" not in actual:
        return None
    if queried.lower() == actual.lower():
        return None
    if queried.split("/")[0].lower() == actual.split("/")[0].lower():
        return None  # same-owner rename: routine, stays silent
    return (queried, actual)


#: How a repository-history finding was detected: two comparable records
#: of OpenPulse's own GitHub repository history (v0.20.0 C2).
DETECTION_REPOSITORY_HISTORY = "repository_history"

#: Repository change type -> (event_type, impact, significance). Changes
#: that are not here are reported as changes, never as findings: an
#: unarchived repository, a 404 (it can be a token that cannot see the
#: repository), and a license GitHub stopped or started recognising.
REPOSITORY_CHANGE_RULES = {
    "license_changed": ("LICENSE_CHANGE", "REVIEW", "high"),
    "archived": ("PROJECT_ARCHIVED", "REVIEW", "high"),
    "moved": ("OWNERSHIP_CHANGE", "REVIEW", "medium"),
}
#: The same signals as the snapshot rules use for these event types.
_REPOSITORY_SIGNAL = {
    "LICENSE_CHANGE": "license",
    "PROJECT_ARCHIVED": "lifecycle",
    "OWNERSHIP_CHANGE": "ownership",
}


def _repository_title(change: dict[str, Any], path: str) -> tuple[str, str]:
    kind, before, after = change.get("type"), change.get("previous"), change.get("current")
    between = (
        f"Between {change.get('previous_observed_at')} and {change.get('observed_at')} "
        "(the two observations that show it)"
    )
    if kind == "license_changed":
        return (
            f"{path} changed its license from {before} to {after} on GitHub",
            f"{between}, GitHub's license id for the repository changed from {before} to "
            f"{after}. GitHub detects licenses from the license file; check the project's "
            "own announcement and the license of the release you use.",
        )
    if kind == "archived":
        return (
            f"{path} was archived on GitHub",
            f"{between}, the repository became read-only; no fixes will land. Teams "
            "depending on it may need to migrate.",
        )
    return (
        f"{before} moved to {after} on GitHub",
        f"{between}, the repository's owner changed from {str(before).split('/')[0]} to "
        f"{str(after).split('/')[0]}. Recorded identity may be stale; verify package "
        "registries and docs followed the move.",
    )


def analyze_repository_changes(
    changes: list[dict[str, Any]], today: date | None = None
) -> list[dict[str, Any]]:
    """Repository history changes (``core.observations.repository``) -> findings.

    Only a change between two comparable records of one history becomes a
    finding, and it carries both records as its evidence. ``effective_at``
    is when OpenPulse first saw the change, not when it happened upstream:
    the change happened between the two observations, which the finding
    names. ``first_detected_at`` comes from the history, and only from a
    keyed one. The archived and moved findings name the same artifact as the
    snapshot rules in ``analyze_github_meta``.
    """
    today = today or date.today()
    findings = []
    for c in changes:
        if not isinstance(c, dict):
            continue
        rule = REPOSITORY_CHANGE_RULES.get(str(c.get("type", "")))
        if not rule:
            continue
        event_type, impact, significance = rule
        path = f"{c.get('namespace')}/{c.get('repository')}"
        # A move names the old path: the recorded references that now redirect.
        ref = f"github.com/{c.get('previous') if c.get('type') == 'moved' else path}"
        title, summary = _repository_title(c, path)
        observed = str(c.get("observed_at") or today)
        url = f"https://github.com/{c.get('current') if c.get('type') == 'moved' else path}"
        findings.append(
            {
                "analyst": "change",
                "event_type": event_type,
                "signal": _REPOSITORY_SIGNAL[event_type],
                "title": title,
                "summary": summary,
                "impact": impact,
                "significance": significance,
                "detection_method": DETECTION_REPOSITORY_HISTORY,
                "evidence_strength": EVIDENCE_MODERATE,
                "confidence": "EMERGING",
                "evidence_basis": BASIS_OBSERVED_DIFFERENCE,
                "observed_at": str(today),
                "first_detected_at": c.get("first_detected_at"),
                "effective_at": observed,
                "lifecycle_state": STATE_EFFECTIVE,
                "scope": {"kind": "project", "versions": []},
                "affected_versions": ["*"],
                "affected_artifacts": [{"kind": "source-repository", "ref": ref}],
                "references": [url],
                "observation_evidence": {
                    "observation_id": c.get("current_observation_id"),
                    "source": "github",
                    "source_url": url,
                    "observed_at": observed,
                    "content_hash": c.get("current_hash"),
                    "chain_hash": c.get("current_chain"),
                    "parser_version": c.get("parser_version"),
                    "previous_observation_id": c.get("previous_observation_id"),
                    "previous_observation_hash": c.get("previous_chain") or c.get("previous_hash"),
                    "previous_observed_at": c.get("previous_observed_at"),
                    "previous_content_hash": c.get("previous_hash"),
                    "fact": {
                        "type": c.get("type"),
                        "repository": f"github.com/{path}",
                        "previous": c.get("previous"),
                        "current": c.get("current"),
                    },
                },
                "supporting": [c],
            }
        )
    return [with_support(f) for f in findings]


def _artifact_refs(finding: dict[str, Any]) -> set[str]:
    return {
        str(a.get("ref", "")).lower()
        for a in finding.get("affected_artifacts") or []
        if isinstance(a, dict)
    }


def replace_snapshot_duplicates(
    items: list[dict[str, Any]], history_findings: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Items without the snapshot findings a history finding restates.

    ``analyze_github_meta`` reports "archived" and "moved" from the current
    snapshot on every run; the repository history reports the same fact on
    the run it changed, with when it was first seen and both observations
    as evidence. Where both name the same event type and repository, the
    history finding is kept and the snapshot one dropped. Never mutates
    ``items``.
    """
    seen = {
        (f.get("event_type"), ref)
        for f in history_findings
        if f.get("detection_method") == DETECTION_REPOSITORY_HISTORY
        for ref in _artifact_refs(f)
    }
    if not seen:
        return items
    kept = []
    for item in items:
        findings = [
            f
            for f in item.get("findings", [])
            if f.get("detection_method") == DETECTION_REPOSITORY_HISTORY
            or not any((f.get("event_type"), ref) in seen for ref in _artifact_refs(f))
        ]
        kept.append({**item, "findings": findings})
    return kept


#: How a release-license finding was detected: the licenses a package
#: registry records for two releases (v0.20.0 C3).
DETECTION_RELEASE_METADATA = "registry_release_metadata"

_REGISTRY_PAGES = {
    "npm": "https://www.npmjs.com/package/{name}/v/{version}",
    "PyPI": "https://pypi.org/project/{name}/{version}/",
}


def analyze_release_license_changes(
    result: dict[str, Any], today: date | None = None
) -> list[dict[str, Any]]:
    """Release license transitions (``core.release_license.check``) -> findings.

    One LICENSE_CHANGE per transition, placed for review. ``effective_at`` is
    the publish time of the release that carries the new license. When the
    releases between the two compared were not read (PyPI), the finding says
    the change happened somewhere after the earlier one, at the latest by the
    later one. Nothing is found for a check that was not performed.
    """
    today = today or date.today()
    if not isinstance(result, dict) or result.get("status") != "COMPARED":
        return []
    eco, name, purl = result.get("ecosystem"), result.get("name"), result.get("purl")
    findings = []
    for t in result.get("transitions") or []:
        before, after = t.get("from_license"), t.get("to_license")
        old, new = t.get("from_version"), t.get("to_version")
        if t.get("between_compared"):
            title = f"{name} ({eco}) changed its license from {before} to {after} in {new}"
            when = (
                f"Release {new} is the first, by version, to carry {after}; "
                f"{old} carried {before}."
            )
        else:
            title = f"{name} ({eco}) changed its license from {before} to {after} by {new}"
            when = (
                f"{old} carried {before} and {new} carries {after}; the releases in between "
                f"were not compared, so the change is somewhere after {old}, at the latest in "
                f"{new}."
            )
        page = _REGISTRY_PAGES.get(str(eco), "").format(name=name, version=new)
        findings.append(
            {
                "analyst": "change",
                "event_type": "LICENSE_CHANGE",
                "signal": "license",
                "title": title,
                "summary": f"{when} This is the license the publisher declared to the "
                "registry; check the project's own announcement and the license file of the "
                "release you use before relying on it.",
                "impact": "REVIEW",
                "significance": "high",
                "detection_method": DETECTION_RELEASE_METADATA,
                "evidence_strength": EVIDENCE_MODERATE,
                "confidence": "EMERGING",
                "evidence_basis": BASIS_OBSERVED_DIFFERENCE,
                "observed_at": str(today),
                "first_detected_at": None,
                "effective_at": t.get("published"),
                "lifecycle_state": STATE_EFFECTIVE,
                "scope": {"kind": "package", "packages": [purl], "versions": []},
                "affected_versions": ["*"],
                "affected_artifacts": [{"kind": "package", "ref": purl}],
                "references": [page] if page else [],
                "registry_evidence": {
                    "source": "registry.npmjs.org" if eco == "npm" else "pypi.org",
                    "package": purl,
                    "from_version": old,
                    "to_version": new,
                    "from_license": before,
                    "to_license": after,
                    "published": t.get("published"),
                    "between_compared": bool(t.get("between_compared")),
                    "releases_compared": result.get("releases_compared"),
                },
                "supporting": [t],
            }
        )
    return [with_support(f) for f in findings]


#: How a deprecation finding was detected: a flag the publisher set on the
#: package registry (v0.20.0 C4).
DETECTION_REGISTRY_FLAG = "registry_publisher_flag"

_DEPRECATION_PAGES = {
    "npm": "https://www.npmjs.com/package/{name}/v/{version}",
    "PyPI": "https://pypi.org/project/{name}/{version}/",
}


def analyze_deprecations(result: dict[str, Any], today: date | None = None) -> list[dict[str, Any]]:
    """Publisher flags (``core.registry_deprecation.check``) -> DEPRECATION findings.

    One finding per flag, placed for review. A package-level flag (npm's
    ``latest`` deprecated, a PyPI project declaring itself inactive, or
    every release yanked) covers every version; a version-level flag
    covers only the release you named. The registry records no date for
    a flag, so ``effective_at`` is left empty: OpenPulse knows when it saw
    the flag, not when it was set. Nothing is found for a check that was
    not performed.
    """
    from core import registry_deprecation as rd

    today = today or date.today()
    if not isinstance(result, dict) or result.get("status") != rd.CHECKED:
        return []
    eco, name, purl = result.get("ecosystem"), result.get("name"), result.get("purl")
    findings = []
    for flag in result.get("flags") or []:
        kind, level, version, text = (
            flag.get("kind"),
            flag.get("level"),
            flag.get("version"),
            flag.get("message"),
        )
        package_wide = level == rd.PACKAGE
        quoted = f" The publisher's message: \"{text}\"" if text else ""
        if kind == rd.NPM_DEPRECATED:
            subject = f"{name} (npm)" if package_wide else f"{name} {version} (npm)"
            title = f"{subject} is deprecated by its publisher"
            what = (
                f"The release npm installs by default ({version}) carries the publisher's "
                "deprecation, so npm warns on every install."
                if package_wide
                else f"Release {version} carries the publisher's deprecation; the latest "
                f"release ({result.get('latest')}) does not."
            )
            strength = EVIDENCE_STRONG
        elif kind == rd.PYPI_YANKED:
            title = f"{name} {version} (PyPI) was yanked by its publisher"
            what = (
                f"Every release of {name} is yanked, the latest ({version}) included."
                if package_wide
                else f"Release {version} is yanked (PEP 592): installers skip it unless it "
                f"is pinned exactly. The latest release is {result.get('latest')}."
            )
            strength = EVIDENCE_STRONG
        elif kind == rd.PYPI_INACTIVE:
            title = f"{name} (PyPI) declares itself inactive"
            what = (
                f"The latest release ({version}) carries the classifier "
                f"\"{rd.INACTIVE_CLASSIFIER}\": the publisher says the project is no "
                "longer developed."
            )
            # A classifier describes the release it was published with; it is
            # the publisher's statement, but not one kept up to date.
            strength = EVIDENCE_MODERATE
        else:
            continue
        versions = [] if package_wide else [version]
        page = _DEPRECATION_PAGES.get(str(eco), "").format(name=name, version=version)
        findings.append(
            {
                "analyst": "change",
                "event_type": "DEPRECATION",
                "signal": "lifecycle",
                "title": title,
                "summary": f"{what}{quoted} This is what the publisher declared on the "
                "registry; check the project's own announcement for the reason and any "
                "replacement before acting on it.",
                "impact": "REVIEW",
                "significance": "high" if package_wide else "medium",
                "detection_method": DETECTION_REGISTRY_FLAG,
                "evidence_strength": strength,
                "confidence": "CONFIRMED" if strength == EVIDENCE_STRONG else "EMERGING",
                "evidence_basis": BASIS_PUBLISHER_STATEMENT,
                "observed_at": str(today),
                "first_detected_at": None,
                "effective_at": None,
                "lifecycle_state": STATE_EFFECTIVE,
                "scope": {"kind": "package", "packages": [purl], "versions": versions},
                "affected_versions": versions or ["*"],
                "affected_artifacts": [{"kind": "package", "ref": purl}],
                "references": [page] if page else [],
                "registry_evidence": {
                    "source": "registry.npmjs.org" if eco == "npm" else "pypi.org",
                    "package": purl,
                    "flag": kind,
                    "level": level,
                    "version": version,
                    "latest": result.get("latest"),
                    "message": text,
                },
                "supporting": [flag],
            }
        )
    return [with_support(f) for f in findings]


# --- Verified cases before support is claimed (v0.20.0 C6) ------------------------------

#: Each Phase 14 detection class and the verified, replayable cases in
#: docs/DISCOVERIES.md that back it. A class with none ships as
#: experimental and its findings say so; ``tests/test_discoveries.py``
#: replays every case named here.
VERIFIED_CASES: dict[str, tuple[str, ...]] = {
    "repository_history": (),
    "release_license:npm": ("Case 11",),
    "release_license:PyPI": ("Case 12",),
    "npm_deprecated": ("Case 13", "Case 14"),
    "pypi_yanked": ("Case 15",),
    "pypi_inactive": ("Case 16",),
}

SUPPORT_VERIFIED = "verified"
SUPPORT_EXPERIMENTAL = "experimental"


def support_class(finding: dict[str, Any]) -> str | None:
    """The Phase 14 detection class of one finding, or None for any other finding."""
    method = finding.get("detection_method")
    if method == DETECTION_REPOSITORY_HISTORY:
        return "repository_history"
    evidence = finding.get("registry_evidence") or {}
    if method == DETECTION_RELEASE_METADATA:
        npm = evidence.get("source") == "registry.npmjs.org"
        return "release_license:" + ("npm" if npm else "PyPI")
    if method == DETECTION_REGISTRY_FLAG:
        return str(evidence.get("flag"))
    return None


def with_support(finding: dict[str, Any]) -> dict[str, Any]:
    """The finding with its support status: verified by named cases, or experimental."""
    cls = support_class(finding)
    if cls is None:
        return finding
    cases = list(VERIFIED_CASES.get(cls, ()))
    result = dict(finding, support=SUPPORT_VERIFIED if cases else SUPPORT_EXPERIMENTAL)
    result["verified_cases"] = cases
    if not cases:
        result["summary"] = (
            f"{finding.get('summary', '')} Experimental: no verified case of this detection "
            "yet (docs/DISCOVERIES.md)."
        )
    return result


# --- Evidence rules for change evidence beyond lifecycle (v0.20.0 C5) -----------------
#
# What a finding's confidence rests on, stated on the finding itself:
#
# - a difference OpenPulse observed (two repository observations, or two
#   releases' declared licenses) is one credible source: EMERGING;
# - a flag the publisher set on the registry (npm ``deprecated``, a PyPI
#   yank) is the publisher's own statement about its package: CONFIRMED;
#   a classifier describes the release it shipped with and is rarely kept
#   up to date, so it stays EMERGING;
# - GitHub's license id is a heuristic over the license file: a license
#   change it reports is CORROBORATED only when the registry's license for
#   one of the project's packages agrees with the new license
#   (``corroborate_repository_license``).

#: Basis of a finding's confidence.
BASIS_OBSERVED_DIFFERENCE = "observed_difference"
BASIS_PUBLISHER_STATEMENT = "publisher_statement"

_LICENSE_SUFFIXES = ("-only", " license")


def same_license(a: Any, b: Any) -> bool:
    """Two license values that name the same license, compared conservatively.

    Case, spacing, outer parentheses, an SPDX ``-only`` suffix and a trailing
    "License" are ignored; nothing else is (``Apache-2.0`` and "Apache
    Software License" do not agree).
    """

    def norm(value: Any) -> str:
        text = " ".join(str(value or "").casefold().split())
        if text.startswith("(") and text.endswith(")") and text.count("(") == 1:
            text = text[1:-1].strip()
        for suffix in _LICENSE_SUFFIXES:
            if text.endswith(suffix):
                text = text[: -len(suffix)].strip()
        return text

    left, right = norm(a), norm(b)
    return bool(left) and left == right


def corroborate_repository_license(
    finding: dict[str, Any], registry_licenses: list[dict[str, Any]]
) -> dict[str, Any]:
    """A GitHub license change, checked against the registry's licenses (C5).

    ``registry_licenses``: ``{"purl", "license"}`` for the project's packages,
    the license the registry declares for the latest release. Agreement with
    the new license makes the finding CORROBORATED (two independent sources:
    the repository's license file and the publisher's declaration). Anything
    else leaves it EMERGING and says what the registry declares: a registry
    lagging behind until the next release is normal, not a contradiction.
    Other findings are returned unchanged.
    """
    if (
        finding.get("event_type") != "LICENSE_CHANGE"
        or finding.get("detection_method") != DETECTION_REPOSITORY_HISTORY
    ):
        return finding
    new = ((finding.get("observation_evidence") or {}).get("fact") or {}).get("current")
    declared = [
        {"purl": r.get("purl"), "license": r.get("license")}
        for r in registry_licenses or []
        if isinstance(r, dict) and r.get("license")
    ]
    agreeing = [r for r in declared if same_license(r["license"], new)]
    result = dict(finding)
    result["registry_agreement"] = {
        "license": new,
        "agreeing": agreeing,
        "declared": declared,
    }
    if agreeing:
        result["confidence"] = "CORROBORATED"
        result["evidence_strength"] = EVIDENCE_STRONG
        names = ", ".join(str(r["purl"]) for r in agreeing)
        result["summary"] = (
            f"{finding.get('summary', '')} The registry agrees: {names} declares {new}."
        )
    elif declared:
        found = "; ".join(f"{r['purl']} declares {r['license']}" for r in declared)
        result["summary"] = (
            f"{finding.get('summary', '')} The registry does not agree yet ({found}): "
            "GitHub's license detection alone is a heuristic."
        )
    return result


#: Diff type -> (event_type, impact, significance, template).
#: Significance is assessed from the observation itself (P1 §12):
#: a moved `latest` digest is routine registry churn (low); a vanished
#: versioned tag needs usage context to matter (medium); a vanished
#: repository is a high-significance candidate that still needs
#: confirmation (impact REVIEW, never automatic ACTION).
DIFF_RULES = {
    "tag_disappeared": (
        "DISTRIBUTION_CHANGE",
        "REVIEW",
        "high",
        "Tag `{tag}` disappeared from {ns}/{repo}",
    ),
    "tag_appeared": (
        "DISTRIBUTION_CHANGE",
        "WATCH",
        "low",
        "Tag `{tag}` appeared in {ns}/{repo}",
    ),
    "tag_digest_changed": (
        "DISTRIBUTION_CHANGE",
        "WATCH",
        "low",
        "Digest behind `{tag}` changed in {ns}/{repo} — republished under the same name",
    ),
    "latest_moved": (
        "DISTRIBUTION_CHANGE",
        "WATCH",
        "low",
        "`latest` in {ns}/{repo} now resolves to a new digest — pin digests in production",
    ),
    "repo_missing": (
        "REGISTRY_CHANGE",
        "REVIEW",
        "high",
        "{ns}/{repo} disappeared from the registry",
    ),
    "repo_restored": (
        "REGISTRY_CHANGE",
        "INFORMATIONAL",
        "low",
        "{ns}/{repo} reappeared in the registry",
    ),
}


def analyze_diffs(changes: list[dict[str, Any]], today: date | None = None) -> list[dict[str, Any]]:
    """Detected observation diffs -> findings (no diff, no finding).

    Every finding retains first-class observation evidence: the exact
    diff fact plus the immutable identity (ids, hashes, timestamps)
    of both observations behind it. The public URL is context for
    readers; the observation identity is the evidence for machines.
    """
    today = today or date.today()
    findings = []
    for c in changes:
        if not isinstance(c, dict):
            continue
        rule = DIFF_RULES.get(str(c.get("type", "")))
        if not rule:
            continue
        event_type, impact, significance, template = rule
        ns, repo = c.get("namespace", "?"), c.get("repository", "?")
        observed = str(c.get("observed_at") or today)
        ref = f"docker.io/{ns}/{repo}:{c.get('tag', '')}".rstrip(":")
        findings.append(
            {
                "analyst": "change",
                "event_type": event_type,
                "signal": "distribution",
                "title": template.format(tag=c.get("tag"), ns=ns, repo=repo),
                "summary": f"Observed {c.get('type')} at {observed}.",
                "impact": impact,
                "significance": significance,
                "detection_method": DETECTION_REGISTRY_OBSERVATION,
                "evidence_strength": EVIDENCE_MODERATE,
                "observed_at": str(today),
                "first_detected_at": c.get("first_detected_at"),
                "effective_at": observed,
                "lifecycle_state": STATE_EFFECTIVE,
                "scope": {
                    "kind": "artifact",
                    "artifacts": [ref],
                    "exhaustive": True,
                    "basis": "definitional",
                },
                "affected_versions": ["*"],
                "affected_artifacts": [{"kind": "docker-image", "ref": ref}],
                "references": [f"https://hub.docker.com/r/{ns}/{repo}/tags"],
                "observation_evidence": {
                    "observation_id": c.get("current_observation_id"),
                    "source": "docker-hub",
                    "source_url": f"https://hub.docker.com/r/{ns}/{repo}/tags",
                    "observed_at": observed,
                    "content_hash": c.get("current_hash"),
                    "chain_hash": c.get("current_chain"),
                    "parser_version": c.get("parser_version"),
                    "previous_observation_id": c.get("previous_observation_id"),
                    "previous_observation_hash": c.get("previous_chain") or c.get("previous_hash"),
                    "previous_observed_at": c.get("previous_observed_at"),
                    "previous_content_hash": c.get("previous_hash"),
                    "fact": {
                        "type": c.get("type"),
                        "image": f"docker.io/{ns}/{repo}",
                        "tag": c.get("tag"),
                        "previous_digests": c.get("previous"),
                        "current_digests": c.get("current"),
                        "tags_present": c.get("tags_present") or [],
                    },
                },
                "supporting": [c],
            }
        )
    return findings


def analyze_support_change(
    entries: list[dict[str, Any]], today: date | None = None
) -> list[dict[str, Any]]:
    """Map support model change signals to SUPPORT_CHANGE findings.

    Detects when a project changes its support model, e.g., community edition
    losing feature updates, production use requiring paid subscription.
    """
    today = today or date.today()
    findings = []
    for e in entries:
        if e.get("error") or e.get("skipped") or e.get("kind") != "support_change":
            continue
        product = e.get("product", "?")
        version = e.get("version", "?")
        effective = e.get("effective_date")
        effective_date = None
        if isinstance(effective, str):
            try:
                effective_date = date.fromisoformat(effective.strip())
            except ValueError:
                pass
        elif effective is True:
            effective_date = date.min
        findings.append(
            {
                "analyst": "change",
                "event_type": "SUPPORT_CHANGE",
                "signal": "support",
                "title": (
                    f"{product} {version} support model changed: "
                    "community edition loses features"
                ),
                "summary": (
                    f"{product} {version} community edition no longer receives feature updates; "
                    f"production use requires paid subscription. "
                    f"Effective {_lifecycle_when(effective)}."
                ),
                "impact": "ACTION",
                "event_date": str(e.get("effective_date") or "unknown"),
                "effective_at": str(effective_date) if effective_date else None,
                "observed_at": str(today),
                "lifecycle_state": (
                    "EFFECTIVE" if effective_date and effective_date <= today else "UPCOMING"
                ),
                "scope": {
                    "kind": "version",
                    "versions": [str(version)],
                    "exhaustive": True,
                    "basis": "definitional",
                },
                "affected_versions": [str(version)],
                "affected_artifacts": [],
                "supporting": [e],
            }
        )
    return findings


def analyze_package_removal(
    entries: list[dict[str, Any]], today: date | None = None
) -> list[dict[str, Any]]:
    """Map package removal signals to PACKAGE_REMOVAL findings."""
    today = today or date.today()
    # Group entries by project to avoid duplicate findings
    by_project: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        if e.get("error") or e.get("skipped") or e.get("kind") != "package_removal":
            continue
        project = e.get("project", "?")
        by_project.setdefault(project, []).append(e)

    findings = []
    for project, project_entries in by_project.items():
        # Merge versions from all entries
        all_versions = []
        removal_dates = []
        for e in project_entries:
            all_versions.extend(e.get("versions", []))
            removal = e.get("removal_date")
            if isinstance(removal, str):
                try:
                    removal_date = date.fromisoformat(removal.strip())
                    removal_dates.append(removal_date)
                except ValueError:
                    pass
        # Deduplicate versions
        versions = sorted(set(all_versions))
        # Use earliest removal date
        removal_date = min(removal_dates) if removal_dates else None

        # Merge supporting entries
        supporting = project_entries

        findings.append(
            {
                "analyst": "change",
                "event_type": "PACKAGE_REMOVAL",
                "signal": "distribution",
                "title": f"{project} package removed from registry",
                "summary": f"The {project} package has been removed from the registry. "
                f"All versions ({', '.join(versions)}) are no longer available for installation. "
                f"Dependent projects must migrate or vendor the code.",
                "impact": "ACTION",
                "significance": "high",
                "event_date": str(
                    min(
                        e.get("removal_date", "unknown")
                        for e in project_entries
                        if e.get("removal_date")
                    )
                ),
                "effective_at": str(removal_date) if removal_date else None,
                "observed_at": str(today),
                "lifecycle_state": "EFFECTIVE",
                "scope": {"kind": "version", "versions": [str(v) for v in versions]},
                "affected_versions": [str(v) for v in versions],
                "affected_artifacts": [],
                "supporting": supporting,
            }
        )
    return findings


def analyze_breaking_change(
    entries: list[dict[str, Any]], today: date | None = None
) -> list[dict[str, Any]]:
    """Map breaking change signals to BREAKING_CHANGE findings."""
    today = today or date.today()
    findings = []
    for e in entries:
        if e.get("error") or e.get("skipped") or e.get("kind") != "breaking_change":
            continue
        project = e.get("project", "?")
        versions = e.get("versions", [])
        effective = e.get("effective_date")
        effective_date = None
        if isinstance(effective, str):
            try:
                effective_date = date.fromisoformat(effective.strip())
            except ValueError:
                pass
        packages = e.get("packages", [project])
        findings.append(
            {
                "analyst": "change",
                "event_type": "BREAKING_CHANGE",
                "signal": "lifecycle",
                "title": f"{project} {versions[0] if versions else ''} introduces breaking changes",
                "summary": (
                    f"{project} {versions[0] if versions else ''} introduces breaking changes "
                    f"requiring migration. See migration guide for details."
                ),
                "impact": "ACTION",
                "event_date": str(e.get("effective_date") or "unknown"),
                "effective_at": str(effective_date) if effective_date else None,
                "observed_at": str(today),
                "lifecycle_state": (
                    "EFFECTIVE" if effective_date and effective_date <= today else "UPCOMING"
                ),
                "scope": {
                    "kind": "version",
                    "versions": [str(v) for v in versions],
                    "packages": packages,
                },
                "affected_versions": [str(v) for v in versions],
                "affected_artifacts": [],
                "supporting": [e],
            }
        )
    return findings


def analyze(
    raw: dict[str, list[dict[str, Any]]], today: date | None = None
) -> list[dict[str, Any]]:
    """Run all change rules over a raw collector bundle."""
    today = today or date.today()
    findings = analyze_endoflife(raw.get("endoflife", []), today=today)
    findings += analyze_registries(raw.get("registries", []), today=today)
    findings += analyze_github_meta(raw.get("github_meta", []), today=today)
    findings += analyze_support_change(raw.get("support_change", []), today=today)
    findings += analyze_package_removal(raw.get("pypi_removal", []), today=today)
    findings += analyze_breaking_change(raw.get("breaking_change", []), today=today)
    return findings
