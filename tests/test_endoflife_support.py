"""endoflife.date v0 ``support``: ``true`` means active support is ongoing.

Regression for the misreading that reported React 19, Vue 3.5 and other
current release lines (published as ``support: true, eol: false``) as
"support ended" in the lifecycle report and as EOS findings.
"""

from datetime import date

from analyzers.change_analyst import analyze_endoflife
from core.endoflife_support import ACTIVE, ENDED, UNKNOWN, support_state
from reports.lifecycle import STATUS_OK, STATUS_SUPPORT_ENDED, collect_lifecycle_status

TODAY = date(2026, 12, 18)


def _entry(cycle, eol=None, support=None, product="react"):
    return {
        "collector": "endoflife",
        "product": product,
        "cycle": cycle,
        "eol": eol,
        "support": support,
        "link": f"https://endoflife.date/{product}",
    }


def test_support_state_reads_v0_booleans_as_not_eoas():
    assert support_state(True, TODAY) == (ACTIVE, None)
    assert support_state(False, TODAY) == (ENDED, None)
    assert support_state("2024-12-05", TODAY) == (ENDED, date(2024, 12, 5))
    assert support_state("2027-10-27", TODAY) == (ACTIVE, date(2027, 10, 27))
    assert support_state(None, TODAY) == (UNKNOWN, None)
    assert support_state("not a date", TODAY) == (UNKNOWN, None)


def test_ongoing_support_is_not_reported_as_ended():
    status = collect_lifecycle_status(
        "react", {"endoflife": [_entry("19", eol=False, support=True)]}, today=TODAY
    )
    assert status["support_ended"] == []
    assert status["status"] == STATUS_OK


def test_dateless_and_past_support_end_are_reported():
    status = collect_lifecycle_status(
        "react",
        {
            "endoflife": [
                _entry("19", eol=False, support=True),
                _entry("18", eol=False, support="2024-12-05"),
                _entry("17", eol=False, support=False),
            ]
        },
        today=TODAY,
    )
    assert status["status"] == STATUS_SUPPORT_ENDED
    assert status["support_ended"] == [
        {"version": "18", "date": "2024-12-05"},
        {"version": "17", "date": None},
    ]


def test_change_analyst_emits_no_eos_for_ongoing_support():
    findings = analyze_endoflife([_entry("19", eol=False, support=True)], today=TODAY)
    assert [f for f in findings if f["event_type"] == "EOS"] == []


def test_change_analyst_eos_for_ended_support():
    findings = analyze_endoflife(
        [
            _entry("18", eol=False, support="2024-12-05"),
            _entry("17", eol=False, support=False),
        ],
        today=TODAY,
    )
    eos = {f["affected_versions"][0]: f for f in findings if f["event_type"] == "EOS"}
    assert set(eos) == {"18", "17"}
    assert eos["18"]["effective_at"] == "2024-12-05"
    assert eos["17"]["effective_at"] is None
    assert "(date not published)" in eos["17"]["summary"]
