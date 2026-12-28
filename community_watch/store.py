"""The private finding store (CW3).

Layout under a directory the operator chooses (never a tracked path; the
operations guide suggests ``.openpulse/community-watch``, which the
repository already ignores)::

    runs/<run id>.json   one file per assessment run, never rewritten
    findings.json        one entry per fingerprint across runs

Re-running is idempotent: a fingerprint seen again keeps its
``first_seen`` and gets a new ``last_seen``; nothing is duplicated. When a
repository is re-assessed with COMPLETE coverage and a finding it had is
gone from the current dependency state, the entry becomes
``already_fixed``. With PARTIAL coverage nothing is concluded, because the
file that held it may simply not have been read. Nor is anything concluded
about a security finding whose package OSV was not asked about, or failed to
answer for, in that run.

Only derived data is stored (inventory facts, verdicts, citations and
sanitised search hits), never raw file contents from a target repository.
Writes are atomic (temporary file and ``os.replace``) under an exclusive
lock, so two runs cannot interleave.

Each run file carries ``content_sha256``: SHA-256 over the RFC 8785 (JCS)
canonical form of the run without that field (THREAT_MODEL T11). The
index keeps the same hash under ``runs``. :func:`load_run` recomputes it
and refuses a run whose content, recorded hash or index entry disagree.
This catches corruption and an edited run file; it is not keyed, so
someone who can rewrite both the run and the index can still forge them
(keyed history is ``docs/KEYED_INTEGRITY.md``'s job, not this store's).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from core.bounded_io import loads_json, read_text
from core.detections import ledger
from core.filelock import exclusive_lock
from core.jcs import canonicalize

INDEX = "findings.json"
RUNS = "runs"
LOCK = ".lock"
MAX_STORE_FILE = 64 * 1024 * 1024
_RUN_ID = re.compile(r"^\d{8}T\d{6}Z(?:-\d+)?$")
STORE_VERSION = 2
HASH_FIELD = "content_sha256"
#: Set on a loaded run, never stored: how its content hash checked out.
INTEGRITY_FIELD = "integrity"


def content_hash(run: dict[str, Any]) -> str:
    """SHA-256 of the run's JCS form, without the hash and integrity fields."""
    body = {k: v for k, v in run.items() if k not in (HASH_FIELD, INTEGRITY_FIELD)}
    return hashlib.sha256(canonicalize(json.loads(json.dumps(body)))).hexdigest()


def _write_atomic(path: Path, payload: Any) -> None:
    text = json.dumps(payload, indent=2, sort_keys=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _read(path: Path) -> Any:
    return loads_json(read_text(str(path), MAX_STORE_FILE, str(path.name)), str(path.name))


def open_store(root: str | Path) -> Path:
    """Create the store directories (owner-only where the OS supports it)."""
    path = Path(root)
    (path / RUNS).mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def lock(root: Path, wait_seconds: float = 5.0):
    return exclusive_lock(root / LOCK, wait_seconds, "community-watch store")


def load_index(root: Path) -> dict[str, Any]:
    path = root / INDEX
    if not path.exists():
        return {"version": STORE_VERSION, "findings": {}}
    index = _read(path)
    if not isinstance(index, dict) or not isinstance(index.get("findings"), dict):
        raise ValueError(f"{path} is not a Community Watch finding index")
    if not isinstance(index.get("runs", {}), dict):
        raise ValueError(f"{path} has a malformed run hash table")
    return index


def run_ids(root: Path) -> list[str]:
    return sorted(p.stem for p in (root / RUNS).glob("*.json") if _RUN_ID.match(p.stem))


def load_run(root: Path, run_id: str | None = None) -> dict[str, Any]:
    """A stored run (the latest when ``run_id`` is None)."""
    ids = run_ids(root)
    if not ids:
        raise ValueError(f"no assessment run in {root / RUNS}")
    chosen = run_id or ids[-1]
    if chosen not in ids:
        raise ValueError(f"no run {chosen!r} in {root / RUNS}")
    run = _read(root / RUNS / f"{chosen}.json")
    if not isinstance(run, dict) or not isinstance(run.get("repositories"), list):
        raise ValueError(f"run {chosen} is not a Community Watch run")
    indexed = (load_index(root).get("runs") or {}).get(chosen)
    recorded = run.get(HASH_FIELD)
    if recorded is None and indexed is None:
        return {**run, INTEGRITY_FIELD: "not_recorded"}
    if recorded is None:
        raise ValueError(f"run {chosen} has lost its content hash; the index still records one")
    if recorded != content_hash(run):
        raise ValueError(f"run {chosen} was changed after it was stored (content hash mismatch)")
    if indexed is not None and indexed != recorded:
        raise ValueError(f"run {chosen} does not match the content hash in the store index")
    return {**run, INTEGRITY_FIELD: "verified" if indexed is not None else "file_only"}


def new_run_id(root: Path, stamp: str) -> str:
    """``stamp`` (YYYYMMDDTHHMMSSZ), suffixed if a run already has it."""
    taken = set(run_ids(root))
    candidate, n = stamp, 1
    while candidate in taken:
        n += 1
        candidate = f"{stamp}-{n}"
    return candidate


def record_run(root: Path, run: dict[str, Any]) -> dict[str, Any]:
    """Write ``run`` and fold it into the index; returns the run as written.

    Adds ``resolved_since_last_run`` to the run: entries the index held as
    detected for a repository this run re-read with COMPLETE coverage, but
    which are absent now.
    """
    index = load_index(root)
    entries: dict[str, Any] = index["findings"]
    stamp = str(run["finished_at"])
    resolved: list[dict[str, Any]] = []
    for repo in run["repositories"]:
        current = {f["fingerprint"] for f in repo.get("findings") or []}
        for finding in repo.get("findings") or []:
            key = finding["fingerprint"]
            entry = entries.get(key)
            if entry is None:
                entries[key] = entry = {
                    "repository": finding["repository"],
                    "package": finding["package"],
                    "fact_kind": finding["fact_kind"],
                    "fact_id": finding["fact_id"],
                    "first_seen": stamp,
                    "first_run": run["run_id"],
                }
            entry.update(
                last_seen=stamp,
                last_run=run["run_id"],
                version=finding.get("version"),
                state="detected",
                review_label=finding["review_label"],
                existing=(finding.get("existing") or {}).get("result"),
            )
        rechecked = repo.get("status") == "assessed" and repo.get("coverage") == "COMPLETE"
        if not rechecked:
            continue
        # No advisory answer this time: a security finding that is gone was
        # not looked for, so nothing is concluded about it.
        unanswered = {name for _eco, name in (repo.get("discovery") or {}).get("not_queried") or []}
        for key, entry in entries.items():
            if entry["fact_kind"] == ledger.SECURITY and entry["package"] in unanswered:
                continue
            same_repo = str(entry["repository"]).lower() == str(repo["repository"]).lower()
            if same_repo and entry.get("state") == "detected" and key not in current:
                entry.update(state="already_fixed", fixed_seen=stamp, fixed_run=run["run_id"])
                resolved.append({"fingerprint": key, **entry})
    run = {**run, "resolved_since_last_run": sorted(resolved, key=lambda e: e["fingerprint"])}
    run.pop(INTEGRITY_FIELD, None)
    run[HASH_FIELD] = content_hash(run)
    _write_atomic(root / RUNS / f"{run['run_id']}.json", run)
    index.setdefault("runs", {})[run["run_id"]] = run[HASH_FIELD]
    index["version"] = STORE_VERSION
    _write_atomic(root / INDEX, index)
    return run
