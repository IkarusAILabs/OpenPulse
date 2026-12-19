"""Existing-report check (CW4): does the project already know?

For each finding, read-only, in the target repository:

1. issues and pull requests (open and closed) that name one of the
   finding's structured identifiers (the advisory id and its aliases);
2. open Dependabot or Renovate pull requests whose title names the package;
3. the security advisories the project itself published.

Result classes (``docs/community-watch/ARCHITECTURE.md`` §5):

- ``remediation_in_progress``: an open pull request names the advisory, or
  a dependency bot's open pull request bumps the package;
- ``already_reported``: an open issue names it, or a published repository
  advisory carries it;
- ``reported_unresolved``: only closed issues or pull requests name it, and
  the current dependency state still has it (a closed issue is never a fix);
- ``already_fixed``: decided by the store on re-assessment, from the
  current dependency state, never here;
- ``new``: every read succeeded and nothing matched;
- ``insufficient_evidence``: a read failed or the rate limit was reached,
  and nothing matched. An outage is never read as ``new``.

Plain-text matches on the package name are only *candidates* for the
reviewer to open; they never decide a class. Everything read here is
third-party text: titles are stripped of control and invisible characters
and truncated, and a link is kept only if it points into the target
repository on github.com.
"""

from __future__ import annotations

import re
from typing import Any

from collectors.errors import strip_unsafe
from community_watch.github import GitHubReadError, ReadOnlyGitHub

REMEDIATION_IN_PROGRESS = "remediation_in_progress"
ALREADY_REPORTED = "already_reported"
REPORTED_UNRESOLVED = "reported_unresolved"
ALREADY_FIXED = "already_fixed"
NEW = "new"
INSUFFICIENT_EVIDENCE = "insufficient_evidence"
RESULT_CLASSES = (
    ALREADY_REPORTED,
    REMEDIATION_IN_PROGRESS,
    ALREADY_FIXED,
    REPORTED_UNRESOLVED,
    NEW,
    INSUFFICIENT_EVIDENCE,
)

DEPENDENCY_BOTS = frozenset({"dependabot[bot]", "renovate[bot]"})
MAX_IDENTIFIERS = 3
MAX_ITEMS = 20
MAX_TITLE = 200
#: Identifiers and package names that may go into a search query as-is.
_SAFE_TERM = re.compile(r"^[A-Za-z0-9@/._:+-]{1,200}$")


def _clean_title(value: Any) -> str:
    return strip_unsafe(str(value or ""))[:MAX_TITLE]


def _safe_url(value: Any, repository: str) -> str | None:
    url = str(value or "")
    prefix = f"https://github.com/{repository}/".lower()
    if url.lower().startswith(prefix) and not any(c in url for c in "\"'<> \n\r\t"):
        return url
    return None


def _item(raw: dict[str, Any], repository: str, matched_on: str) -> dict[str, Any] | None:
    """A search hit, sanitised; None if it is not from the target repository."""
    repo_url = str(raw.get("repository_url") or "").lower()
    if not repo_url.endswith(f"/repos/{repository}".lower()):
        return None
    pull = raw.get("pull_request")
    user = raw.get("user")
    return {
        "kind": "pull_request" if isinstance(pull, dict) else "issue",
        "number": raw.get("number") if isinstance(raw.get("number"), int) else None,
        "state": "open" if raw.get("state") == "open" else "closed",
        "merged": bool(isinstance(pull, dict) and pull.get("merged_at")),
        "author": _clean_title(user.get("login") if isinstance(user, dict) else "")[:60],
        "title": _clean_title(raw.get("title")),
        "url": _safe_url(raw.get("html_url"), repository),
        "matched_on": matched_on,
    }


def _search(
    gh: ReadOnlyGitHub, repository: str, term: str, errors: list[str]
) -> list[dict[str, Any]]:
    """Hits for ``term``; an incomplete answer is recorded, so it cannot prove absence."""
    body = gh.get_json(
        "/search/issues",
        params={"q": f'repo:{repository} "{term}"', "per_page": MAX_ITEMS},
    )
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise GitHubReadError("search answer has no item list")
    if body.get("incomplete_results"):
        errors.append(f"search {term}: GitHub marked the results incomplete")
    return [i for i in items if isinstance(i, dict)][:MAX_ITEMS]


def repository_advisories(gh: ReadOnlyGitHub, repository: str) -> list[dict[str, Any]]:
    """The advisories the project published about itself (public only)."""
    body = gh.get_json(
        f"/repos/{repository}/security-advisories",
        params={"state": "published", "per_page": 100},
    )
    if not isinstance(body, list):
        raise GitHubReadError("advisory answer is not a list")
    return [a for a in body if isinstance(a, dict)]


def _advisory_ids(advisory: dict[str, Any]) -> set[str]:
    ids = {str(advisory.get("ghsa_id") or ""), str(advisory.get("cve_id") or "")}
    for item in advisory.get("identifiers") or []:
        if isinstance(item, dict):
            ids.add(str(item.get("value") or ""))
    ids.discard("")
    return ids


def _search_name(finding: dict[str, Any]) -> str:
    """The package as a project's own issues spell it (Maven: group:artifact)."""
    package = str(finding.get("package") or "")
    if str(finding.get("ecosystem") or "") == "maven":
        return package.replace("/", ":", 1)
    return package


def _mentions(title: str, name: str) -> bool:
    pattern = r"(?<![\w.@/:-])" + re.escape(name.lower()) + r"(?![\w-])"
    return re.search(pattern, title.lower()) is not None


def classify(matches: list[dict[str, Any]], errors: list[str]) -> str:
    """The result class for what was found; failures block ``new`` only."""
    if any(m["kind"] == "pull_request" and m["state"] == "open" for m in matches):
        return REMEDIATION_IN_PROGRESS
    if any(m["kind"] == "advisory" or m["state"] == "open" for m in matches):
        return ALREADY_REPORTED
    if matches:
        return REPORTED_UNRESOLVED
    return INSUFFICIENT_EVIDENCE if errors else NEW


def check_existing(
    gh: ReadOnlyGitHub,
    finding: dict[str, Any],
    advisories: list[dict[str, Any]] | None,
    advisories_error: str | None = None,
) -> dict[str, Any]:
    """The existing-report result for one finding record.

    ``advisories`` is the repository's published advisory list, read once
    per repository; ``advisories_error`` says why it could not be read.
    """
    repository = str(finding["repository"])
    errors: list[str] = []
    if advisories_error:
        errors.append(f"repository advisories: {advisories_error}")
    matches: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    seen: set[tuple[str, Any]] = set()

    identifiers: list[str] = []
    if finding.get("fact_kind") == "security":
        identifiers = [str(finding["fact_id"]), *map(str, finding.get("aliases") or [])]
    identifiers = [i for i in dict.fromkeys(identifiers) if _SAFE_TERM.match(i)][:MAX_IDENTIFIERS]

    for advisory in advisories or []:
        hit = _advisory_ids(advisory) & set(identifiers)
        if hit:
            matches.append(
                {
                    "kind": "advisory",
                    "number": None,
                    "state": "published",
                    "merged": False,
                    "author": "",
                    "title": _clean_title(advisory.get("summary")),
                    "url": _safe_url(advisory.get("html_url"), repository),
                    "matched_on": sorted(hit)[0],
                }
            )

    for term in identifiers:
        try:
            hits = _search(gh, repository, term, errors)
        except GitHubReadError as exc:
            errors.append(f"search {term}: {exc}")
            continue
        for raw in hits:
            item = _item(raw, repository, term)
            if item and (item["kind"], item["number"]) not in seen:
                seen.add((item["kind"], item["number"]))
                matches.append(item)

    package = _search_name(finding)
    if _SAFE_TERM.match(package):
        try:
            hits = _search(gh, repository, package, errors)
        except GitHubReadError as exc:
            errors.append(f"search {package}: {exc}")
            hits = []
        for raw in hits:
            item = _item(raw, repository, package)
            if item is None or (item["kind"], item["number"]) in seen:
                continue
            seen.add((item["kind"], item["number"]))
            bot_bump = (
                item["kind"] == "pull_request"
                and item["state"] == "open"
                and item["author"] in DEPENDENCY_BOTS
                and _mentions(item["title"], package)
            )
            if bot_bump:
                item["matched_on"] = f"{item['author']} pull request for {package}"
                matches.append(item)
            else:
                candidates.append(item)
    else:
        errors.append("package name is not searchable as written")

    return {
        "result": classify(matches, errors),
        "matches": matches,
        "candidates": candidates,
        "identifiers": identifiers,
        "errors": errors,
    }
