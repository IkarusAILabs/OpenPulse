"""Warn before a bundled event becomes too old to clear a dependency.

    python scripts/check_event_age.py
    python scripts/check_event_age.py --as-of 2027-03-10 --warn-days 30

Maintainer tool; offline. For each curated event OpenPulse ships it prints
the newest ``fetched_at`` and the last day the event can still give a
NOT_AFFECTED under the default freshness bound (``docs/METHODOLOGY.md``).

It always exits 0 on readable events: age is a reminder, never a failure,
so no check starts failing because of the date. In GitHub Actions a
warning is also written as an annotation, and the weekly ``event-age``
workflow turns it into a failed run, which GitHub notifies about.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.agent_tools import CURATED_EVENTS, DEFAULT_MAX_EVIDENCE_AGE_DAYS  # noqa: E402
from core.schema.models import OSSEvent  # noqa: E402

FIXTURES = ROOT / "data" / "fixtures"
WARN_DAYS = 21


def last_clearing_day(event: OSSEvent) -> tuple[date, date]:
    """(newest fetch, last day a check run that day can clear)."""
    newest = max(e.source.fetched_at for e in event.evidences)
    if newest.tzinfo is None:
        newest = newest.replace(tzinfo=timezone.utc)
    # Checks run as of 00:00 UTC, so .date() is the last day inside the bound.
    return newest.date(), (newest + timedelta(days=DEFAULT_MAX_EVIDENCE_AGE_DAYS)).date()


def report(events: dict[str, OSSEvent], as_of: date, warn_days: int = WARN_DAYS) -> list[str]:
    """One line per event; lines that need attention start with ``WARNING``."""
    lines = []
    for name, event in events.items():
        fetched, last = last_clearing_day(event)
        left = (last - as_of).days
        if left < 0:
            lines.append(f"WARNING {name}: fetched {fetched}, last cleared on {last}")
        elif left <= warn_days:
            lines.append(f"WARNING {name}: fetched {fetched}, clears until {last} ({left} days)")
        else:
            lines.append(f"ok {name}: fetched {fetched}, clears until {last} ({left} days)")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Age of the bundled events (never fails on age)")
    parser.add_argument("--as-of", type=date.fromisoformat, help="ISO date (default: today, UTC)")
    parser.add_argument("--warn-days", type=int, default=WARN_DAYS)
    args = parser.parse_args(argv)
    events = {
        name: OSSEvent(**json.loads((FIXTURES / name / "event.json").read_text("utf-8")))
        for name in CURATED_EVENTS
    }
    for line in report(events, args.as_of or datetime.now(timezone.utc).date(), args.warn_days):
        print(line)
        if line.startswith("WARNING ") and os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::warning::bundled event {line.removeprefix('WARNING ')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
