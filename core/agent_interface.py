"""The agent-to-dependency attribution interface (Phase 16 item A3, decision 22).

``docs/AGENT_ATTRIBUTION_INTERFACE.md``. This module reads SafeAI's
``safeai.agent-dependency-routes`` document (step 2) and builds OpenPulse's
``openpulse.dependency-change-evidence`` (step 3).

The reader is strict, because the document is untrusted input: SafeAI
builds it from repository configuration that a pull request can change.

- **Bounded and exact.** At most :data:`MAX_BYTES`, UTF-8 JSON, no
  duplicate keys, no ``NaN``. Every field the v0.1 schema
  (``schemas/agent-interface/v0.1/agent-dependency-routes.schema.json``)
  defines is checked here without ``jsonschema``, which is not a runtime
  dependency; ``tests/test_agent_interface_reader.py`` holds this reader to
  the published schema wherever ``jsonschema`` is installed.
- **Unknown versions are refused**, never read as the nearest known one.
- **Bound to the checkout.** :func:`verify_checkout` recomputes the
  SHA-256 of every file the document names. A file whose bytes differ is a
  stale or foreign document, and the whole document is refused.

What the document is never used for: deciding what OpenPulse checks. It
only labels OpenPulse's own evidence with SafeAI's statement about which
agent held which route.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

ROUTES_DOCUMENT = "safeai.agent-dependency-routes"
VERSION = "0.1"
MAX_BYTES = 4 * 1024 * 1024

_REPOSITORY = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}")
_COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_PATH = re.compile(r"(?!/)(?!.*(?:^|/)\.\.(?:/|$))[^\x00-\x1f\x7f\\]+")
_ROUTE = re.compile(
    r"(?:[a-z0-9][a-z0-9_.-]{0,30}:(?:install|publish)"
    r"|manifest:(?!/)(?!\.\.(?:/|$))(?!.*/\.\.(?:/|$))[^\x00-\x1f\x7f\\]{1,500})"
)
_PRINTABLE = re.compile(r"[^\x00-\x1f\x7f]+")

_TOP = {
    "document",
    "version",
    "repository",
    "pull_request",
    "base_commit",
    "head_commit",
    "agents",
    "changed_dependency_files",
    "unknowns",
    "safeai_manifest_digest",
}
_AGENT = {"agent_id", "routes", "route_status"}
_FILE = {"path", "base_sha256", "head_sha256"}
_UNKNOWN = {"field", "reason"}


class RoutesError(ValueError):
    """The routes document is unreadable, malformed, of an unknown version, or stale."""


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise RoutesError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _no_constants(name: str) -> Any:
    raise RoutesError(f"{name} is not JSON")


def _fail(where: str, why: str) -> RoutesError:
    return RoutesError(f"{where}: {why}")


def _object(value: Any, where: str, keys: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _fail(where, "not an object")
    extra = sorted(set(value) - keys)
    if extra:
        raise _fail(where, f"unknown field {extra[0]!r}")
    missing = sorted(keys - set(value))
    if missing:
        raise _fail(where, f"missing field {missing[0]!r}")
    return value


def _array(value: Any, where: str, max_items: int) -> list[Any]:
    if not isinstance(value, list):
        raise _fail(where, "not an array")
    if len(value) > max_items:
        raise _fail(where, f"more than {max_items} items")
    return value


def _string(
    value: Any,
    where: str,
    pattern: re.Pattern[str] | None = None,
    *,
    min_length: int = 0,
    max_length: int | None = None,
) -> str:
    if not isinstance(value, str):
        raise _fail(where, "not a string")
    if len(value) < min_length or (max_length is not None and len(value) > max_length):
        raise _fail(where, "length out of range")
    if pattern is not None and not pattern.fullmatch(value):
        raise _fail(where, "not in the expected form")
    return value


def _sha256_or_null(value: Any, where: str) -> str | None:
    return None if value is None else _string(value, where, _SHA256)


def validate_routes(doc: Any) -> dict[str, Any]:
    """The document itself when it is a valid v0.1 routes document; RoutesError otherwise."""
    if isinstance(doc, dict) and doc.get("document") == ROUTES_DOCUMENT:
        version = doc.get("version")
        if version != VERSION:
            raise RoutesError(
                f"routes document version {str(version)[:20]!r} is not supported; "
                f"this OpenPulse reads {VERSION}"
            )
    doc = _object(doc, "routes document", _TOP)
    if doc["document"] != ROUTES_DOCUMENT:
        raise _fail("document", f"not {ROUTES_DOCUMENT!r}")
    _string(doc["repository"], "repository", _REPOSITORY)
    pr = doc["pull_request"]
    if isinstance(pr, bool) or not isinstance(pr, int) or pr < 1:
        raise _fail("pull_request", "not a positive integer")
    _string(doc["base_commit"], "base_commit", _COMMIT)
    _string(doc["head_commit"], "head_commit", _COMMIT)
    for i, agent in enumerate(_array(doc["agents"], "agents", 200)):
        where = f"agents[{i}]"
        agent = _object(agent, where, _AGENT)
        _string(agent["agent_id"], f"{where}.agent_id", _PRINTABLE, min_length=1, max_length=300)
        routes = _array(agent["routes"], f"{where}.routes", 500)
        for j, route in enumerate(routes):
            _string(route, f"{where}.routes[{j}]", _ROUTE, max_length=520)
        if len(set(routes)) != len(routes):
            raise _fail(f"{where}.routes", "a route is listed twice")
        if agent["route_status"] != "observed":
            raise _fail(f"{where}.route_status", "not 'observed'")
    for i, entry in enumerate(
        _array(doc["changed_dependency_files"], "changed_dependency_files", 1000)
    ):
        where = f"changed_dependency_files[{i}]"
        entry = _object(entry, where, _FILE)
        _string(entry["path"], f"{where}.path", _PATH, min_length=1, max_length=500)
        _sha256_or_null(entry["base_sha256"], f"{where}.base_sha256")
        _sha256_or_null(entry["head_sha256"], f"{where}.head_sha256")
    for i, unknown in enumerate(_array(doc["unknowns"], "unknowns", 500)):
        where = f"unknowns[{i}]"
        unknown = _object(unknown, where, _UNKNOWN)
        _string(unknown["field"], f"{where}.field", min_length=1, max_length=200)
        _string(unknown["reason"], f"{where}.reason", min_length=1, max_length=500)
    _string(doc["safeai_manifest_digest"], "safeai_manifest_digest", _DIGEST)
    return doc


def parse_routes(raw: bytes) -> dict[str, Any]:
    """Strictly parse and validate a routes document's bytes."""
    if len(raw) > MAX_BYTES:
        raise RoutesError(f"routes document is larger than {MAX_BYTES} bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RoutesError("routes document is not UTF-8") from exc
    try:
        doc = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constants)
    except json.JSONDecodeError as exc:
        raise RoutesError(f"routes document is not JSON (line {exc.lineno})") from exc
    return validate_routes(doc)


def digest(raw: bytes) -> str:
    """``sha256:<hex>`` of the document's bytes as read (``routes_document_digest``)."""
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def load_routes(path: str | Path) -> tuple[dict[str, Any], str]:
    """(document, digest) of the routes file at ``path``; RoutesError on any problem."""
    from core.bounded_io import read_bytes

    try:
        raw = read_bytes(str(path), MAX_BYTES, "routes document")
    except OSError as exc:
        raise RoutesError(f"cannot read the routes document: {exc.strerror or exc}") from exc
    except ValueError as exc:
        raise RoutesError(str(exc)) from exc
    return parse_routes(raw), digest(raw)


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def checkout_mismatches(doc: dict[str, Any], root: str | Path = ".") -> dict[str, str]:
    """{path: why} for every file whose checkout bytes are not the document's.

    Each ``changed_dependency_files[].head_sha256`` must equal the SHA-256 of
    that file under ``root``; a ``null`` head (a deleted file) must not exist.
    A path that resolves outside ``root`` (a symlink) is a mismatch, never read.
    """
    base = Path(root).resolve()
    out: dict[str, str] = {}
    for entry in doc["changed_dependency_files"]:
        rel = entry["path"]
        try:
            resolved = (base / rel).resolve()
        except OSError as exc:
            out[rel] = f"cannot be resolved: {exc.strerror or exc}"
            continue
        if resolved != base and base not in resolved.parents:
            out[rel] = "resolves outside the checkout"
            continue
        expected = entry["head_sha256"]
        if expected is None:
            if resolved.exists():
                out[rel] = "listed as deleted, but it exists in the checkout"
            continue
        if not resolved.is_file():
            out[rel] = "listed as changed, but it is not in the checkout"
        elif _file_sha256(resolved) != expected:
            out[rel] = (
                "the routes document names other bytes than the checkout "
                "(a stale or foreign document)"
            )
    return out


def verify_checkout(doc: dict[str, Any], root: str | Path = ".") -> None:
    """Refuse a document whose head files are not the checkout's (stale or foreign)."""
    for rel, why in checkout_mismatches(doc, root).items():
        raise RoutesError(f"{rel}: {why}")


# ---------------------------------------------------------------------------
# Document 2: openpulse.dependency-change-evidence (step 3)
# ---------------------------------------------------------------------------

EVIDENCE_DOCUMENT = "openpulse.dependency-change-evidence"

#: Which files a package manager's install route can change, by file name
#: (SafeAI's ``DEPENDENCY_MANIFESTS``). A manager not listed covers nothing:
#: attribution is never guessed. Publish routes change no file here.
_MANAGER_FILES = {
    "npm": ("package.json", "package-lock.json", "npm-shrinkwrap.json"),
    "pnpm": ("package.json", "pnpm-lock.yaml"),
    "yarn": ("package.json", "yarn.lock"),
    "pip": ("requirements*.txt", "pyproject.toml", "setup.py", "setup.cfg"),
    "uv": ("pyproject.toml", "uv.lock", "requirements*.txt"),
    "poetry": ("pyproject.toml", "poetry.lock"),
    "cargo": ("Cargo.toml", "Cargo.lock"),
    "go": ("go.mod", "go.sum"),
}
_ATTRIBUTION_BASIS = (
    "safeai.agent-dependency-routes 0.1, observed routes: an agent covers a file through "
    "manifest:<that path>, or an install route of the package manager that writes it"
)


def route_covers(route: str, path: str) -> bool:
    """Whether a SafeAI route lets an agent change the dependency file ``path``."""
    import fnmatch

    if route.startswith("manifest:"):
        return route[len("manifest:") :] == path
    manager, _, kind = route.partition(":")
    if kind != "install":
        return False
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(name, p) for p in _MANAGER_FILES.get(manager, ()))


def _change(dep: dict[str, Any], base_keys: set[tuple[str, ...]] | None) -> str | None:
    """added, changed, or None for a dependency the base already has at this version."""
    from core.agent_tools import _dependency_key

    if base_keys is None:
        return "added"
    key = _dependency_key(dep)
    if key in base_keys:
        return None
    same_name = {k[:2] for k in base_keys if len(k) == 3}
    return "changed" if len(key) == 3 and key[:2] in same_name else "added"


def _summary(contracts: list[dict[str, Any]]) -> dict[str, int] | None:
    for contract in contracts:
        block = contract.get("trust_assurance")
        if isinstance(block, dict) and isinstance(block.get("summary"), dict):
            return dict(block["summary"])
    return None


def _agreement(
    f: dict[str, Any], listed: dict[str, Any], routes_given: bool, refused: dict[str, str]
) -> str | None:
    """A file's agreement with SafeAI's list, or None when there is nothing to say."""
    path = f["path"]
    if path in refused:
        return "hash_mismatch"
    if not routes_given or refused or f.get("changed") is None:
        return "not_compared"
    if f["changed"]:
        return "match" if path in listed else "only_openpulse"
    return "only_safeai" if path in listed else None


def build_change_evidence(
    *,
    dependencies: list[dict[str, Any]],
    files: list[dict[str, Any]],
    base_keys: set[tuple[str, ...]] | None,
    policy: dict[str, Any] | None = None,
    routes: tuple[dict[str, Any], str] | None = None,
    mismatches: dict[str, str] | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """OpenPulse's dependency-change-evidence 0.1 for one run.

    ``dependencies``: ``{"dep", "file", "contracts"}`` per dependency of the
    run, ``file`` its repository-relative path and ``contracts`` its evidence
    contracts. ``files``: ``{"path", "head_sha256", "changed",
    "inspection_coverage"}`` per input file, ``changed`` True or False when
    its base copy was compared and None when there was none. ``policy``:
    ``{"outcome", "insufficient"}`` from ``core.policy_outcome``, or None.
    ``routes``: (document, digest) from :func:`load_routes`, or None.
    ``mismatches``: :func:`checkout_mismatches` for that document. A
    mismatch, or a document for another repository, pull request or head
    commit than ``context``, refuses the routes document: attribution is
    then null and the reason is in ``unknowns``. Nothing here decides what
    was checked; SafeAI's list of files only labels OpenPulse's evidence.
    """
    from core import trust_policy

    unknowns: list[dict[str, str]] = []
    context = dict(context or {})
    routes_doc, routes_digest = routes if routes else (None, None)
    refused = dict(mismatches or {})
    if routes_doc is not None:
        for field in ("repository", "pull_request", "head_commit"):
            if context.get(field) is not None and context[field] != routes_doc[field]:
                refused.setdefault("", f"the routes document is for another {field}")
        if not refused:
            for field in ("repository", "pull_request", "base_commit", "head_commit"):
                if context.get(field) is None:
                    context[field] = routes_doc[field]
    if refused:
        why = "; ".join(f"{p}: {w}" if p else w for p, w in refused.items())
        unknowns.append({"field": "attribution", "reason": f"routes document refused: {why}"[:500]})

    listed = {}
    if routes_doc is not None:
        listed = {e["path"]: e for e in routes_doc["changed_dependency_files"]}
    out_files: list[dict[str, Any]] = []
    for f in files:
        agreement = _agreement(f, listed, routes_doc is not None, refused)
        if agreement is None:
            continue  # unchanged and not listed: nothing to say about this file
        out_files.append(
            {
                "path": f["path"],
                "head_sha256": f.get("head_sha256"),
                "agreement": agreement,
                "inspection_coverage": f.get("inspection_coverage") or "NOT_APPLICABLE",
            }
        )
    inputs = {f["path"] for f in files}
    uninspected = []
    for path, entry in listed.items():
        if path in inputs:
            continue
        # Not an input to this run: OpenPulse did not look at it, so it neither
        # found nor missed a change there (only_safeai would claim it did).
        if path in refused:
            agreement = "hash_mismatch"
        else:
            agreement = "not_compared"
            uninspected.append(path)
        out_files.append(
            {
                "path": path,
                "head_sha256": entry["head_sha256"],
                "agreement": agreement,
                "inspection_coverage": "NOT_APPLICABLE",
            }
        )

    if uninspected and not refused:
        unknowns.append(
            {
                "field": "files",
                "reason": (
                    f"{len(uninspected)} file(s) SafeAI listed as changed were not inputs to "
                    "this run, so OpenPulse did not compare them: " + ", ".join(sorted(uninspected))
                )[:500],
            }
        )

    out_deps: list[dict[str, Any]] = []
    for item in dependencies:
        dep = item["dep"]
        if dep.get("kind") != "package":
            continue
        change = _change(dep, base_keys)
        if change is None:
            continue
        contracts = list(item.get("contracts") or [])
        out_deps.append(
            {
                "label": trust_policy._label(dep),
                "change": change,
                "file": item["file"],
                "trust_summary": _summary(contracts),
                "relationships": [str(c["affected_dependency"]["relationship"]) for c in contracts],
                "contract_hashes": [str(c["provenance"]["content_hash"]) for c in contracts],
            }
        )
    if base_keys is None:
        unknowns.append(
            {
                "field": "dependencies",
                "reason": "no base files were given, so every dependency is listed as added",
            }
        )

    attribution = None
    if routes_doc is not None and not refused:
        # A file OpenPulse saw change, or could not compare, may be an agent's.
        candidates = [f["path"] for f in files if f.get("changed") is not False]
        agents = sorted(
            {
                agent["agent_id"]
                for agent in routes_doc["agents"]
                if any(route_covers(r, p) for r in agent["routes"] for p in candidates)
            }
        )
        attribution = {"agents_with_routes": agents, "basis": _ATTRIBUTION_BASIS}

    policy_block = None
    if policy is not None:
        policy_block = {
            "outcome": policy["outcome"],
            "not_established": [
                {
                    "reason": i["reason"],
                    "dependency": str(i["dependency"])[:300],
                    "condition": None if i.get("condition") is None else str(i["condition"]),
                }
                for i in policy.get("insufficient") or []
                if i.get("dependency")
            ],
        }

    return {
        "document": EVIDENCE_DOCUMENT,
        "version": VERSION,
        "repository": context.get("repository"),
        "pull_request": context.get("pull_request"),
        "base_commit": context.get("base_commit"),
        "head_commit": context.get("head_commit"),
        "routes_document_digest": routes_digest,
        "files": out_files,
        "dependencies": out_deps,
        "policy": policy_block,
        "attribution": attribution,
        "unknowns": unknowns,
    }


__all__ = [
    "EVIDENCE_DOCUMENT",
    "MAX_BYTES",
    "ROUTES_DOCUMENT",
    "VERSION",
    "RoutesError",
    "build_change_evidence",
    "checkout_mismatches",
    "digest",
    "load_routes",
    "parse_routes",
    "route_covers",
    "validate_routes",
    "verify_checkout",
]
