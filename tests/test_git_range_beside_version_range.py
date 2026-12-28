"""PYSEC records list a GIT range beside the ECOSYSTEM range for the same fix."""

from __future__ import annotations

from core.versions import osv_applicable

GIT = {"type": "GIT", "events": [{"introduced": "0"}, {"fixed": "547a26b685d0"}]}
ECOSYSTEM = {"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "9.1"}]}


def _applies(version: str, *ranges: dict) -> bool | None:
    # The shape of PYSEC-2021-95 (websockets, CVE-2021-33880).
    return osv_applicable(version, {"ranges": list(ranges), "versions": []}, ecosystem="PyPI")


def test_version_past_the_fix_is_cleared_despite_the_git_range() -> None:
    assert _applies("15.0.1", GIT, ECOSYSTEM) is False


def test_vulnerable_version_still_applies() -> None:
    assert _applies("9.0", GIT, ECOSYSTEM) is True


def test_git_range_alone_stays_undetermined() -> None:
    assert _applies("15.0.1", GIT) is None


def test_undecidable_version_range_still_withholds_the_negative() -> None:
    odd = {"type": "ECOSYSTEM", "events": [{"introduced": "not a version"}]}
    assert _applies("15.0.1", GIT, ECOSYSTEM, odd) is None


def test_unknown_range_type_still_withholds_the_negative() -> None:
    unknown = {"type": "SOMETHING-NEW", "events": [{"introduced": "0"}]}
    assert _applies("15.0.1", GIT, ECOSYSTEM, unknown) is None
