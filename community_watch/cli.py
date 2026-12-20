"""``openpulse community-watch``: the pilot's two commands.

``assess`` runs the batch over a candidate list and stores the run;
``review`` renders the private review report from a stored run. Neither
writes to GitHub. The token comes from ``--github-token-file``,
``GITHUB_TOKEN`` or ``GH_TOKEN`` (never argv), and should carry no write
permission (``docs/community-watch/OPERATIONS.md``).
"""

from __future__ import annotations

import os
from pathlib import Path

import click

from community_watch import review as review_report
from community_watch import store as finding_store
from community_watch.assess import Engine, assess
from community_watch.candidates import CandidateError, load_candidates
from community_watch.github import DEFAULT_MAX_REQUESTS, ReadOnlyGitHub


def _gh(token: str | None) -> ReadOnlyGitHub:
    """The GitHub client (a seam: tests pass a recorded transport)."""
    return ReadOnlyGitHub(token)


def _engine() -> Engine:
    """The engine steps (a seam: tests pass recorded ones)."""
    return Engine()


@click.group(name="community-watch")
def community_watch_group():
    """Community Watch pilot: assess a curated list of repositories, read-only."""


@community_watch_group.command(name="assess")
@click.option(
    "--candidates",
    "candidates_file",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Candidate list (YAML, version 1)",
)
@click.option(
    "--store",
    "store_dir",
    required=True,
    type=click.Path(file_okay=False),
    help="Private finding store (e.g. .openpulse/community-watch; never a tracked path)",
)
@click.option(
    "--github-token-file",
    type=click.Path(exists=True, dir_okay=False),
    default=None,
    help="Read a GitHub token from PATH (else GITHUB_TOKEN or GH_TOKEN); no write scope needed",
)
@click.option(
    "--event",
    "event_files",
    multiple=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Extra curated event JSON to check against (repeatable)",
)
@click.option(
    "--max-repositories",
    default=50,
    show_default=True,
    type=click.IntRange(min=1, max=100),
    help="Assess at most this many candidates from the top of the list",
)
@click.option(
    "--max-requests",
    default=DEFAULT_MAX_REQUESTS,
    show_default=True,
    type=click.IntRange(min=1, max=10000),
    help="Send at most this many Community Watch GitHub requests in the run; "
    "checks past it are recorded as insufficient evidence",
)
def assess_command(
    candidates_file, store_dir, github_token_file, event_files, max_repositories, max_requests
):
    """Assess every candidate and store the run. Reads only; writes nothing to GitHub."""
    from cli.main import _echo, _load_event, _warn_if_token_file_shared
    from core.github_reader import get_github_token

    try:
        candidates = load_candidates(candidates_file)
    except CandidateError as exc:
        raise click.ClickException(f"{candidates_file}: {exc}") from exc
    if len(candidates) > max_repositories:
        _echo(
            f"! {len(candidates)} candidates; assessing the first {max_repositories} "
            "(--max-repositories)",
            err=True,
        )
        candidates = candidates[:max_repositories]
    _warn_if_token_file_shared(github_token_file)
    try:
        token = get_github_token(None, github_token_file)
    except OSError as exc:
        raise click.ClickException(f"cannot read GitHub token file: {exc.strerror or exc}") from exc
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    if not token:
        _echo(
            "! no GitHub token: the anonymous limit (60 requests an hour) will not cover a "
            "batch; checks that cannot run are recorded as insufficient evidence",
            err=True,
        )
    extra_events = [_load_event(path) for path in event_files]
    root = finding_store.open_store(store_dir)
    with _gh(token) as gh:
        gh.max_requests = max_requests
        run = assess(
            candidates,
            gh=gh,
            token=token,
            engine=_engine(),
            extra_events=extra_events,
            progress=_echo,
        )
    if run["budget_exhausted"]:
        _echo(
            f"! the request budget ({max_requests}) was spent: later checks are recorded as "
            "insufficient evidence and later repositories as failed (--max-requests)",
            err=True,
        )
    if run["token_write_scopes"]:
        _echo(
            "! warning: the GitHub token has write scopes "
            f"({', '.join(run['token_write_scopes'])}); Community Watch needs none",
            err=True,
        )
    try:
        with finding_store.lock(root):
            run["run_id"] = finding_store.new_run_id(root, run["run_id"])
            run = finding_store.record_run(root, run)
    except TimeoutError as exc:
        raise click.ClickException(str(exc)) from exc
    findings = sum(len(r["findings"]) for r in run["repositories"])
    failed = sum(1 for r in run["repositories"] if r["status"] == "failed")
    _echo(
        f"run {run['run_id']}: {len(run['repositories'])} repositor(ies), {findings} finding(s), "
        f"{failed} failed, {len(run['resolved_since_last_run'])} no longer detected; "
        f"{run['github_requests']} GitHub request(s)"
    )
    _echo(f"stored in {Path(root) / finding_store.RUNS / (run['run_id'] + '.json')}")
    _echo(f"next: openpulse community-watch review --store {store_dir} --out REVIEW.md")


@community_watch_group.command(name="review")
@click.option(
    "--store",
    "store_dir",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Finding store written by `community-watch assess`",
)
@click.option("--run", "run_id", default=None, help="Run id (default: the latest run)")
@click.option(
    "--out",
    required=True,
    type=click.Path(dir_okay=False),
    help="Where to write the private review report (Markdown)",
)
def review_command(store_dir, run_id, out):
    """Write the private review report for a stored run. Never publishes anything."""
    from cli.main import _echo

    try:
        run = finding_store.load_run(Path(store_dir), run_id)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    text = review_report.render(run)
    path = Path(out)
    path.write_text(text, encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o600)
    _echo(f"wrote {path} (private: for reviewers only)")
