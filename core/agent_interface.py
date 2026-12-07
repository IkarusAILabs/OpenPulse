"""The agent-to-dependency attribution interface (Phase 16 item A3, decision 22).

``docs/AGENT_ATTRIBUTION_INTERFACE.md``. This module reads SafeAI's
``safeai.agent-dependency-routes`` document (step 2); writing OpenPulse's
``dependency-change-evidence`` comes next.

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


def verify_checkout(doc: dict[str, Any], root: str | Path = ".") -> None:
    """Refuse a document whose head files are not the checkout's (stale or foreign).

    Each ``changed_dependency_files[].head_sha256`` must equal the SHA-256 of
    that file under ``root``; a ``null`` head (a deleted file) must not exist.
    A path that resolves outside ``root`` (a symlink) is refused, never read.
    """
    base = Path(root).resolve()
    for entry in doc["changed_dependency_files"]:
        rel = entry["path"]
        candidate = base / rel
        try:
            resolved = candidate.resolve()
        except OSError as exc:
            raise RoutesError(f"{rel}: cannot be resolved: {exc.strerror or exc}") from exc
        if resolved != base and base not in resolved.parents:
            raise RoutesError(f"{rel}: resolves outside the checkout")
        expected = entry["head_sha256"]
        if expected is None:
            if resolved.exists():
                raise RoutesError(f"{rel}: listed as deleted, but it exists in the checkout")
            continue
        if not resolved.is_file():
            raise RoutesError(f"{rel}: listed as changed, but it is not in the checkout")
        if _file_sha256(resolved) != expected:
            raise RoutesError(
                f"{rel}: the routes document names other bytes than the checkout "
                "(a stale or foreign document)"
            )


__all__ = [
    "MAX_BYTES",
    "ROUTES_DOCUMENT",
    "VERSION",
    "RoutesError",
    "digest",
    "load_routes",
    "parse_routes",
    "validate_routes",
    "verify_checkout",
]
