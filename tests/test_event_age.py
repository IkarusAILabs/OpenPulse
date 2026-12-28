"""The bundled-event age reminder: warns ahead, never fails by date.

Every date here is fixed, so these tests give the same result on any day.
"""

import importlib.util
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from core.risk.check import inadmissible_reason
from core.schema.models import OSSEvent

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_event_age.py"
_SPEC = importlib.util.spec_from_file_location("check_event_age", _SCRIPT)
age = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(age)


def _event(*fetched: str) -> OSSEvent:
    source = {"name": "s", "url": "https://example.org/", "authority": "official"}
    return OSSEvent(
        id="evt-age",
        project_slug="p",
        event_type="EOL",
        title="t",
        summary="s",
        confidence="CONFIRMED",
        impact="ACTION",
        evidences=[
            {
                "source": {**source, "fetched_at": f"{day}T00:00:00Z"},
                "excerpt": "x",
                "effective_date": "2026-01-01",
            }
            for day in fetched
        ],
    )


def test_reports_ok_then_warns_then_says_it_is_past():
    events = {"e": _event("2026-10-07")}
    assert age.report(events, date(2026, 12, 14))[0].startswith("ok e:")
    assert age.report(events, date(2026, 12, 15)) == [
        "WARNING e: fetched 2026-10-07, clears until 2027-01-05 (21 days)"
    ]
    assert age.report(events, date(2027, 1, 6)) == [
        "WARNING e: fetched 2026-10-07, last cleared on 2027-01-05"
    ]


def test_the_last_day_is_the_engines_own_bound():
    event = _event("2026-09-01", "2026-10-07")  # the newest evidence decides
    _, last = age.last_clearing_day(event)
    bound = timedelta(days=age.DEFAULT_MAX_EVIDENCE_AGE_DAYS)
    midnight = datetime(last.year, last.month, last.day, tzinfo=timezone.utc)
    assert inadmissible_reason(event, midnight, bound) is None
    assert "stale" in inadmissible_reason(event, midnight + timedelta(days=1), bound)


def test_age_never_fails_the_run(capsys, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert age.main(["--as-of", "2099-01-01"]) == 0
    out = capsys.readouterr().out
    assert out.count("::warning::") == len(age.CURATED_EVENTS)
