"""`check` output: an advisory that names only the package is not shown as confirmed.

Presentation only: such a dependency still counts as affected everywhere.
"""

import json

import pytest
from click.testing import CliRunner

from cli.main import cli

UNCONFIRMED = "PACKAGE MATCH, version not confirmed (AFFECTS_PACKAGE)"


def _advisory(package, cve, ranges):
    return {
        "collector": "osv",
        "package": package,
        "ecosystem": "PyPI",
        "id": cve,
        "affected": [{"package": package, "ecosystem": "PyPI", "ranges": ranges, "versions": []}],
    }


def _in_range(package, cve):
    events = [{"introduced": "0"}, {"fixed": "99"}]
    return _advisory(package, cve, [{"type": "ECOSYSTEM", "events": events}])


def _commits_only(package, cve):
    return _advisory(package, cve, [{"type": "GIT", "events": [{"introduced": "0"}]}])


@pytest.fixture
def check(tmp_path):
    def run(bundles, *flags, charset="utf-8", event=None):
        directory = tmp_path / "bundles"
        directory.mkdir(exist_ok=True)
        for package, advisories in bundles.items():
            (directory / f"{package}.json").write_text(json.dumps({"osv": advisories}), "utf-8")
        watchlist = tmp_path / "watch.yaml"
        watchlist.write_text(
            "dependencies:\n"
            + "".join(f"  - {{package: {p}, ecosystem: PyPI, version: '1.0'}}\n" for p in bundles),
            "utf-8",
        )
        args = ["check", "--watchlist", str(watchlist), "--raw-bundle-dir", str(directory)]
        args += ["--ledger", "", "--webhook", ""]
        if event:
            path = tmp_path / "event.json"
            path.write_text(json.dumps(event), "utf-8")
            args += ["--event", str(path), "--replay"]
        return CliRunner(charset=charset).invoke(cli, [*args, *flags])

    return run


BOTH = {
    "confirmedpkg": [_in_range("confirmedpkg", "CVE-2026-0001")],
    "unconfirmedpkg": [_commits_only("unconfirmedpkg", "CVE-2026-0002")],
}


def test_only_the_confirmed_match_gets_the_alarm(check):
    out = check(BOTH)
    assert out.exit_code == 0, out.output
    assert "🚨 confirmedpkg==1.0: AFFECTED (AFFECTS_VERSION)" in out.output
    assert f"⚠️ unconfirmedpkg==1.0: {UNCONFIRMED}" in out.output
    assert "CVE-2026-0002 [AFFECTS_PACKAGE] via osv_package" in out.output
    assert (
        "2/2 dependencies affected (1 by package match only, version not confirmed)" in out.output
    )


def test_one_confirmed_advisory_is_enough_for_the_alarm(check):
    name = "confirmedpkg"
    out = check({name: [*BOTH[name], _commits_only(name, "CVE-2026-0003")]})
    assert "🚨 confirmedpkg==1.0: AFFECTED (AFFECTS_VERSION)" in out.output
    assert "not confirmed" not in out.output


def test_an_event_that_names_the_package_keeps_the_alarm(check):
    """A package scope covers every version, so nothing is unconfirmed."""
    event = {
        "id": "evt-pkg",
        "project_slug": "unconfirmedpkg",
        "event_type": "LICENSE_CHANGE",
        "title": "t",
        "summary": "s",
        "confidence": "CONFIRMED",
        "impact": "ACTION",
        "scope": {"kind": "package", "packages": ["pkg:pypi/unconfirmedpkg"]},
        "evidences": [
            {
                "source": {
                    "name": "s",
                    "url": "https://example.org/",
                    "authority": "official",
                    "fetched_at": "2026-12-01T00:00:00Z",
                },
                "excerpt": "x",
                "effective_date": "2026-01-01",
            }
        ],
    }
    out = check({"unconfirmedpkg": BOTH["unconfirmedpkg"]}, event=event)
    assert "🚨 unconfirmedpkg==1.0: AFFECTED (AFFECTS_PACKAGE)" in out.output
    assert "not confirmed" not in out.output


def test_the_gate_still_fails_on_an_unconfirmed_match(check):
    only = {"unconfirmedpkg": BOTH["unconfirmedpkg"]}
    assert check(only).exit_code == 0
    assert check(only, "--fail-on", "affected").exit_code == 1


def test_ascii_marker_on_a_console_without_the_symbol(check):
    out = check(BOTH, charset="cp1252")
    assert out.exit_code == 0, out.output
    assert f"[warning] unconfirmedpkg==1.0: {UNCONFIRMED}" in out.output
