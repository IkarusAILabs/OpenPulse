"""Every version an OSV entry lists is kept.

The affected set is the union of ranges and listed versions, so a version
dropped from the list could be cleared by the engine.
"""

import pytest

from collectors.osv.collector import parse_vulns
from core.versions import osv_applicable

LISTED = [f"1.{n}" for n in range(120)]


def _affected(**entry):
    payload = {
        "vulns": [
            {
                "id": "GHSA-x",
                "affected": [{"package": {"name": "pkg", "ecosystem": "PyPI"}, **entry}],
            }
        ]
    }
    return parse_vulns("pkg", "PyPI", payload)[0]["affected"][0]


@pytest.mark.parametrize("version", ["1.0", "1.49", "1.50", "1.119"])
def test_a_listed_version_is_affected_without_a_range(version):
    assert osv_applicable(version, _affected(versions=LISTED), ecosystem="PyPI") is True


def test_a_listed_version_outside_the_range_is_affected():
    ranges = [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "1.10"}]}]
    assert (
        osv_applicable("1.119", _affected(versions=LISTED, ranges=ranges), ecosystem="PyPI") is True
    )


def test_an_unlisted_version_is_still_cleared():
    assert osv_applicable("2.0", _affected(versions=LISTED), ecosystem="PyPI") is False
