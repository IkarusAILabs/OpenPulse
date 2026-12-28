"""Community Watch pilot (decision 26, CW1-CW6): offline, on recorded answers.

No test here touches the network: GitHub answers come from an
``httpx.MockTransport`` that logs every request, and the engine's
networked steps (inventory, discovery) are recorded results. The verdicts
themselves come from the real, unchanged ``core.risk.check``.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest
import yaml
from click.testing import CliRunner

from community_watch import cli as cw_cli
from community_watch import existing, records, review, store
from community_watch.assess import Engine, assess
from community_watch.candidates import (
    Candidate,
    CandidateError,
    load_candidates,
    parse_candidates,
)
from community_watch.github import BudgetExhausted, GitHubReadError, RateLimited, ReadOnlyGitHub
from core.discovery import DiscoveryResult
from core.github_reader import RepoInspection
from core.risk.check import check_watchlist

REPO = "example-org/agent-kit"
COMMIT = "a" * 40
CVE = "CVE-2026-0100"
GHSA = "GHSA-aaaa-bbbb-cccc"
ROOT = Path(__file__).resolve().parents[1]


# --- recorded inputs ---------------------------------------------------------


def _osv(fixed: str = "5.1.1") -> dict:
    return {
        "osv": [
            {
                "collector": "osv",
                "package": "django",
                "ecosystem": "PyPI",
                "id": CVE,
                "aliases": [GHSA],
                "severity": [{"score": 8.0}],
                "affected": [
                    {
                        "package": "django",
                        "ecosystem": "PyPI",
                        "ranges": [
                            {
                                "type": "ECOSYSTEM",
                                "events": [{"introduced": "0"}, {"fixed": fixed}],
                            }
                        ],
                        "fixed": [fixed],
                        "versions": [],
                    }
                ],
                "references": [],
            }
        ]
    }


def _dep(version: str | None = "5.0", coverage: str = "COMPLETE", path: str = "uv.lock") -> dict:
    return {
        "kind": "package",
        "package": "django",
        "ecosystem": "PyPI",
        "version": version,
        "path": path,
        "source": "github",
        "repository": REPO,
        "inspection_coverage": coverage,
        "inspection_coverage_reasons": [] if coverage == "COMPLETE" else ["file cap reached"],
    }


def _candidate(repository: str = REPO) -> Candidate:
    return Candidate(
        repository=repository,
        reason="agent framework several pilot MCP servers depend on",
        added_by="reviewer-a",
        added_on="2026-12-19",
        category="agent-framework",
    )


class FakeEngine:
    """Recorded inventory and discovery results, per repository."""

    def __init__(self, inventories: dict, bundles: dict | None = None):
        self.inventories = inventories
        self.bundles = {"django": _osv()} if bundles is None else bundles

    def inspect(self, repository: str, _token):
        value = self.inventories[repository]
        if isinstance(value, Exception):
            raise value
        deps, coverage = value
        return RepoInspection(
            dependencies=[dict(d) for d in deps],
            coverage=coverage,
            coverage_reasons=[] if coverage == "COMPLETE" else ["file cap reached"],
            branch="main",
            commit=COMMIT,
        )

    def discover(self, _deps, _token):
        return DiscoveryResult(bundles=self.bundles, advisories=len(self.bundles))

    def engine(self) -> Engine:
        return Engine(inspect=self.inspect, discover=self.discover)


def _hit(number, title, *, pr=False, state="open", author="someone", repo=REPO, url=None):
    item = {
        "number": number,
        "title": title,
        "state": state,
        "user": {"login": author},
        "repository_url": f"https://api.github.com/repos/{repo}",
        "html_url": url or f"https://github.com/{repo}/{'pull' if pr else 'issues'}/{number}",
    }
    if pr:
        item["pull_request"] = {"merged_at": None}
    return item


class FakeGitHub:
    """Recorded GitHub REST answers. Every request is logged in ``seen``."""

    def __init__(self, *, metas=None, advisories=None, search=None, status=None, headers=None):
        self.metas = metas or {}
        self.advisories = advisories or {}
        self.search = search or {}
        self.status = status or {}
        self.headers = headers or {}
        self.seen: list[tuple[str, str, str | None]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        query = request.url.params.get("q")
        self.seen.append((request.method, path, query))
        for prefix, (code, headers, body) in self.status.items():
            if path.startswith(prefix):
                return httpx.Response(code, headers=headers, json=body)
        if path == "/search/issues":
            term = re.search(r'"(.*)"', query or "").group(1)
            items = self.search.get(term, [])
            return httpx.Response(
                200, headers=self.headers, json={"total_count": len(items), "items": items}
            )
        if path.endswith("/security-advisories"):
            repo = path[len("/repos/") : -len("/security-advisories")]
            return httpx.Response(200, headers=self.headers, json=self.advisories.get(repo, []))
        if path.startswith("/repos/"):
            meta = {"private": False, "visibility": "public", "archived": False,
                    "disabled": False, "default_branch": "main"}
            meta.update(self.metas.get(path[len("/repos/") :], {}))
            return httpx.Response(200, headers=self.headers, json=meta)
        return httpx.Response(404, json={"message": "Not Found"})

    def client(self, sleep=lambda _s: None, clock=None, max_requests=None) -> ReadOnlyGitHub:
        kwargs = {"clock": clock} if clock else {}
        return ReadOnlyGitHub(
            "t",
            transport=httpx.MockTransport(self),
            search_interval=0,
            sleep=sleep,
            max_requests=max_requests,
            **kwargs,
        )


def _finding(**overrides) -> dict:
    return {
        "repository": REPO,
        "ecosystem": "pypi",
        "package": "django",
        "fact_kind": "security",
        "fact_id": CVE,
        "aliases": [GHSA],
        **overrides,
    }


def _at(day: int):
    moment = datetime(2026, 12, day, 9, 0, tzinfo=timezone.utc)
    return lambda: moment


# --- CW1: candidate list -----------------------------------------------------


def _entry(**overrides) -> dict:
    return {
        "repository": REPO,
        "category": "agent-framework",
        "reason": "agent framework",
        "added_by": "reviewer-a",
        "added_on": date(2026, 12, 19),
        **overrides,
    }


def test_candidate_list_parses_and_normalises():
    second = _entry(repository="b-org/b", added_on="2026-12-01")
    found = parse_candidates({"version": 1, "candidates": [_entry(), second]})
    assert [c.repository for c in found] == [REPO, "b-org/b"]
    assert found[0].added_on == "2026-12-19"
    assert found[1].as_dict()["added_on"] == "2026-12-01"


@pytest.mark.parametrize(
    "doc",
    [
        [],
        {"version": 2, "candidates": [_entry()]},
        {"version": 1, "candidates": [_entry()], "extra": 1},
        {"version": 1, "candidates": []},
        {"version": 1, "candidates": ["example-org/agent-kit"]},
        {"version": 1, "candidates": [{k: v for k, v in _entry().items() if k != "added_by"}]},
        {"version": 1, "candidates": [_entry(stars=900)]},
        {"version": 1, "candidates": [_entry(repository="https://github.com/a/b")]},
        {"version": 1, "candidates": [_entry(repository="a/b/c")]},
        {"version": 1, "candidates": [_entry(repository="a/..")]},
        {"version": 1, "candidates": [_entry(category="popular")]},
        {"version": 1, "candidates": [_entry(reason="ok‮evil")]},
        {"version": 1, "candidates": [_entry(added_on="soon")]},
        {"version": 1, "candidates": [_entry(), _entry(repository=REPO.upper())]},
        {"version": 1, "candidates": [_entry(repository=f"o/r{i}") for i in range(101)]},
    ],
)
def test_candidate_list_rejects_invalid(doc):
    with pytest.raises(CandidateError):
        parse_candidates(doc)


def test_candidate_file_size_is_capped(tmp_path, monkeypatch):
    from community_watch import candidates

    path = tmp_path / "c.yaml"
    path.write_text(yaml.safe_dump({"version": 1, "candidates": [_entry()]}), encoding="utf-8")
    monkeypatch.setattr(candidates, "MAX_FILE_BYTES", 10)
    with pytest.raises(CandidateError, match="limit"):
        load_candidates(path)


def test_example_candidate_file_is_valid():
    found = load_candidates(ROOT / "docs" / "community-watch" / "candidates.example.yaml")
    assert {c.repository for c in found} == {"example-org/agent-kit", "example-org/mcp-files"}


# --- CW3: fingerprint and finding records ------------------------------------


def test_fingerprint_is_stable_and_case_insensitive_on_repository():
    one = records.fingerprint(REPO, "pypi", "django", "security", CVE)
    assert one == records.fingerprint(REPO.upper(), "PyPI", "django", "security", CVE)
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", one)
    assert one != records.fingerprint(REPO, "pypi", "django", "security", "CVE-2026-0101")
    assert one != records.fingerprint("other/repo", "pypi", "django", "security", CVE)


def test_dependency_key_normalises_names():
    assert records.dependency_key(
        {"kind": "package", "ecosystem": "PyPI", "package": "Django_Rest.Framework"}
    ) == ("pypi", "django-rest-framework")
    assert records.dependency_key(
        {"kind": "image", "ref": "docker.io/library/redis:7.2@sha256:abc"}
    ) == ("container", "docker.io/library/redis")


def _records(dep: dict, bundles: dict | None = None) -> list[dict]:
    bundles = {"django": _osv()} if bundles is None else bundles
    verdicts = check_watchlist([dep], [], bundles)
    return records.records_from_verdicts(REPO, COMMIT, [dep], verdicts, [], bundles)


def test_affected_version_makes_one_ready_record():
    [record] = _records(_dep("5.0"))
    assert record["fact_kind"] == "security"
    assert record["fact_id"] == CVE
    assert record["aliases"] == [GHSA]
    assert record["relationship"] == "AFFECTS_VERSION"
    assert record["review_label"] == records.READY
    assert record["exposure"] == {
        "basis": "exact_version_in_lockfile",
        "reachability": "not_assessed",
    }
    assert record["state"] == "detected"
    assert record["paths"] == ["uv.lock"]


def test_version_bump_keeps_the_fingerprint():
    [before] = _records(_dep("5.0"))
    [after] = _records(_dep("5.0.3"))
    assert before["fingerprint"] == after["fingerprint"]
    assert before["version"] != after["version"]


def test_fixed_version_makes_no_record():
    assert _records(_dep("5.2")) == []


def test_partial_coverage_needs_verification():
    [record] = _records(_dep("5.0", coverage="PARTIAL"))
    assert record["review_label"] == records.NEEDS_VERIFICATION
    assert any("PARTIAL" in r for r in record["review_label_reasons"])


def test_no_version_is_never_ready():
    for record in _records(_dep(None)):
        assert record["review_label"] != records.READY


def test_manifest_version_is_not_called_a_lockfile_pin():
    [record] = _records(_dep("5.0", path="requirements.txt"))
    assert record["exposure"]["basis"] == "version_declared"


@pytest.mark.parametrize(
    ("cause", "label"),
    [
        ({"relationship": "RELATED"}, records.NEEDS_VERIFICATION),
        ({"relationship": "AFFECTS_PROJECT"}, records.NEEDS_VERIFICATION),
        (
            {"relationship": "AFFECTS_VERSION", "identity_status": "REVIEW_REQUIRED",
             "evidence_confidence": "EMERGING"},
            records.NEEDS_VERIFICATION,
        ),
        (
            {"relationship": "AFFECTS_VERSION", "evidence_confidence": "UNVERIFIED"},
            records.NEEDS_VERIFICATION,
        ),
        (
            {"relationship": "AFFECTS_PACKAGE", "evidence_confidence": "EMERGING"},
            records.NEEDS_VERIFICATION,
        ),
        (
            {"relationship": "AFFECTS_VERSION", "event_type": "PROJECT_ARCHIVED",
             "evidence_confidence": "CONFIRMED"},
            records.INTERNAL_ONLY,
        ),
        (
            {"relationship": "AFFECTS_VERSION", "evidence_confidence": "EMERGING",
             "identity_status": "VERIFIED"},
            records.READY,
        ),
    ],
)
def test_review_label_is_derived_from_the_verdict(cause, label):
    assert records.review_label(cause, _dep("5.0"), "COMPLETE")[0] == label


# --- read-only GitHub client --------------------------------------------------


def test_client_has_no_write_method():
    for name in ("post", "put", "patch", "delete", "request", "send"):
        assert not hasattr(ReadOnlyGitHub, name), name


def test_package_source_sends_no_write_request():
    write = re.compile(r"\.(post|put|patch|delete)\(|[\"'](POST|PUT|PATCH|DELETE)[\"']")
    for path in (ROOT / "community_watch").glob("*.py"):
        assert not write.search(path.read_text(encoding="utf-8")), path.name


def test_core_never_imports_community_watch():
    for path in (ROOT / "core").rglob("*.py"):
        assert "community_watch" not in path.read_text(encoding="utf-8"), path


def test_client_refuses_paths_outside_the_api():
    gh = FakeGitHub().client()
    for path in ("https://example.com/x", "repos/a/b", "/repos/../x"):
        with pytest.raises(GitHubReadError):
            gh.get_json(path)


def test_rate_limit_stops_all_later_requests():
    fake = FakeGitHub(
        status={"/search/": (403, {"x-ratelimit-remaining": "0"}, {"message": "rate limit"})}
    )
    gh = fake.client()
    with pytest.raises(RateLimited):
        gh.get_json("/search/issues", params={"q": 'repo:a/b "x"'})
    sent = len(fake.seen)
    with pytest.raises(RateLimited):
        gh.get_json(f"/repos/{REPO}")
    assert len(fake.seen) == sent
    assert gh.rate_limited


def test_request_budget_stops_all_later_requests():
    fake = FakeGitHub()
    gh = fake.client(max_requests=2)
    gh.get_json(f"/repos/{REPO}")
    gh.get_json(f"/repos/{REPO}")
    with pytest.raises(BudgetExhausted):
        gh.get_json(f"/repos/{REPO}")
    with pytest.raises(BudgetExhausted):
        gh.get_json("/search/issues", params={"q": 'repo:a/b "x"'})
    assert len(fake.seen) == 2
    assert gh.requests == 2
    assert gh.budget_exhausted


def test_search_is_paced():
    slept: list[float] = []
    ticks = iter([0.0, 0.0, 0.5, 0.5])
    fake = FakeGitHub()
    gh = ReadOnlyGitHub(
        "t",
        transport=httpx.MockTransport(fake),
        search_interval=2.0,
        sleep=slept.append,
        clock=lambda: next(ticks),
    )
    gh.get_json("/search/issues", params={"q": 'repo:a/b "x"'})
    gh.get_json("/search/issues", params={"q": 'repo:a/b "y"'})
    assert slept == [1.5]


def test_write_scopes_of_a_classic_token_are_reported():
    gh = FakeGitHub(headers={"x-oauth-scopes": "public_repo, read:org, write:packages"}).client()
    gh.get_json(f"/repos/{REPO}")
    assert gh.write_scopes() == ["public_repo", "write:packages"]


# --- CW4: existing-report check ----------------------------------------------


def _check(fake: FakeGitHub, finding: dict | None = None, advisories=None, error=None) -> dict:
    return existing.check_existing(fake.client(), finding or _finding(), advisories, error)


def test_nothing_found_is_new_and_only_reads():
    fake = FakeGitHub()
    result = _check(fake, advisories=[])
    assert result["result"] == existing.NEW
    assert result["identifiers"] == [CVE, GHSA]
    assert {method for method, _, _ in fake.seen} == {"GET"}
    assert [q for _, _, q in fake.seen] == [
        f'repo:{REPO} "{CVE}"',
        f'repo:{REPO} "{GHSA}"',
        f'repo:{REPO} "django"',
    ]


def test_open_issue_naming_the_advisory_is_already_reported():
    fake = FakeGitHub(search={CVE: [_hit(12, f"Upgrade django for {CVE}")]})
    result = _check(fake, advisories=[])
    assert result["result"] == existing.ALREADY_REPORTED
    assert result["matches"][0]["url"] == f"https://github.com/{REPO}/issues/12"


def test_open_pull_request_naming_an_alias_is_remediation_in_progress():
    fake = FakeGitHub(search={GHSA: [_hit(13, "Bump django", pr=True)]})
    assert _check(fake, advisories=[])["result"] == existing.REMEDIATION_IN_PROGRESS


def test_dependency_bot_pull_request_is_remediation_in_progress():
    bot = _hit(14, "Bump django from 5.0 to 5.1.1", pr=True, author="dependabot[bot]")
    fake = FakeGitHub(search={"django": [bot]})
    result = _check(fake, advisories=[])
    assert result["result"] == existing.REMEDIATION_IN_PROGRESS
    assert result["candidates"] == []


def test_plain_text_mention_is_only_a_candidate():
    fake = FakeGitHub(
        search={
            "django": [
                _hit(15, "Question about django settings"),
                _hit(16, "Bump django-extensions", pr=True, author="dependabot[bot]"),
            ]
        }
    )
    result = _check(fake, advisories=[])
    assert result["result"] == existing.NEW
    assert [c["number"] for c in result["candidates"]] == [15, 16]


def test_closed_issue_with_finding_still_present_is_reported_unresolved():
    fake = FakeGitHub(search={CVE: [_hit(17, CVE, state="closed")]})
    assert _check(fake, advisories=[])["result"] == existing.REPORTED_UNRESOLVED


def test_published_repository_advisory_is_already_reported():
    advisory = {
        "ghsa_id": "GHSA-zzzz-zzzz-zzzz",
        "cve_id": CVE,
        "summary": "Upstream django issue",
        "html_url": f"https://github.com/{REPO}/security/advisories/GHSA-zzzz-zzzz-zzzz",
    }
    result = _check(FakeGitHub(), advisories=[advisory])
    assert result["result"] == existing.ALREADY_REPORTED
    assert result["matches"][0]["kind"] == "advisory"


def test_failed_search_is_insufficient_evidence_never_new():
    fake = FakeGitHub(status={"/search/": (500, {}, {"message": "boom"})})
    result = _check(fake, advisories=[])
    assert result["result"] == existing.INSUFFICIENT_EVIDENCE
    assert result["errors"]


def test_incomplete_search_is_insufficient_evidence():
    class Incomplete(FakeGitHub):
        def __call__(self, request):
            response = super().__call__(request)
            if request.url.path == "/search/issues":
                return httpx.Response(200, json={"incomplete_results": True, "items": []})
            return response

    result = _check(Incomplete(), advisories=[])
    assert result["result"] == existing.INSUFFICIENT_EVIDENCE


def test_unreadable_advisories_block_new():
    result = _check(FakeGitHub(), advisories=None, error="GitHub answered 403")
    assert result["result"] == existing.INSUFFICIENT_EVIDENCE


def test_a_match_still_counts_when_another_read_failed():
    fake = FakeGitHub(search={CVE: [_hit(18, CVE)]})
    result = _check(fake, advisories=None, error="GitHub answered 500")
    assert result["result"] == existing.ALREADY_REPORTED


def test_lifecycle_fact_searches_only_the_package():
    fake = FakeGitHub()
    finding = _finding(fact_kind="lifecycle", fact_id="EOL:4.2", aliases=[])
    result = _check(fake, finding, advisories=[])
    assert result["identifiers"] == []
    assert [q for _, _, q in fake.seen] == [f'repo:{REPO} "django"']


def test_maven_package_is_searched_as_group_and_artifact():
    fake = FakeGitHub()
    finding = _finding(ecosystem="maven", package="org.example/lib", fact_kind="lifecycle",
                       fact_id="EOL:1", aliases=[])
    _check(fake, finding, advisories=[])
    assert fake.seen[-1][2] == f'repo:{REPO} "org.example:lib"'


def test_third_party_hits_are_sanitised():
    hostile = _hit(
        19,
        "fix‮ [x](javascript:alert(1))",
        url="https://evil.example/phish",
    )
    elsewhere = _hit(20, CVE, repo="other-org/other")
    fake = FakeGitHub(search={CVE: [hostile, elsewhere]})
    result = _check(fake, advisories=[])
    [match] = result["matches"]
    assert match["number"] == 19
    assert match["url"] is None
    assert "‮" not in match["title"]


# --- CW2 + CW3: batch, store, idempotency -------------------------------------


def _run(
    engine: FakeEngine, fake: FakeGitHub, day: int, candidates=None, max_requests=None
) -> dict:
    return assess(
        candidates or [_candidate()],
        gh=fake.client(max_requests=max_requests),
        token="t",
        engine=engine.engine(),
        now=_at(day),
    )


def _store_run(root: Path, run: dict) -> dict:
    with store.lock(root):
        run["run_id"] = store.new_run_id(root, run["run_id"])
        return store.record_run(root, run)


def test_batch_isolates_failures_and_skips_ineligible(tmp_path):
    engine = FakeEngine(
        {
            REPO: ([_dep("5.0")], "COMPLETE"),
            "example-org/broken": RuntimeError("tree read failed"),
        }
    )
    fake = FakeGitHub(metas={"example-org/archived": {"archived": True}})
    run = _run(
        engine,
        fake,
        19,
        [_candidate("example-org/broken"), _candidate("example-org/archived"), _candidate()],
    )
    by_repo = {r["repository"]: r for r in run["repositories"]}
    assert by_repo["example-org/broken"]["status"] == "failed"
    assert "inventory" in by_repo["example-org/broken"]["errors"][0]
    assert by_repo["example-org/archived"]["status"] == "skipped"
    assert by_repo[REPO]["status"] == "assessed"
    [finding] = by_repo[REPO]["findings"]
    assert finding["existing"]["result"] == existing.NEW
    assert {method for method, _, _ in fake.seen} == {"GET"}
    assert run["github_requests"] == len(fake.seen)


def test_spent_budget_is_insufficient_evidence_never_new():
    engine = FakeEngine(
        {REPO: ([_dep("5.0")], "COMPLETE"), "example-org/later": ([_dep("5.0")], "COMPLETE")}
    )
    fake = FakeGitHub()
    # Two requests: the first repository's metadata and its advisory list.
    run = _run(engine, fake, 19, [_candidate(), _candidate("example-org/later")], max_requests=2)
    first, later = run["repositories"]
    [finding] = first["findings"]
    assert finding["existing"]["result"] == existing.INSUFFICIENT_EVIDENCE
    assert any("budget" in e for e in finding["existing"]["errors"])
    assert later["status"] == "failed"
    assert "budget" in later["errors"][0]
    assert run["budget_exhausted"] is True
    assert run["github_request_budget"] == 2
    assert run["github_requests"] == len(fake.seen) == 2
    assert "request budget spent" in review.render(run)


def test_rerun_is_idempotent(tmp_path):
    root = store.open_store(tmp_path / "store")
    engine = FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")})
    first = _store_run(root, _run(engine, FakeGitHub(), 19))
    index_one = store.load_index(root)
    second = _store_run(root, _run(engine, FakeGitHub(), 20))
    index_two = store.load_index(root)
    assert set(index_one["findings"]) == set(index_two["findings"])
    assert len(index_two["findings"]) == 1
    [entry] = index_two["findings"].values()
    assert entry["first_run"] == first["run_id"]
    assert entry["last_run"] == second["run_id"]
    assert entry["state"] == "detected"
    assert store.run_ids(root) == [first["run_id"], second["run_id"]]


@pytest.mark.parametrize("status", ["failed", "over_limit"])
def test_a_package_osv_did_not_answer_for_is_never_concluded_fixed(tmp_path, status):
    root = store.open_store(tmp_path / "store")
    _store_run(root, _run(FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")}), FakeGitHub(), 19))

    def discover(deps, _token):
        query = {"ecosystem": "PyPI", "package": deps[0]["package"], "status": status}
        return DiscoveryResult(queries=[{**query, "advisories": 0, "detail": "HTTP 503"}])

    engine = FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")})
    engine.discover = discover
    later = _store_run(root, _run(engine, FakeGitHub(), 20))
    assert later["repositories"][0]["discovery"]["not_queried"]
    assert later["resolved_since_last_run"] == []
    [entry] = store.load_index(root)["findings"].values()
    assert entry["state"] == "detected"


def test_same_second_runs_do_not_overwrite(tmp_path):
    root = store.open_store(tmp_path / "store")
    engine = FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")})
    one = _store_run(root, _run(engine, FakeGitHub(), 19))
    two = _store_run(root, _run(engine, FakeGitHub(), 19))
    assert one["run_id"] != two["run_id"]
    assert len(store.run_ids(root)) == 2


def test_fixed_on_reassessment_from_current_state(tmp_path):
    root = store.open_store(tmp_path / "store")
    _store_run(root, _run(FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")}), FakeGitHub(), 19))
    later = _store_run(
        root, _run(FakeEngine({REPO: ([_dep("5.2")], "COMPLETE")}), FakeGitHub(), 20)
    )
    [resolved] = later["resolved_since_last_run"]
    assert resolved["fact_id"] == CVE
    [entry] = store.load_index(root)["findings"].values()
    assert entry["state"] == "already_fixed"


def test_partial_coverage_never_concludes_fixed(tmp_path):
    root = store.open_store(tmp_path / "store")
    _store_run(root, _run(FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")}), FakeGitHub(), 19))
    later = _store_run(root, _run(FakeEngine({REPO: ([], "PARTIAL")}), FakeGitHub(), 20))
    assert later["resolved_since_last_run"] == []
    [entry] = store.load_index(root)["findings"].values()
    assert entry["state"] == "detected"


def test_store_holds_no_raw_file_content(tmp_path):
    root = store.open_store(tmp_path / "store")
    dep = {**_dep("5.0"), "raw": "SECRET-FILE-BODY"}
    _store_run(root, _run(FakeEngine({REPO: ([dep], "COMPLETE")}), FakeGitHub(), 19))
    for path in root.rglob("*.json"):
        assert "SECRET-FILE-BODY" not in path.read_text(encoding="utf-8")


def test_stored_run_carries_a_verified_content_hash(tmp_path):
    root = store.open_store(tmp_path / "store")
    run = _store_run(root, _run(FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")}), FakeGitHub(), 19))
    assert run[store.HASH_FIELD] == store.content_hash(run)
    assert store.load_index(root)["runs"] == {run["run_id"]: run[store.HASH_FIELD]}
    loaded = store.load_run(root)
    assert loaded["integrity"] == "verified"
    assert "content hash verified against the run file and the store index" in review.render(
        loaded
    )
    # Key order and whitespace do not change the hash: it is over the JCS form.
    path = root / store.RUNS / f"{run['run_id']}.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    assert store.load_run(root)["integrity"] == "verified"


def _rewrite_run(root: Path, run_id: str, change) -> None:
    path = root / store.RUNS / f"{run_id}.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    change(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_edited_run_is_refused(tmp_path):
    root = store.open_store(tmp_path / "store")
    run = _store_run(root, _run(FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")}), FakeGitHub(), 19))

    def drop_findings(doc):
        doc["repositories"][0]["findings"] = []

    _rewrite_run(root, run["run_id"], drop_findings)
    with pytest.raises(ValueError, match="changed after it was stored"):
        store.load_run(root)


def test_rehashed_edit_is_caught_by_the_index(tmp_path):
    root = store.open_store(tmp_path / "store")
    run = _store_run(root, _run(FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")}), FakeGitHub(), 19))

    def edit_and_rehash(doc):
        doc["repositories"][0]["findings"] = []
        doc[store.HASH_FIELD] = store.content_hash(doc)

    _rewrite_run(root, run["run_id"], edit_and_rehash)
    with pytest.raises(ValueError, match="store index"):
        store.load_run(root)


def test_removed_hash_is_refused(tmp_path):
    root = store.open_store(tmp_path / "store")
    run = _store_run(root, _run(FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")}), FakeGitHub(), 19))
    _rewrite_run(root, run["run_id"], lambda doc: doc.pop(store.HASH_FIELD))
    with pytest.raises(ValueError, match="lost its content hash"):
        store.load_run(root)


def test_run_stored_before_hashes_loads_as_not_recorded(tmp_path):
    root = store.open_store(tmp_path / "store")
    legacy = {"run_id": "20261219T090000Z", "repositories": []}
    (root / store.RUNS / "20261219T090000Z.json").write_text(json.dumps(legacy), "utf-8")
    loaded = store.load_run(root)
    assert loaded["integrity"] == "not_recorded"
    assert "no content hash" in review.render(loaded)


# --- CW5: review report -------------------------------------------------------


def test_review_report_is_private_and_escapes_third_party_text(tmp_path):
    hostile = _hit(21, "[click](javascript:alert(1)) <img src=x onerror=1> |cell|")
    fake = FakeGitHub(search={CVE: [hostile]})
    root = store.open_store(tmp_path / "store")
    run = _store_run(root, _run(FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")}), fake, 19))
    text = review.render(run)
    assert "Private. For reviewers only" in text
    assert "<img" not in text
    assert "](javascript" not in text
    assert f"(<https://github.com/{REPO}/issues/21>)" in text
    assert "Reviewer: worth reporting?" in text


def test_review_orders_lifecycle_before_advisories():
    def finding(kind, fact_id):
        return {
            "repository": REPO, "package": "django", "fact_kind": kind, "fact_id": fact_id,
            "review_label": records.READY, "fingerprint": fact_id, "severity": {},
            "existing": {"result": existing.NEW},
        }

    run = {
        "run_id": "20261219T090000Z",
        "repositories": [
            {"repository": REPO, "status": "assessed",
             "findings": [finding("security", CVE), finding("lifecycle", "EOL:4.2")]}
        ],
    }
    text = review.render(run)
    assert text.index("EOL:4.2") < text.index(CVE)


# --- CLI -----------------------------------------------------------------------


def test_cli_assess_then_review(tmp_path, monkeypatch):
    from cli.main import cli

    candidates = tmp_path / "candidates.yaml"
    candidates.write_text(
        yaml.safe_dump({"version": 1, "candidates": [_entry()]}, default_flow_style=False),
        encoding="utf-8",
    )
    fake = FakeGitHub()
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(cw_cli, "_gh", lambda _token: fake.client())
    monkeypatch.setattr(
        cw_cli, "_engine", lambda: FakeEngine({REPO: ([_dep("5.0")], "COMPLETE")}).engine()
    )
    store_dir = tmp_path / "store"
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["community-watch", "assess", "--candidates", str(candidates), "--store", str(store_dir)],
    )
    assert result.exit_code == 0, result.output
    assert "1 finding(s)" in result.output
    out = tmp_path / "REVIEW.md"
    result = runner.invoke(
        cli, ["community-watch", "review", "--store", str(store_dir), "--out", str(out)]
    )
    assert result.exit_code == 0, result.output
    report = out.read_text(encoding="utf-8")
    assert CVE in report
    assert "of a budget of 1000" in report
    assert "content hash verified against the run file and the store index" in report
    assert {method for method, _, _ in fake.seen} == {"GET"}


def test_cli_max_requests_is_applied(tmp_path, monkeypatch):
    from cli.main import cli

    candidates = tmp_path / "candidates.yaml"
    candidates.write_text(
        yaml.safe_dump(
            {"version": 1, "candidates": [_entry(), _entry(repository="example-org/later")]},
            default_flow_style=False,
        ),
        encoding="utf-8",
    )
    fake = FakeGitHub()
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(cw_cli, "_gh", lambda _token: fake.client())
    monkeypatch.setattr(
        cw_cli,
        "_engine",
        lambda: FakeEngine(
            {REPO: ([_dep("5.0")], "COMPLETE"), "example-org/later": ([_dep("5.0")], "COMPLETE")}
        ).engine(),
    )
    result = CliRunner().invoke(
        cli,
        [
            "community-watch", "assess", "--candidates", str(candidates),
            "--store", str(tmp_path / "store"), "--max-requests", "2",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "request budget (2) was spent" in result.output
    assert len(fake.seen) == 2


def test_cli_rejects_an_invalid_candidate_list(tmp_path):
    from cli.main import cli

    bad = tmp_path / "bad.yaml"
    bad.write_text("version: 1\ncandidates:\n  - repository: https://github.com/a/b\n", "utf-8")
    result = CliRunner().invoke(
        cli,
        ["community-watch", "assess", "--candidates", str(bad), "--store", str(tmp_path / "s")],
    )
    assert result.exit_code != 0
    assert "candidate #1" in result.output


def test_review_without_a_run_fails_cleanly(tmp_path):
    from cli.main import cli

    root = store.open_store(tmp_path / "store")
    result = CliRunner().invoke(
        cli, ["community-watch", "review", "--store", str(root), "--out", str(tmp_path / "r.md")]
    )
    assert result.exit_code != 0
    assert "no assessment run" in result.output
