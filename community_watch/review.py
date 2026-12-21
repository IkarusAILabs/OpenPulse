"""The private review report (CW5).

One Markdown file per run, for the reviewers only: it is marked private and
is never published as it is (``docs/community-watch/REPORTING_POLICY.md``).
Findings are ordered by review label, then by finding class (lifecycle and
upstream changes before advisories, which a project's own tooling is more
likely to have reported already), then by severity.

Every value that came from a target repository or an advisory is
third-party text. It is stripped of control and invisible characters and
escaped, so it cannot add links, images, HTML or table cells; a link is
written only when it points into the target repository on github.com.

Each "ready for review" finding ends with a reviewer line. Recording
whether it would be worth reporting, and why, is Phase 1's exit measure.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from collectors.errors import strip_unsafe
from community_watch import records

_LABEL_ORDER = {label: i for i, label in enumerate(records.REVIEW_LABELS)}
_KIND_ORDER = {records.LIFECYCLE: 0, records.CHANGE: 1, records.EVENT: 2, records.SECURITY: 3}
_SEVERITY_ORDER = {"CRITICAL": 0, "ACTION": 1, "REVIEW": 2, "WATCH": 3, "INFORMATIONAL": 4}
_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+!|~])")
_LABEL_TEXT = {
    records.READY: "Ready for review",
    records.NEEDS_VERIFICATION: "Needs verification",
    records.INTERNAL_ONLY: "Internal only",
}


def md(value: Any, limit: int = 300) -> str:
    """Third-party text, safe inside Markdown prose and table cells."""
    text = strip_unsafe(str(value if value is not None else ""))
    text = " ".join(text.split())[:limit]
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return _MD_SPECIAL.sub(r"\\\1", text)


def _link(text: str, url: Any) -> str:
    if isinstance(url, str) and url.startswith("https://github.com/"):
        return f"[{md(text)}](<{url}>)"
    return md(text)


def _sort_key(finding: dict[str, Any]) -> tuple:
    severity = str((finding.get("severity") or {}).get("value") or "")
    return (
        _LABEL_ORDER.get(finding.get("review_label"), 9),
        _KIND_ORDER.get(finding.get("fact_kind"), 9),
        _SEVERITY_ORDER.get(severity, 9),
        finding.get("repository", ""),
        finding.get("fingerprint", ""),
    )


def _finding(lines: list[str], finding: dict[str, Any]) -> None:
    existing = finding.get("existing") or {}
    version = finding.get("version")
    package = f"{finding.get('package')}" + (f" {version}" if version else "")
    lines.append(
        f"### {md(finding.get('repository'))}: {md(package)}, "
        f"{md(finding.get('fact_kind'))} {md(finding.get('fact_id'))}"
    )
    lines.append("")
    lines.append(f"- Fingerprint: `{md(finding.get('fingerprint'), 80)}`")
    commit = str(finding.get("commit") or "")
    paths = ", ".join(finding.get("paths") or [])
    lines.append(f"- Commit: `{md(commit[:12])}`; files: {md(paths)}")
    lines.append(
        f"- Verdict: {md(finding.get('relationship'))} via {md(finding.get('match_method'))}; "
        f"evidence confidence {md(finding.get('evidence_confidence'))}; "
        f"identity {md(finding.get('identity_status'))}"
    )
    if finding.get("aliases"):
        lines.append(f"- Also known as: {md(', '.join(finding['aliases']))}")
    severity = (finding.get("severity") or {}).get("value")
    lines.append(f"- Severity (as the source states it): {md(severity or 'not stated')}")
    exposure = finding.get("exposure") or {}
    lines.append(
        f"- Exposure: {md(exposure.get('basis'))}"
        + (f", scope {md(exposure['scope'])}" if exposure.get("scope") else "")
        + "; reachability not assessed"
    )
    coverage = finding.get("coverage") or {}
    lines.append(f"- Inspection coverage: {md(coverage.get('status'))}")
    for reason in (coverage.get("reasons") or [])[:5]:
        lines.append(f"  - {md(reason)}")
    lines.append(
        f"- Review label: **{_LABEL_TEXT.get(finding.get('review_label'), 'unknown')}**"
    )
    for reason in finding.get("review_label_reasons") or []:
        lines.append(f"  - {md(reason)}")
    lines.append(f"- Engine reason: {md(finding.get('reason'), 500)}")
    if finding.get("evidence"):
        lines.append(f"- Evidence sources: {md(', '.join(finding['evidence']))}")
    lines.append(f"- Existing reports: **{md(existing.get('result') or 'not checked')}**")
    for match in existing.get("matches") or []:
        ref = f"{match.get('kind')} #{match.get('number')}" if match.get("number") else "advisory"
        lines.append(
            f"  - {_link(ref, match.get('url'))} ({md(match.get('state'))}): "
            f"{md(match.get('title'), 200)}; matched on {md(match.get('matched_on'))}"
        )
    candidates = existing.get("candidates") or []
    if candidates:
        lines.append(
            f"  - {len(candidates)} item(s) mention the package; open them before deciding:"
        )
        for item in candidates[:5]:
            ref = f"{item.get('kind')} #{item.get('number')}"
            lines.append(
                f"    - {_link(ref, item.get('url'))} ({md(item.get('state'))}): "
                f"{md(item.get('title'), 200)}"
            )
    for error in existing.get("errors") or []:
        lines.append(f"  - read failed: {md(error)}")
    if finding.get("review_label") == records.READY:
        lines.append("")
        lines.append("Reviewer: worth reporting? [ ] yes [ ] no. Why:")
    lines.append("")


_INTEGRITY_TEXT = {
    "verified": "content hash verified against the run file and the store index",
    "file_only": "content hash verified against the run file; the store index has no entry for it",
    "not_recorded": "no content hash (stored before hashes were recorded)",
}


def render(run: dict[str, Any]) -> str:
    """The review report for one stored run."""
    repositories = run.get("repositories") or []
    findings = [f for repo in repositories for f in repo.get("findings") or []]
    labels = Counter(f.get("review_label") for f in findings)
    results = Counter((f.get("existing") or {}).get("result") for f in findings)
    lines = [
        f"# Community Watch review: run {md(run.get('run_id'))}",
        "",
        "> **Private. For reviewers only; do not publish or forward.** Findings here are "
        "unreviewed engine output about other people's projects. Nothing has been reported "
        "to any maintainer.",
        "",
        f"- OpenPulse {md(run.get('openpulse_version'))}; run {md(run.get('started_at'))} "
        f"to {md(run.get('finished_at'))}",
        f"- GitHub requests: {int(run.get('github_requests') or 0)}"
        + (f" of a budget of {int(run['github_request_budget'])}"
           if run.get("github_request_budget") else "")
        + ("; **rate limit reached**, later checks are insufficient evidence"
           if run.get("rate_limited") else "")
        + ("; **request budget spent**, later checks are insufficient evidence"
           if run.get("budget_exhausted") else ""),
        "- Stored run integrity: " + _INTEGRITY_TEXT.get(
            str(run.get("integrity")), "not checked (rendered from an unstored run)"
        ),
    ]
    if run.get("token_write_scopes"):
        lines.append(
            "- **Warning:** the token had write scopes "
            f"({md(', '.join(run['token_write_scopes']))}). Phase 1 needs none; "
            "use a read-only token."
        )
    lines += [
        f"- Repositories: {len(repositories)}; findings: {len(findings)}",
        "- Review labels: "
        + ", ".join(f"{_LABEL_TEXT[k]} {labels.get(k, 0)}" for k in records.REVIEW_LABELS),
        "- Existing reports: "
        + (", ".join(f"{md(k)} {v}" for k, v in sorted(results.items(), key=lambda i: str(i[0])))
           or "none"),
        "",
        "## Repositories",
        "",
        "| Repository | Status | Commit | Coverage | Dependencies | Findings | Notes |",
        "|---|---|---|---|---|---|---|",
    ]
    for repo in repositories:
        notes = [*(repo.get("eligibility") or {}).get("reasons", []), *repo.get("errors", [])]
        if repo.get("note"):
            notes.append(repo["note"])
        lines.append(
            f"| {md(repo.get('repository'))} | {md(repo.get('status'))} "
            f"| {md(str(repo.get('commit') or '')[:12])} | {md(repo.get('coverage') or '')} "
            f"| {int(repo.get('dependencies') or 0)} | {len(repo.get('findings') or [])} "
            f"| {md('; '.join(map(str, notes)), 300)} |"
        )
    resolved = run.get("resolved_since_last_run") or []
    if resolved:
        lines += ["", "## No longer detected (current dependency state)", ""]
        for entry in resolved:
            lines.append(
                f"- {md(entry.get('repository'))}: {md(entry.get('package'))} "
                f"{md(entry.get('fact_kind'))} {md(entry.get('fact_id'))} "
                f"(first seen {md(entry.get('first_seen'))})"
            )
    for label in records.REVIEW_LABELS:
        group = sorted((f for f in findings if f.get("review_label") == label), key=_sort_key)
        lines += ["", f"## {_LABEL_TEXT[label]} ({len(group)})", ""]
        if not group:
            lines.append("None.")
            continue
        for finding in group:
            _finding(lines, finding)
    return "\n".join(lines).rstrip() + "\n"
