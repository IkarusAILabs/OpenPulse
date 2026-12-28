"""A package discover did not ask OSV about never reads as evaluated.

Reproduced on 0.26.0: with ``--max-packages 1`` a lockfile's second package
was "UNKNOWN, evaluated, no applicable evidence", and ``--strict`` passed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli.main import cli
from core.advisory_queries import (
    RECORD_NAME,
    bundle_name,
    load_record,
    osv_key,
    query_coverage,
    write_record,
)

EVENT = "data/fixtures/bitnami/event.json"


def _advisory(name, ecosystem="npm", advisory="GHSA-aaaa-bbbb-cccc", versions=("1.0.0",)):
    return {
        "collector": "osv",
        "package": name,
        "ecosystem": ecosystem,
        "id": advisory,
        "affected": [
            {
                "package": name,
                "ecosystem": ecosystem,
                "ranges": [],
                "fixed": [],
                "versions": list(versions),
            }
        ],
    }


class FakeOSV:
    """`bad` and `mongodb` have an advisory, `down` cannot be reached."""

    asked: list[tuple[str, str]] = []

    def __init__(self, ecosystem_map, timeout=15.0):
        self.ecosystem_map = ecosystem_map

    def collect(self, slug):
        name, ecosystem = self.ecosystem_map[slug]
        FakeOSV.asked.append((ecosystem, name))
        if name == "down":
            return [{"collector": "osv", "error": "x", "safe_message": "HTTP 503"}]
        if name in ("zbad", "mongodb", "redis"):
            return [_advisory(name, ecosystem)]
        return [{"collector": "osv", "package": name, "ecosystem": ecosystem, "vulns": 0}]


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    import collectors.osv.collector as osv

    monkeypatch.setattr(osv, "OSVCollector", FakeOSV)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    FakeOSV.asked = []


def _lock(tmp_path, *names, file="package-lock.json"):
    path = tmp_path / file
    packages = {"": {"name": "demo"}}
    packages.update({f"node_modules/{n}": {"version": "1.0.0"} for n in names})
    path.write_text(
        json.dumps({"name": "demo", "lockfileVersion": 3, "packages": packages}), encoding="utf-8"
    )
    return str(path)


def _run(*args):
    return CliRunner().invoke(cli, [str(a) for a in args])


def _discover(tmp_path, lock, *extra):
    out = tmp_path / "out"
    res = _run("discover", "--lockfile", lock, "--out", out, *extra)
    assert res.exit_code == 0, res.output
    return res, out / "bundles"


def _check(lock, bundles, *extra):
    return _run("check", "--lockfile", lock, "--raw-bundle-dir", bundles, "--ledger", "", *extra)


# --- O1: over the limit ---------------------------------------------------


def test_a_package_over_the_limit_is_not_reported_as_evaluated(tmp_path):
    lock = _lock(tmp_path, "accepts", "zbad")
    res, bundles = _discover(tmp_path, lock, "--max-packages", "1")
    # O2: the message names the option that helps, and the number to give it.
    assert "over --max-packages 1" in res.output and "--max-packages 2" in res.output
    assert "--max-targets" not in res.output

    plain = _check(lock, bundles)
    assert plain.exit_code == 0
    assert "accepts==1.0.0: UNKNOWN — evaluated, no applicable evidence" in plain.output
    assert "zbad==1.0.0: UNKNOWN — not queried: over --max-packages 1" in plain.output
    assert "advisory query coverage: PARTIAL - 1/2 package(s)" in plain.output
    assert "over PARTIAL advisory coverage" in plain.output


@pytest.mark.parametrize("gate", [["--strict"], ["--fail-on", "critical"], ["--fail-on-partial"]])
@pytest.mark.parametrize("shape", [[], ["--digest"]])
def test_no_gate_passes_on_an_unqueried_package(tmp_path, gate, shape):
    lock = _lock(tmp_path, "accepts", "zbad")
    _, bundles = _discover(tmp_path, lock, "--max-packages", "1")
    res = _check(lock, bundles, *gate, *shape)
    assert res.exit_code == 1, res.output
    assert "gate failed" in res.output


def test_a_failed_query_is_not_an_answer(tmp_path):
    lock = _lock(tmp_path, "accepts", "down")
    _, bundles = _discover(tmp_path, lock)
    res = _check(lock, bundles, "--strict")
    assert res.exit_code == 1
    assert "down==1.0.0: UNKNOWN — not evaluated: the OSV query failed (HTTP 503)" in res.output


def test_a_package_added_after_discover_is_not_evaluated(tmp_path):
    _, bundles = _discover(tmp_path, _lock(tmp_path, "accepts"))
    res = _check(_lock(tmp_path, "accepts", "zbad"), bundles, "--strict")
    assert res.exit_code == 1
    assert "zbad==1.0.0: UNKNOWN — not queried: not in the inventory discover ran on" in res.output


def test_a_deleted_bundle_is_noticed(tmp_path):
    lock = _lock(tmp_path, "zbad")
    _, bundles = _discover(tmp_path, lock)
    (bundles / "zbad.json").unlink()
    res = _check(lock, bundles, "--strict")
    assert res.exit_code == 1 and "advisories is missing" in res.output


def test_everything_queried_reads_as_before(tmp_path):
    lock = _lock(tmp_path, "accepts", "left-pad")
    _, bundles = _discover(tmp_path, lock)
    res = _check(lock, bundles, "--strict", "--fail-on-partial")
    assert res.exit_code == 0, res.output
    assert res.output.count("UNKNOWN — evaluated, no applicable evidence") == 2
    assert "coverage" not in res.output
    # A folder with no advisories is still written, so check can read it.
    assert [p.name for p in bundles.iterdir()] == [RECORD_NAME]


def test_the_digest_body_names_the_gap(tmp_path):
    lock = _lock(tmp_path, "accepts", "zbad")
    _, bundles = _discover(tmp_path, lock, "--max-packages", "1")
    res = _check(lock, bundles, "--digest")
    assert "> ⚠️ Advisory query coverage: PARTIAL - 1 of 2 package(s)" in res.output
    assert "zbad==1.0.0 [UNKNOWN] — not queried" in res.output
    for command in ("digest", "warnings"):
        res = _run(command, "--lockfile", lock, "--raw-bundle-dir", bundles, "--ledger", "",
                   "--event", EVENT, "--output", "json")  # fmt: skip
        assert "Advisory query coverage: PARTIAL" in res.output, res.output


# --- folders without a record ---------------------------------------------


def test_a_folder_without_a_record_says_so_and_strict_still_passes(tmp_path):
    lock = _lock(tmp_path, "accepts", "zother")
    bundles = tmp_path / "hand"
    bundles.mkdir()
    (bundles / "zother.json").write_text(
        json.dumps({"osv": [_advisory("zother", versions=["9.9.9"])]}), encoding="utf-8"
    )
    res = _check(lock, bundles, "--strict")
    assert res.exit_code == 0, res.output
    assert "accepts==1.0.0: UNKNOWN — with no advisory bundle, in a folder" in res.output
    assert "evaluated, no applicable evidence" not in res.output
    assert "zother==1.0.0: NOT_AFFECTED" in res.output
    assert "1/2 package(s) not evaluated" in res.output
    assert _check(lock, bundles, "--fail-on-partial").exit_code == 1


def test_another_packages_bundle_is_no_answer():
    # npm and PyPI `colors` share the slug and so the file.
    deps = [
        {"kind": "package", "package": "colors", "ecosystem": eco, "version": "1.0.0"}
        for eco in ("npm", "PyPI")
    ]
    found = query_coverage(deps, {"colors": {"osv": [_advisory("colors")]}}, None)
    assert [gap and gap.kind for gap in found.gaps] == [None, "no_record"]


def test_an_unreadable_record_stops_check_and_discover(tmp_path):
    lock = _lock(tmp_path, "accepts")
    _, bundles = _discover(tmp_path, lock)
    for text in ("{", "[]", '{"kind": "openpulse-advisory-queries", "version": 2}'):
        (bundles / RECORD_NAME).write_text(text, encoding="utf-8")
        assert _check(lock, bundles).exit_code == 1
        FakeOSV.asked = []
        res = _run("discover", "--lockfile", lock, "--out", tmp_path / "out")
        assert res.exit_code == 1 and FakeOSV.asked == []


def test_an_ecosystem_osv_lacks_is_reported_but_fails_only_the_partial_gate(tmp_path):
    watch = tmp_path / "w.yaml"
    watch.write_text(
        "dependencies:\n  - {package: rails, ecosystem: Conda, version: 1.0.0}\n", encoding="utf-8"
    )
    _, bundles = _discover(tmp_path, _lock(tmp_path, "accepts"))
    args = ("check", "--watchlist", watch, "--raw-bundle-dir", bundles, "--ledger", "")
    res = _run(*args, "--strict")
    assert res.exit_code == 0, res.output
    assert "not queried: OSV is not queried for ecosystem Conda" in res.output
    assert _run(*args, "--fail-on-partial").exit_code == 1


# --- O3: a package that shares a project's name ---------------------------


def test_npm_mongodb_is_queried_as_itself_and_never_as_the_project(tmp_path):
    lock = _lock(tmp_path, "mongodb")
    res, bundles = _discover(tmp_path, lock)
    assert "unmapped: mongodb" not in res.output
    assert FakeOSV.asked == [("npm", "mongodb")]
    assert (bundles / "npm%3Amongodb.json").exists()
    assert not (bundles / "mongodb.json").exists()  # the server project's file
    res = _check(lock, bundles)
    assert "mongodb==1.0.0: AFFECTED (AFFECTS_VERSION)" in res.output


@pytest.mark.parametrize(
    "slug,name",
    [
        ("left-pad", "left-pad.json"),
        ("@types/node", "@types/node.json"),
        ("npm:mongodb", "npm%3Amongodb.json"),
        ("npm%3Amongodb", "npm%253Amongodb.json"),
        ("../x", "%2E%2E/x.json"),
        ("_queries", "%5Fqueries.json"),
        ("", None),
        ("/abs", None),
        ("a//b", None),
    ],
)
def test_bundle_names_are_portable_and_distinct(slug, name):
    assert bundle_name(slug) == name


def test_npm_names_compare_exactly_and_pypi_names_fold():
    npm = [osv_key({"package": n, "ecosystem": "npm"}) for n in ("JSONStream", "jsonstream")]
    assert npm[0] != npm[1]
    pypi = [osv_key({"package": n, "ecosystem": "PyPI"}) for n in ("Foo_Bar", "foo-bar")]
    assert pypi[0] == pypi[1]


# --- attest, SARIF, two runs into one folder ------------------------------


def _attest(tmp_path, lock, bundles, *extra):
    return _run("attest", "--lockfile", lock, "--event", EVENT, "--raw-bundle-dir", bundles,
                "--output", tmp_path / "c.jsonl", "--sarif", tmp_path / "o.sarif",
                "--summary", tmp_path / "s.md", *extra)  # fmt: skip


def test_attest_fails_its_gate_and_sarif_warns(tmp_path):
    lock = _lock(tmp_path, "accepts", "zbad")
    _, bundles = _discover(tmp_path, lock, "--max-packages", "1")
    assert _attest(tmp_path, lock, bundles).exit_code == 0
    assert _attest(tmp_path, lock, bundles, "--fail-on", "critical").exit_code == 1
    run = json.loads((tmp_path / "o.sarif").read_text("utf-8"))["runs"][0]
    (note,) = run["invocations"][0]["toolExecutionNotifications"]
    assert "Advisory query coverage: PARTIAL" in note["message"]["text"]
    assert run["properties"]["advisory_query_coverage"] == "PARTIAL"
    assert run["properties"]["advisory_not_evaluated"] == 1
    assert "Advisory query coverage" in (tmp_path / "s.md").read_text("utf-8")


def test_attest_sarif_is_unchanged_when_everything_was_queried(tmp_path):
    lock = _lock(tmp_path, "accepts")
    _, bundles = _discover(tmp_path, lock)
    assert _attest(tmp_path, lock, bundles, "--fail-on", "affected").exit_code == 0
    run = json.loads((tmp_path / "o.sarif").read_text("utf-8"))["runs"][0]
    assert "toolExecutionNotifications" not in run["invocations"][0]
    assert not [k for k in run["properties"] if k.startswith("advisory")]


def test_attest_reads_the_bundle_of_a_curated_package(tmp_path):
    # PyPI `redis` is the project redis-py. attest looked for `redis.json`,
    # so the advisory `check` reported never reached its gate.
    req = tmp_path / "requirements.txt"
    req.write_text("redis==1.0.0\n", encoding="utf-8")
    out = tmp_path / "out"
    assert _run("discover", "--manifest", req, "--out", out).exit_code == 0
    assert (out / "bundles" / "redis-py.json").exists()
    res = _run("attest", "--manifest", req, "--event", EVENT, "--raw-bundle-dir", out / "bundles",
               "--output", tmp_path / "c.jsonl", "--fail-on", "affected")  # fmt: skip
    assert res.exit_code == 1, res.output


def test_two_lockfiles_can_share_a_folder(tmp_path):
    first, second = _lock(tmp_path, "accepts"), _lock(tmp_path, "left-pad", file="other.json")
    for lock in (first, second):
        _, bundles = _discover(tmp_path, lock)
    for lock in (first, second):
        assert _check(lock, bundles, "--strict").exit_code == 0


def test_the_latest_run_decides_for_a_package_both_name(tmp_path):
    query = {"ecosystem": "npm", "package": "a", "advisories": 0, "detail": ""}
    write_record(tmp_path, [{**query, "status": "queried"}], "2026-01-01T00:00:00Z")
    write_record(
        tmp_path, [{**query, "status": "failed"}], "2026-01-02T00:00:00Z", load_record(tmp_path)
    )
    record = load_record(Path(tmp_path))
    assert record is not None
    assert record[("npm", "a")]["status"] == "failed"
