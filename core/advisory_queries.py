"""Which packages ``discover`` asked OSV about, kept beside the bundles.

A bundle file exists only for a package with advisories. "Asked, nothing
found" and "never asked" therefore looked the same to a later ``check
--raw-bundle-dir``, which called both evaluated. ``discover`` now writes a
query record (``_queries.json``) into the bundles folder, and every command
that reads the folder asks it why a package has no advisory evidence.

The record says nothing about impact. A gap never changes a relationship:
an unqueried package stays UNKNOWN, with the reason it was not evaluated.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.entities.catalog import package_name_key

RECORD_NAME = "_queries.json"
RECORD_KIND = "openpulse-advisory-queries"
RECORD_VERSION = 1
MAX_RECORD_BYTES = 50 * 1024 * 1024

#: What happened to one package when ``discover`` ran.
QUERIED = "queried"
OVER_LIMIT = "over_limit"
FAILED = "failed"
STATUSES = (QUERIED, OVER_LIMIT, FAILED)

#: Further reasons a reader can find: the package is in no record entry, its
#: bundle is gone, OSV has no such ecosystem, or the folder has no record.
NOT_IN_RECORD = "not_in_record"
BUNDLE_MISSING = "bundle_missing"
UNSUPPORTED = "unsupported_ecosystem"
NO_RECORD = "no_record"

#: OSV covers these packages and the answer is missing, so no gate passes on
#: them. The other two are reported: OSV cannot answer for an ecosystem it
#: does not index, and a folder without a record cannot say what was asked.
_BLOCKING = (OVER_LIMIT, FAILED, NOT_IN_RECORD, BUNDLE_MISSING)

#: Inventory ecosystems OSV indexes, by the readers' spelling (lowercased).
OSV_ECOSYSTEMS = {
    "npm": "npm",
    "pypi": "PyPI",
    "maven": "Maven",
    "go": "Go",
    "crates.io": "crates.io",
    "packagist": "Packagist",
    "nuget": "NuGet",
}

#: Characters that would make a slug unsafe or unportable as a file name.
#: ``:`` is the one identity uses (``npm:mongodb``); Windows refuses it.
_UNSAFE = re.compile(r"[^A-Za-z0-9@._/-]")


def bundle_name(slug: str) -> str | None:
    """The bundle file for a trust slug, relative to the folder, or None.

    Every character outside ``[A-Za-z0-9@._-]`` is percent-encoded, so
    ``npm:mongodb`` is ``npm%3Amongodb.json`` and never ``mongodb.json``,
    the file of the project it is not. ``%`` is encoded too, so two slugs
    cannot share a name. An empty slug or path segment has no file.
    """
    parts = _UNSAFE.sub(
        lambda m: "".join(f"%{byte:02X}" for byte in m.group().encode("utf-8")), slug
    ).split("/")
    if not all(parts):
        return None
    parts = [part.replace(".", "%2E") if part in (".", "..") else part for part in parts]
    name = "/".join(parts) + ".json"
    return "%5F" + name[1:] if name == RECORD_NAME else name


def osv_key(dep: Mapping[str, Any]) -> tuple[str, str] | None:
    """(OSV ecosystem, package) a dependency is queried under, or None.

    Names are compared exactly, except PyPI's, which PEP 503 folds: npm's
    ``JSONStream`` and ``jsonstream`` are two packages.
    """
    ecosystem = OSV_ECOSYSTEMS.get(str(dep.get("ecosystem") or "").strip().lower())
    if ecosystem is None:
        return None
    name = str(dep["package"]).strip()
    return ecosystem, package_name_key("pypi", name)[1] if ecosystem == "PyPI" else name


@dataclass(frozen=True)
class Gap:
    """Why one package has no advisory answer."""

    kind: str
    detail: str

    @property
    def blocking(self) -> bool:
        return self.kind in _BLOCKING


@dataclass
class QueryCoverage:
    """Advisory answers for one run's dependencies, in the same order."""

    gaps: list[Gap | None] = field(default_factory=list)
    packages: int = 0

    @property
    def missing(self) -> list[Gap]:
        return [gap for gap in self.gaps if gap is not None]

    @property
    def blocking(self) -> int:
        """Packages OSV covers whose answer is missing: a gate must not pass."""
        return sum(1 for gap in self.missing if gap.blocking)

    @property
    def status(self) -> str:
        """COMPLETE, PARTIAL, or FAILED when no package at all was answered."""
        if not self.missing:
            return "COMPLETE"
        return "FAILED" if self.blocking == self.packages else "PARTIAL"

    @property
    def reasons(self) -> list[str]:
        """``<count> package(s) <reason>``, most first."""
        counts: dict[str, int] = {}
        for gap in self.missing:
            counts[gap.detail] = counts.get(gap.detail, 0) + 1
        ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        return [f"{n} package(s) {detail}" for detail, n in ordered]

    def note(self) -> str | None:
        """One line for a rendered body, or None when nothing is missing."""
        if not self.missing:
            return None
        return (
            f"⚠️ Advisory query coverage: {self.status} - {len(self.missing)} of "
            f"{self.packages} package(s) not evaluated for advisories: "
            f"{'; '.join(self.reasons)}. Results are not a clean bill of health."
        )


def _answers(raw: Mapping[str, Any] | None, dep: Mapping[str, Any]) -> bool:
    """Does the bundle hold an OSV record for this very package?

    Two packages can share a file: npm and PyPI ``colors``, or every artifact
    of one Maven group.
    """
    key = osv_key(dep)
    return any(
        osv_key({"package": entry.get("package") or "", "ecosystem": entry.get("ecosystem")}) == key
        for entry in (raw or {}).get("osv") or []
        if isinstance(entry, dict)
    )


def _gap(
    dep: Mapping[str, Any],
    raw: Mapping[str, Any] | None,
    record: Mapping[tuple[str, str], Mapping[str, Any]] | None,
) -> Gap | None:
    key = osv_key(dep)
    if record is None:
        # Written by 0.26.0 or earlier, or by hand. A supplied bundle is
        # evidence unless its OSV records are all about other packages.
        if raw is not None and (key is None or not raw.get("osv") or _answers(raw, dep)):
            return None
        return Gap(
            NO_RECORD,
            "with no advisory bundle, in a folder that does not record what was queried",
        )
    if key is None:
        if raw is not None:
            return None  # a bundle someone supplied for it
        named = str(dep.get("ecosystem") or "").strip() or "unstated"
        return Gap(UNSUPPORTED, f"not queried: OSV is not queried for ecosystem {named}")
    entry = record.get(key)
    if entry is None:
        return Gap(NOT_IN_RECORD, "not queried: not in the inventory discover ran on")
    if entry["status"] == QUERIED:
        if entry["advisories"] and not _answers(raw, dep):
            return Gap(BUNDLE_MISSING, "queried, but the bundle with the advisories is missing")
        return None
    if entry["status"] == OVER_LIMIT:
        return Gap(OVER_LIMIT, f"not queried: {entry['detail']}")
    return Gap(FAILED, f"not evaluated: the OSV query failed ({entry['detail']})")


def query_coverage(
    deps: Iterable[Mapping[str, Any]],
    bundles: Mapping[str, Mapping[str, Any]],
    record: Mapping[tuple[str, str], Mapping[str, Any]] | None,
) -> QueryCoverage:
    """Compare a run's dependencies with what the folder can answer for.

    Images are left out: advisories are looked up for packages only.
    """
    from core.entities.identity import package_trust

    coverage = QueryCoverage()
    for dep in deps:
        if dep.get("kind") != "package":
            coverage.gaps.append(None)
            continue
        coverage.packages += 1
        slug = package_trust(str(dep["package"]), dep.get("ecosystem"))["slug"]
        coverage.gaps.append(_gap(dep, bundles.get(slug), record))
    return coverage


def load_record(folder: str | Path) -> dict[tuple[str, str], dict[str, Any]] | None:
    """The folder's query record by (OSV ecosystem, package); None without one.

    Raises ValueError for a record that cannot be read: guessing would turn
    "not queried" back into "evaluated".
    """
    from core.bounded_io import loads_json, read_text

    path = Path(folder) / RECORD_NAME
    if not path.exists():
        return None
    doc = loads_json(read_text(str(path), MAX_RECORD_BYTES, str(path)), str(path))
    if not isinstance(doc, dict) or doc.get("kind") != RECORD_KIND:
        raise ValueError("not an OpenPulse query record")
    if doc.get("version") != RECORD_VERSION:
        raise ValueError(f"query record version {doc.get('version')!r} is not supported")
    if not isinstance(doc.get("packages"), list):
        raise ValueError("query record has no `packages` list")
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for i, entry in enumerate(doc["packages"]):
        key = osv_key(entry) if isinstance(entry, dict) and entry.get("package") else None
        if key is None or entry.get("status") not in STATUSES:
            raise ValueError(f"query record entry #{i} is not valid")
        if type(entry.get("advisories")) is not int or not isinstance(entry.get("detail"), str):
            raise ValueError(f"query record entry #{i} is not valid")
        out[key] = entry
    return out


def write_record(
    folder: str | Path,
    queries: Iterable[Mapping[str, Any]],
    queried_at: str,
    earlier: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
) -> Path:
    """Write the record; ``earlier`` keeps packages this run did not name.

    Two lockfiles can be discovered into one folder, as their bundles always
    could. For a package both runs name, the latest run decides.
    """
    merged: dict[tuple[str, str], Mapping[str, Any]] = dict(earlier or {})
    for query in queries:
        key = osv_key(query)
        if key is not None:
            merged[key] = {**query, "at": queried_at}
    doc = {
        "kind": RECORD_KIND,
        "version": RECORD_VERSION,
        "source": "osv.dev",
        "packages": [merged[key] for key in sorted(merged)],
    }
    path = Path(folder) / RECORD_NAME
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return path
