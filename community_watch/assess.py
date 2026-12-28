"""Batch assessment (CW2): the existing engine, once per candidate.

For each repository on the candidate list:

1. eligibility, read from GitHub and recorded: public, not archived, not
   disabled (a candidate that fails is skipped with its reason);
2. inventory at the default branch's pinned commit (``core.github_reader``);
3. discovery of the advisories and upstream changes the dependencies name
   (``core.discovery``: OSV bundles, repository and registry events);
4. verdicts (``core.risk.check.check_watchlist``), unchanged;
5. finding records (``community_watch.records``);
6. the existing-report check for each finding (``community_watch.existing``).

Each repository is assessed on its own: a failure is recorded with its
redacted message and the batch continues. The engine steps are passed in
as :class:`Engine` so tests run the whole batch offline on recorded
answers; the defaults are the live functions ``check --github-repo`` and
``discover`` use.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from collectors.errors import redact
from community_watch import existing as existing_check
from community_watch import records
from community_watch.candidates import Candidate
from community_watch.github import GitHubReadError, ReadOnlyGitHub
from core.advisory_queries import QUERIED
from core.risk.check import check_watchlist
from core.schema.models import OSSEvent
from core.version import openpulse_version

ASSESSED = "assessed"
SKIPPED = "skipped"
FAILED = "failed"


def _live_inspect(repository: str, token: str | None):
    from core.github_reader import inspect_github_repo

    return inspect_github_repo(repository, cli_token=token)


def _live_discover(deps: list[dict[str, Any]], token: str | None):
    from core.discovery import discover

    return discover(deps, token)


@dataclass
class Engine:
    """The existing engine's steps (live by default; tests pass recorded ones)."""

    inspect: Callable[[str, str | None], Any] = _live_inspect
    discover: Callable[[list[dict[str, Any]], str | None], Any] = _live_discover


def _utc(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _eligibility(meta: Any) -> tuple[bool, list[str], dict[str, Any]]:
    if not isinstance(meta, dict):
        return False, ["repository metadata is not an object"], {}
    facts = {
        "private": bool(meta.get("private")),
        "archived": bool(meta.get("archived")),
        "disabled": bool(meta.get("disabled")),
        "fork": bool(meta.get("fork")),
        "default_branch": str(meta.get("default_branch") or ""),
    }
    reasons = []
    if facts["private"] or meta.get("visibility") not in (None, "public"):
        reasons.append("not a public repository")
    if facts["archived"]:
        reasons.append("archived: the project is not taking changes")
    if facts["disabled"]:
        reasons.append("disabled on GitHub")
    return not reasons, reasons, facts


def assess_repository(
    candidate: Candidate,
    *,
    gh: ReadOnlyGitHub,
    token: str | None,
    engine: Engine,
    extra_events: list[OSSEvent],
) -> dict[str, Any]:
    """One repository's assessment record; never raises for its own failures."""
    repository = candidate.repository
    out: dict[str, Any] = {
        "repository": repository,
        "candidate": candidate.as_dict(),
        "status": FAILED,
        "errors": [],
        "findings": [],
    }
    step = "repository metadata"
    try:
        eligible, reasons, facts = _eligibility(gh.get_json(f"/repos/{repository}"))
        out["eligibility"] = {"eligible": eligible, "reasons": reasons, **facts}
        if not eligible:
            out["status"] = SKIPPED
            return out

        step = "inventory"
        inspection = engine.inspect(repository, token)
        out.update(
            commit=inspection.commit,
            branch=inspection.branch,
            coverage=inspection.coverage,
            coverage_reasons=[redact(str(r)) for r in inspection.coverage_reasons],
            dependencies=len(inspection.dependencies),
        )
        out["errors"].extend(
            redact(str(e.get("safe_message") or "error")) for e in inspection.errors
        )
        if inspection.coverage == "FAILED":
            return out
        deps = list(inspection.dependencies)
        if not deps:
            out["status"] = ASSESSED
            out["note"] = "no checkable dependencies at this commit"
            return out

        step = "discovery"
        found = engine.discover(deps, token)
        out["discovery"] = {
            "events": len(found.events),
            "advisories": found.advisories,
            "unmapped": len(found.unmapped),
            "not_probed": len(found.skipped_targets),
            # Packages without an advisory answer: the store must not read a
            # security finding that is gone for one of these as fixed.
            "not_queried": [
                list(records.dependency_key(q)) for q in found.queries if q["status"] != QUERIED
            ],
            "errors": [f"{t.kind} {t.name}: {redact(m)}" for t, m in found.errors],
        }

        step = "verdicts"
        events = [*found.events, *extra_events]
        verdicts = check_watchlist(deps, events, found.bundles)
        findings = records.records_from_verdicts(
            repository, inspection.commit, deps, verdicts, events, found.bundles
        )

        step = "existing-report check"
        advisories: list[dict[str, Any]] | None = None
        advisories_error = None
        if findings:
            try:
                advisories = existing_check.repository_advisories(gh, repository)
            except GitHubReadError as exc:
                advisories_error = str(exc)
        for finding in findings:
            finding["existing"] = existing_check.check_existing(
                gh, finding, advisories, advisories_error
            )
        out["findings"] = findings
        out["status"] = ASSESSED
    except Exception as exc:
        out["errors"].append(f"{step}: {redact(f'{type(exc).__name__}: {exc}')}")
    return out


def assess(
    candidates: Iterable[Candidate],
    *,
    gh: ReadOnlyGitHub,
    token: str | None,
    engine: Engine | None = None,
    extra_events: list[OSSEvent] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    progress: Callable[[str], None] = lambda _line: None,
) -> dict[str, Any]:
    """Assess every candidate; returns the run (not yet stored)."""
    engine = engine or Engine()
    started = now()
    repositories = []
    for candidate in candidates:
        progress(f"assessing {candidate.repository}")
        result = assess_repository(
            candidate, gh=gh, token=token, engine=engine, extra_events=list(extra_events or [])
        )
        progress(
            f"{candidate.repository}: {result['status']}, {len(result['findings'])} finding(s)"
            + (f", {len(result['errors'])} error(s)" if result["errors"] else "")
        )
        repositories.append(result)
    finished = now()
    return {
        "kind": "openpulse-community-watch-run",
        "version": 1,
        "openpulse_version": openpulse_version(),
        "started_at": _utc(started),
        "finished_at": _utc(finished),
        "run_id": started.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "github_requests": gh.requests,
        "github_request_budget": gh.max_requests,
        "budget_exhausted": gh.budget_exhausted,
        "rate_limited": gh.rate_limited,
        "token_write_scopes": gh.write_scopes(),
        "repositories": repositories,
    }
