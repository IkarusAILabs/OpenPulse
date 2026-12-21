"""Candidate list (CW1): the repositories a pilot run assesses.

The list is chosen by a person and kept under version control; nothing in
Community Watch searches for repositories (``docs/community-watch/DISCOVERY.md``).
Each entry records who added the repository, when and why, so every
assessment can be traced back to a human decision.

The file is untrusted input like any other: it is size-capped, parsed with
``yaml.safe_load``, and every field is checked. A repository is written as
``owner/name`` only, never as a URL, so the list cannot point anywhere but
github.com.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from core.github_reader import parse_github_repo

#: Categories a pilot list may use. "other" keeps the list open without
#: letting free text into a field reports group by.
CATEGORIES = frozenset(
    {"agent-framework", "mcp-server", "ai-coding-tool", "llm-application", "ml-library", "other"}
)

#: A pilot is about 20 repositories; the cap stops a mistaken list from
#: turning a pilot into a scan.
MAX_CANDIDATES = 100
MAX_FILE_BYTES = 256 * 1024
MAX_TEXT = 500

_FIELDS = ("repository", "reason", "added_by", "added_on", "category")
_CONTROL = re.compile(r"[\x00-\x1f\x7f​-‏‪-‮⁦-⁩]")


class CandidateError(ValueError):
    """The candidate list is not valid; the message says which entry and why."""


@dataclass(frozen=True)
class Candidate:
    repository: str  # owner/name
    reason: str
    added_by: str
    added_on: str  # ISO date
    category: str

    @property
    def key(self) -> str:
        return self.repository.lower()

    def as_dict(self) -> dict[str, str]:
        return {field: getattr(self, field) for field in _FIELDS}


def load_candidates(path: str | Path) -> list[Candidate]:
    """Read and validate a candidate file."""
    file = Path(path)
    size = file.stat().st_size
    if size > MAX_FILE_BYTES:
        raise CandidateError(f"candidate file is {size} bytes; the limit is {MAX_FILE_BYTES}")
    try:
        doc = yaml.safe_load(file.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise CandidateError(f"candidate file is not valid YAML: {exc}") from exc
    return parse_candidates(doc)


def _text(entry: dict[str, Any], field: str, where: str) -> str:
    value = entry.get(field)
    if not isinstance(value, str) or not value.strip():
        raise CandidateError(f"{where}: `{field}` must be a non-empty string")
    if len(value) > MAX_TEXT:
        raise CandidateError(f"{where}: `{field}` is longer than {MAX_TEXT} characters")
    if _CONTROL.search(value):
        raise CandidateError(f"{where}: `{field}` contains control or invisible characters")
    return value.strip()


def _added_on(value: Any, where: str) -> str:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip()).isoformat()
        except ValueError:
            pass
    raise CandidateError(f"{where}: `added_on` must be a date (YYYY-MM-DD)")


def parse_candidates(doc: Any) -> list[Candidate]:
    """Validate a parsed candidate document (``version: 1``)."""
    if not isinstance(doc, dict):
        raise CandidateError("candidate file must be a mapping with `version` and `candidates`")
    if doc.get("version") != 1:
        raise CandidateError("candidate file needs `version: 1`")
    unknown = sorted(set(doc) - {"version", "candidates"})
    if unknown:
        raise CandidateError(f"unknown top-level field(s): {', '.join(map(str, unknown))}")
    entries = doc.get("candidates")
    if not isinstance(entries, list) or not entries:
        raise CandidateError("`candidates` must be a non-empty list")
    if len(entries) > MAX_CANDIDATES:
        raise CandidateError(
            f"{len(entries)} candidates; a pilot list is capped at {MAX_CANDIDATES}"
        )
    out: list[Candidate] = []
    seen: set[str] = set()
    for index, entry in enumerate(entries):
        where = f"candidate #{index + 1}"
        if not isinstance(entry, dict):
            raise CandidateError(f"{where}: must be a mapping")
        unknown = sorted(set(map(str, entry)) - set(_FIELDS))
        if unknown:
            raise CandidateError(f"{where}: unknown field(s): {', '.join(unknown)}")
        missing = [field for field in _FIELDS if field not in entry]
        if missing:
            raise CandidateError(f"{where}: missing field(s): {', '.join(missing)}")
        repository = _text(entry, "repository", where)
        if repository.count("/") != 1 or ":" in repository or "@" in repository:
            raise CandidateError(f"{where}: `repository` must be written as owner/name")
        try:
            parsed = parse_github_repo(repository)
        except ValueError as exc:
            raise CandidateError(f"{where}: {exc}") from exc
        repository = parsed.full_name
        where = f"{where} ({repository})"
        category = _text(entry, "category", where)
        if category not in CATEGORIES:
            raise CandidateError(
                f"{where}: `category` must be one of {', '.join(sorted(CATEGORIES))}"
            )
        candidate = Candidate(
            repository=repository,
            reason=_text(entry, "reason", where),
            added_by=_text(entry, "added_by", where),
            added_on=_added_on(entry.get("added_on"), where),
            category=category,
        )
        if candidate.key in seen:
            raise CandidateError(f"{where}: listed more than once")
        seen.add(candidate.key)
        out.append(candidate)
    return out
