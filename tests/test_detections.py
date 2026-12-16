"""Detection ledger tests: durability, concurrency, degradation (#41)."""

import json
import threading
from datetime import date

import pytest

from core.detections import ledger
from core.risk.check import (
    check_dependency,
    check_watchlist,
    detections_from_verdicts,
)
from core.schema.models import OSSEvent
from tests.history_keys import TEST_KEYS

# Seeds ledger history at past dates (see tests/conftest.py).
pytestmark = pytest.mark.usefixtures("ledger_clock_at_stamp")

LEDGER_ROOT = ".openpulse-test/detections"


@pytest.fixture
def root(tmp_path):
    return tmp_path / "ledger"


@pytest.fixture
def django_eol():
    return OSSEvent(**json.load(open("data/fixtures/django-eol/event.json")))


@pytest.fixture
def bitnami_event():
    return OSSEvent(**json.load(open("data/fixtures/bitnami/event.json")))


def _osv_bundle(version):
    return {
        "osv": [
            {
                "collector": "osv",
                "package": "django",
                "ecosystem": "PyPI",
                "id": "CVE-2026-0100",
                "severity": [{"score": 8.0}],
                "affected": [
                    {
                        "package": "django",
                        "ecosystem": "PyPI",
                        "ranges": [
                            {
                                "type": "ECOSYSTEM",
                                "events": [{"introduced": "0"}, {"fixed": "5.1.1"}],
                            }
                        ],
                        "fixed": ["5.1.1"],
                        "versions": [],
                    }
                ],
                "references": [],
            }
        ]
    }


# ---------------------------------------------------------------------------
# Ledger mechanics: stability, earliest-wins, degradation
# ---------------------------------------------------------------------------


def test_two_consecutive_runs_prove_stability(root):
    """First run records; second run reports the original date."""
    first = ledger.record_detection(
        "django", "lifecycle", "EOL", ["4.2"], detected_at="2026-07-01T00:00:00+00:00", root=root
    )
    assert first["recorded_now"] is True
    second = ledger.record_detection(
        "django", "lifecycle", "EOL", ["4.2"], detected_at="2026-10-01T00:00:00+00:00", root=root
    )
    assert second["recorded_now"] is False
    assert second["first_seen"] == "2026-07-01T00:00:00+00:00"
    assert ledger.first_seen("django", "lifecycle", "EOL", ["4.2"], root=root) == (
        "2026-07-01T00:00:00+00:00"
    )


def test_first_seen_is_fixed_at_creation(root):
    """Clock trust (L7): neither a later nor an earlier stamp moves first_seen.

    An earlier stamp predates the entry, so the ledger never witnessed it.
    """
    ledger.record_detection(
        "redis", "security", "CVE-1", [], detected_at="2026-09-15T00:00:00+00:00", root=root
    )
    entry = ledger.record_detection(
        "redis", "security", "CVE-1", [], detected_at="2026-08-01T00:00:00+00:00", root=root
    )
    assert entry["first_seen"] == "2026-09-15T00:00:00+00:00"
    entry = ledger.record_detection(
        "redis", "security", "CVE-1", [], detected_at="2026-10-01T00:00:00+00:00", root=root
    )
    assert entry["first_seen"] == "2026-09-15T00:00:00+00:00"
    # last_seen tracks the LATEST sighting (max), independent of first_seen.
    assert entry["last_seen"] == "2026-10-01T00:00:00+00:00"


def test_scope_order_and_case_do_not_split_history(root):
    """Same fact, different scope shapes -> one ledger entry."""
    ledger.record_detection(
        "django",
        "lifecycle",
        "EOL",
        ["4.2", "5.0"],
        detected_at="2026-07-01T00:00:00+00:00",
        root=root,
    )
    entry = ledger.record_detection(
        "django",
        "lifecycle",
        "EOL",
        ["5.0", "4.2"],
        detected_at="2026-09-01T00:00:00+00:00",
        root=root,
    )
    assert entry["recorded_now"] is False
    assert entry["first_seen"] == "2026-07-01T00:00:00+00:00"


def test_concurrent_runs_cannot_corrupt_the_ledger(root):
    """Lock/atomicity: same bar as observation history.

    The threads use the real clock: the seeding fixture patches the
    module clock per call, which is not thread-safe.
    """

    def write():
        ledger.record_detection("django", "lifecycle", "EOL", ["4.2"], root=root)

    threads = [threading.Thread(target=write) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    files = list((root / "django").glob("*.json"))
    assert len(files) == 1
    stored = json.loads(files[0].read_text(encoding="utf-8"))
    assert ledger.verify_entry(stored)
    # Every later write keeps the first sighting.
    again = ledger.record_detection("django", "lifecycle", "EOL", ["4.2"], root=root)
    assert again["recorded_now"] is False
    assert again["first_seen"] == stored["first_seen"]


def test_lock_contention_is_an_error_not_corruption(root):
    """Busy ledger -> TimeoutError; never a silent unlocked write."""
    acquired = threading.Event()

    def holder():
        with ledger.ledger_lock(root, "django", wait_seconds=30):
            acquired.set()
            import time

            time.sleep(0.5)

    thread = threading.Thread(target=holder)
    thread.start()
    assert acquired.wait(timeout=5)
    try:
        with pytest.raises(TimeoutError):
            with ledger.ledger_lock(root, "django", wait_seconds=0.1):
                pass
    finally:
        thread.join()
    # The lock is always released: it is immediately re-acquirable.
    with ledger.ledger_lock(root, "django", wait_seconds=0.1):
        pass


def test_corrupt_entry_degrades_to_unknown(root):
    """Unreadable ledger -> None (no claim), never an exception."""
    ledger.record_detection(
        "django", "lifecycle", "EOL", ["4.2"], detected_at="2026-07-01T00:00:00+00:00", root=root
    )
    path = root / "django" / (ledger.fact_key("django", "lifecycle", "EOL", ["4.2"]) + ".json")
    path.write_text("{corrupt", encoding="utf-8")
    assert ledger.first_seen("django", "lifecycle", "EOL", ["4.2"], root=root) is None
    # Re-detection over a corrupt entry recovers (writes fresh).
    entry = ledger.record_detection(
        "django", "lifecycle", "EOL", ["4.2"], detected_at="2026-09-01T00:00:00+00:00", root=root
    )
    assert entry["recorded_now"] is True


def test_deleting_the_ledger_degrades_to_no_claims(root):
    """Wiped ledger -> first_seen is None; re-detection starts fresh."""
    ledger.record_detection(
        "django", "lifecycle", "EOL", ["4.2"], detected_at="2026-07-01T00:00:00+00:00", root=root
    )
    for path in (root / "django").glob("*.json"):
        path.unlink()
    assert ledger.first_seen("django", "lifecycle", "EOL", ["4.2"], root=root) is None


def test_hostile_project_name_stays_inside_root(root):
    """Path traversal in project names cannot escape the ledger root."""
    ledger.record_detection("..", "lifecycle", "EOL", ["4.2"], root=root)
    ledger.record_detection("a/b", "lifecycle", "EOL", ["4.2"], root=root)
    inside = [p for p in root.rglob("*.json")]
    assert all(root in p.parents for p in inside)
    assert ledger.first_seen("..", "lifecycle", "EOL", ["4.2"], root=root)


# ---------------------------------------------------------------------------
# Extraction: verdicts -> durable facts (pure)
# ---------------------------------------------------------------------------


def test_lifecycle_fact_extraction_from_verdicts(django_eol):
    dep = {"kind": "package", "package": "django", "ecosystem": "PyPI", "version": "4.2"}
    result = check_dependency(dep, [django_eol])
    facts = detections_from_verdicts([result], [django_eol])
    assert len(facts) == 1
    assert facts[0]["project"] == "django"
    assert facts[0]["finding_class"] == ledger.LIFECYCLE
    assert facts[0]["subject"] == "EOL"
    assert facts[0]["scope"] == ["4.2"]


def test_security_fact_extraction_from_verdicts(django_eol):
    dep = {"kind": "package", "package": "django", "ecosystem": "PyPI", "version": "4.2"}
    bundle = {
        "django": {
            "osv": [
                {
                    "collector": "osv",
                    "package": "django",
                    "ecosystem": "PyPI",
                    "id": "CVE-2026-0100",
                    "severity": [{"score": 8.0}],
                    "affected": [
                        {
                            "package": "django",
                            "ecosystem": "PyPI",
                            "ranges": [
                                {
                                    "type": "ECOSYSTEM",
                                    "events": [
                                        {"introduced": "0"},
                                        {"fixed": "5.1.1"},
                                    ],
                                }
                            ],
                            "fixed": ["5.1.1"],
                            "versions": [],
                        }
                    ],
                    "references": [],
                }
            ]
        }
    }
    result = check_dependency(dep, [django_eol], bundle)
    facts = detections_from_verdicts([result], [django_eol])
    security = [f for f in facts if f["finding_class"] == ledger.SECURITY]
    assert len(security) == 1
    assert security[0]["subject"] == "CVE-2026-0100"
    assert security[0]["project"] == "django"


def test_not_affected_and_related_never_record(bitnami_event):
    """Context ties and exclusions start no detection clock."""
    deps = [
        {"kind": "image", "ref": "docker.io/redis:7.2"},  # NOT_AFFECTED
        {"kind": "package", "package": "django", "version": "5.2"},
    ]
    results = check_watchlist(deps, [bitnami_event])
    assert detections_from_verdicts(results, [bitnami_event]) == []


def test_distribution_change_is_not_a_ledger_fact(bitnami_event):
    """Distribution/registry changes keep observation-history detection."""
    dep = {"kind": "image", "ref": "docker.io/bitnami/redis:7.2"}
    result = check_dependency(dep, [bitnami_event])
    assert result.affected is True
    assert detections_from_verdicts([result], [bitnami_event]) == []


# ---------------------------------------------------------------------------
# CLI: two consecutive runs prove stability end-to-end (acceptance)
# ---------------------------------------------------------------------------

_WL_LINES = [
    "version: 1",
    "dependencies:",
    "  - package: django",
    "    ecosystem: PyPI",
    '    version: "4.2"',
]


def _write_watchlist(tmp_path):
    watchlist = tmp_path / "wl.yaml"
    watchlist.write_text("\n".join(_WL_LINES) + "\n", encoding="utf-8")
    return watchlist


def test_check_cli_two_runs_report_original_first_detected(tmp_path, monkeypatch):
    """Acceptance: first run records, second run reports the original date."""
    from click.testing import CliRunner

    from cli.main import cli as _cli

    ledger_root = tmp_path / "ledger"
    watchlist = _write_watchlist(tmp_path)

    def run(now):
        monkeypatch.setattr("core.detections.ledger.now_iso", lambda: now)
        out = CliRunner().invoke(
            _cli,
            [
                "check",
                "--watchlist",
                str(watchlist),
                "--event",
                "data/fixtures/django-eol/event.json",
                "--ledger",
                str(ledger_root),
            ],
        )
        assert out.exit_code == 0, out.output
        return out.output

    first = run("2026-07-01T00:00:00+00:00")
    assert "django==4.2: AFFECTED (AFFECTS_VERSION)" in first, first
    # First run records and reports its own detection day.
    assert "first detected 2026-07-01" in first, first

    second = run("2026-10-01T00:00:00+00:00")
    # Second run reports the ORIGINAL date, not today.
    assert "first detected 2026-07-01" in second, second
    assert "first detected 2026-10-01" not in second


def test_check_cli_ledger_disabled_keeps_per_run_behavior(tmp_path):
    """--ledger '' records nothing and claims nothing (current behavior)."""
    from click.testing import CliRunner

    from cli.main import cli as _cli

    watchlist = _write_watchlist(tmp_path)
    out = CliRunner().invoke(
        _cli,
        [
            "check",
            "--watchlist",
            str(watchlist),
            "--event",
            "data/fixtures/django-eol/event.json",
            "--ledger",
            "",
        ],
    )
    assert out.exit_code == 0, out.output
    assert "django==4.2: AFFECTED" in out.output
    assert "first detected" not in out.output
    assert not (tmp_path / "ledger").exists()


def test_check_cli_digest_carries_first_detected(tmp_path, monkeypatch):
    """Digest shape (cron/webhook) surfaces the first-seen date too."""
    from click.testing import CliRunner

    from cli.main import cli as _cli

    ledger_root = tmp_path / "ledger"
    watchlist = _write_watchlist(tmp_path)

    monkeypatch.setattr("core.detections.ledger.now_iso", lambda: "2026-07-01T00:00:00+00:00")
    first = CliRunner().invoke(
        _cli,
        [
            "check",
            "--watchlist",
            str(watchlist),
            "--event",
            "data/fixtures/django-eol/event.json",
            "--ledger",
            str(ledger_root),
        ],
    )
    assert first.exit_code == 0, first.output

    monkeypatch.setattr("core.detections.ledger.now_iso", lambda: "2026-10-01T00:00:00+00:00")
    second = CliRunner().invoke(
        _cli,
        [
            "check",
            "--watchlist",
            str(watchlist),
            "--event",
            "data/fixtures/django-eol/event.json",
            "--ledger",
            str(ledger_root),
            "--digest",
        ],
    )
    assert second.exit_code == 0, second.output
    assert "first detected 2026-07-01" in second.output


def test_check_cli_records_under_default_dot_openpulse(tmp_path, monkeypatch):
    """Default root .openpulse/detections under the working directory."""
    from pathlib import Path

    from click.testing import CliRunner

    from cli.main import cli as _cli

    watchlist = _write_watchlist(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("core.detections.ledger.now_iso", lambda: "2026-07-01T00:00:00+00:00")
    event_path = (
        Path(__file__).resolve().parent.parent / "data" / "fixtures" / "django-eol" / "event.json"
    )
    out = CliRunner().invoke(
        _cli,
        [
            "check",
            "--watchlist",
            str(watchlist),
            "--event",
            str(event_path),
        ],
    )
    assert out.exit_code == 0, out.output
    ledger_dir = tmp_path / ".openpulse" / "detections" / "django"
    assert ledger_dir.is_dir()
    entries = list(ledger_dir.glob("*.json"))
    assert len(entries) == 1
    payload = json.loads(entries[0].read_text(encoding="utf-8"))
    assert payload["finding_class"] == ledger.LIFECYCLE
    assert payload["subject"] == "EOL"
    assert payload["scope"] == ["4.2"]
    assert payload["first_seen"] == "2026-07-01T00:00:00+00:00"
    # Git-ignored by default: .openpulse/ is already in .gitignore.


def test_check_cli_reports_earliest_first_detected_across_causes(tmp_path, monkeypatch):
    """A dep with a fresh lifecycle cause and an older security record
    reports the security record's date - earliest across all of the
    verdict's recorded facts, not the first recorded fact."""
    from click.testing import CliRunner

    from cli.main import cli as _cli

    ledger_root = tmp_path / "ledger"
    watchlist = tmp_path / "wl.yaml"
    watchlist.write_text(
        "\n".join(_WL_LINES) + "\n",
        encoding="utf-8",
    )
    bundle_dir = tmp_path / "bundles"
    bundle_dir.mkdir()
    (bundle_dir / "django.json").write_text(
        json.dumps(_osv_bundle("4.2")),
        encoding="utf-8",
    )

    # July: a security run detects the CVE first.
    monkeypatch.setattr("core.detections.ledger.now_iso", lambda: "2026-07-01T00:00:00+00:00")
    security_only = CliRunner().invoke(
        _cli,
        [
            "check",
            "--watchlist",
            str(watchlist),
            "--raw-bundle-dir",
            str(bundle_dir),
            "--ledger",
            str(ledger_root),
        ],
    )
    assert security_only.exit_code == 0, security_only.output

    # October: same run now also sees the lifecycle event. The security
    # record from July is the earliest fact for this dependency.
    monkeypatch.setattr("core.detections.ledger.now_iso", lambda: "2026-10-01T00:00:00+00:00")
    both = CliRunner().invoke(
        _cli,
        [
            "check",
            "--watchlist",
            str(watchlist),
            "--event",
            "data/fixtures/django-eol/event.json",
            "--raw-bundle-dir",
            str(bundle_dir),
            "--ledger",
            str(ledger_root),
        ],
    )
    assert both.exit_code == 0, both.output
    assert "first detected 2026-07-01" in both.output, both.output
    assert "first detected 2026-10-01" not in both.output, both.output


# ---------------------------------------------------------------------------
# Report feed: ledger first_seen survives into lead time / Upcoming Changes
# ---------------------------------------------------------------------------


def _report_item(project, finding):
    return {"project": project, "pulse": {"facets": {}}, "findings": [finding]}


def test_report_ledger_feeds_upcoming_changes_across_runs(tmp_path):
    """Warning windows survive across runs via the ledger (issue #41)."""
    from core.detections import ledger as ledger_mod
    from reports.generate import build_report

    root = tmp_path / "ledger"
    # A check run in July first detected django 4.2's upcoming EOL.
    ledger_mod.record_detection(
        "django",
        "lifecycle",
        "EOL",
        ["4.2"],
        detected_at="2026-07-01T00:00:00+00:00",
        root=root,
    )
    finding = {
        "analyst": "change",
        "event_type": "EOL",
        "signal": "lifecycle",
        "impact": "REVIEW",
        "title": "Django 4.2 EOL approaching",
        "event_date": "2026-12-15",
        "effective_at": "2026-12-15",
        "scope": {"kind": "version", "versions": ["4.2"]},
        "affected_versions": ["4.2"],
        "sources": ["endoflife.date"],
    }
    markdown = build_report(
        "2026-10",
        [_report_item("django", finding)],
        # Pinned before the effective date: the upcoming line this asserts
        # only renders while the change is still ahead (issue: time-bomb test).
        today=date(2026, 10, 1),
        ledger_root=str(root),
        history_keys=TEST_KEYS,
    )
    assert "OpenPulse first detected: 2026-07-01" in markdown, markdown
    assert "167 days until effective" in markdown


def test_report_without_ledger_makes_no_detection_claim(tmp_path):
    """No ledger -> no invented first-detected date (unknown stays unknown)."""
    from reports.generate import build_report

    finding = {
        "analyst": "change",
        "event_type": "EOL",
        "signal": "lifecycle",
        "impact": "REVIEW",
        "title": "Django 4.2 EOL approaching",
        "event_date": "2026-12-15",
        "effective_at": "2026-12-15",
        "scope": {"kind": "version", "versions": ["4.2"]},
        "affected_versions": ["4.2"],
        "sources": ["endoflife.date"],
    }
    markdown = build_report(
        "2026-10",
        [_report_item("django", finding)],
        # Pinned before the effective date so an invented date would render.
        today=date(2026, 10, 1),
    )
    assert "OpenPulse first detected: 2026-07-01" not in markdown


def test_report_existing_first_detected_at_is_never_overwritten(tmp_path):
    """Sweep/observation-derived dates win; the ledger never rewrites them."""
    from core.detections import ledger as ledger_mod
    from reports.generate import build_report

    root = tmp_path / "ledger"
    ledger_mod.record_detection(
        "django",
        "lifecycle",
        "EOL",
        ["4.2"],
        detected_at="2026-07-01T00:00:00+00:00",
        root=root,
    )
    finding = {
        "analyst": "change",
        "event_type": "EOL",
        "signal": "lifecycle",
        "impact": "REVIEW",
        "title": "Django 4.2 EOL approaching",
        "event_date": "2026-12-15",
        "effective_at": "2026-12-15",
        "first_detected_at": "2026-09-01",
        "scope": {"kind": "version", "versions": ["4.2"]},
        "affected_versions": ["4.2"],
        "sources": ["endoflife.date"],
    }
    markdown = build_report(
        "2026-10",
        [_report_item("django", finding)],
        # Pinned before the effective date: the upcoming line this asserts
        # only renders while the change is still ahead (issue: time-bomb test).
        today=date(2026, 10, 1),
        ledger_root=str(root),
        history_keys=TEST_KEYS,
    )
    assert "OpenPulse first detected: 2026-09-01" in markdown
    assert "OpenPulse first detected: 2026-07-01" not in markdown


# ---------------------------------------------------------------------------
# Review fixes: story propagation, SUPPORT_CHANGE parity, CLI resilience,
# entry verification on read
# ---------------------------------------------------------------------------


def test_story_merge_keeps_earliest_first_detected():
    """Merged lifecycle stories keep the group's earliest detection.

    Regression for the review finding: ``_story`` dropped
    ``first_detected_at``, so ledger-filled lifecycle findings lost
    their dates at the aggregation step and upcoming computations
    fell back to unknown.
    """
    from analyzers.event_correlation import aggregate_lifecycle

    def eol(cycle, first):
        return {
            "analyst": "change",
            "event_type": "EOL",
            "impact": "REVIEW",
            "title": f"Django {cycle} EOL approaching",
            "affected_versions": [cycle],
            "event_date": "2026-12-15",
            "first_detected_at": first,
            "supporting": [{"collector": "endoflife", "product": "django"}],
        }

    stories = aggregate_lifecycle([eol("4.2", "2026-07-01"), eol("5.0", "2026-08-15")])
    assert len(stories) == 1
    assert stories[0]["first_detected_at"] == "2026-07-01", stories[0]


def test_story_merge_without_dates_makes_no_detection_claim():
    """No member carries a date -> the story claims none (unknown)."""
    from analyzers.event_correlation import aggregate_lifecycle

    def eol(cycle):
        return {
            "analyst": "change",
            "event_type": "EOL",
            "impact": "REVIEW",
            "title": f"Django {cycle} EOL approaching",
            "affected_versions": [cycle],
            "event_date": "2026-12-15",
            "supporting": [{"collector": "endoflife", "product": "django"}],
        }

    stories = aggregate_lifecycle([eol("4.2"), eol("5.0")])
    assert len(stories) == 1
    assert "first_detected_at" not in stories[0]


def test_support_change_is_a_durable_lifecycle_fact(tmp_path):
    """Write/read parity: SUPPORT_CHANGE records on check AND reads back.

    Regression for the review finding: ``_ledger_fact`` omitted
    SUPPORT_CHANGE while the check side recorded it - a written fact
    the report could never look up (write-without-read).
    """
    from reports.generate import _ledger_fact

    # A SUPPORT_CHANGE event built from the checked-in django-eol
    # fixture (same shape, one field changed) - no new fixture file.
    payload = json.load(open("data/fixtures/django-eol/event.json"))
    payload["id"] = "evt-django-support-001"
    payload["event_type"] = "SUPPORT_CHANGE"
    event = OSSEvent(**payload)

    # Writer side: a SUPPORT_CHANGE verdict must yield a lifecycle fact.
    dep = {"kind": "package", "package": "django", "ecosystem": "PyPI", "version": "4.2"}
    result = check_dependency(dep, [event])
    facts = detections_from_verdicts([result], [event])
    support = [f for f in facts if f["subject"] == "SUPPORT_CHANGE"]
    assert support, "writer must emit a SUPPORT_CHANGE fact"
    assert support[0]["finding_class"] == ledger.LIFECYCLE
    assert support[0]["scope"] == ["4.2"]

    # Reader side: a SUPPORT_CHANGE finding must map to the same fact.
    finding = {
        "event_type": "SUPPORT_CHANGE",
        "scope": {"kind": "version", "versions": ["4.2"]},
        "affected_versions": ["4.2"],
    }
    fact = _ledger_fact(finding)
    assert fact is not None, "reader must map SUPPORT_CHANGE findings"
    assert fact == (ledger.LIFECYCLE, "SUPPORT_CHANGE", ["4.2"])

    # End-to-end parity: record via the writer identity, read via the
    # reader identity - same key, or the report can never find it.
    root = tmp_path / "ledger"
    recorded = ledger.record_detection(
        support[0]["project"],
        fact[0],
        fact[1],
        fact[2],
        detected_at="2026-07-01T00:00:00+00:00",
        root=root,
    )
    assert recorded["recorded_now"] is True
    assert (
        ledger.first_seen(support[0]["project"], fact[0], fact[1], fact[2], root=root)
        == "2026-07-01T00:00:00+00:00"
    )


def test_tampered_entry_degrades_to_unknown_and_fresh_write(root):
    """Content hash is verified on READ, not just written at record time.

    A JSON-valid edit of ``first_seen`` must not be trusted for a
    detection claim; the entry degrades to unknown on read, and a
    re-detection rewrites it fresh (earliest-wins never applies to
    untrusted data).
    """
    ledger.record_detection(
        "django",
        "lifecycle",
        "EOL",
        ["4.2"],
        detected_at="2026-07-01T00:00:00+00:00",
        root=root,
    )
    path = root / "django" / (ledger.fact_key("django", "lifecycle", "EOL", ["4.2"]) + ".json")
    entry = json.loads(path.read_text(encoding="utf-8"))
    entry["first_seen"] = "2020-01-01T00:00:00+00:00"  # JSON-valid tamper
    path.write_text(json.dumps(entry, indent=2, sort_keys=True), encoding="utf-8")

    # Read: tampered -> unknown, never the fabricated 2020 date.
    assert ledger.first_seen("django", "lifecycle", "EOL", ["4.2"], root=root) is None

    # Re-detection: untrusted data merges nothing - writes fresh.
    fresh = ledger.record_detection(
        "django",
        "lifecycle",
        "EOL",
        ["4.2"],
        detected_at="2026-09-01T00:00:00+00:00",
        root=root,
    )
    assert fresh["recorded_now"] is True
    assert fresh["first_seen"] == "2026-09-01T00:00:00+00:00"


def test_verify_entry_pins_key_and_hash_normalization(root):
    """fact_key and fact_content_hash normalize identically.

    A scope recorded with different case/whitespace must verify fine
    (same normalized identity); an edited scope must fail (the hash
    covers it). Pins the identity contract the docstring claims.
    """
    ledger.record_detection(
        "django",
        "lifecycle",
        "EOL",
        ["4.2"],
        detected_at="2026-07-01T00:00:00+00:00",
        root=root,
    )
    path = root / "django" / (ledger.fact_key("django", "lifecycle", "EOL", ["4.2"]) + ".json")
    entry = json.loads(path.read_text(encoding="utf-8"))
    assert ledger.verify_entry(entry) is True

    # Same fact recorded with noisy scope -> same key, hash verifies.
    again = ledger.record_detection(
        "django",
        "lifecycle",
        "EOL",
        ["  4.2  "],
        detected_at="2026-08-01T00:00:00+00:00",
        root=root,
    )
    assert again["recorded_now"] is False
    assert again["first_seen"] == "2026-07-01T00:00:00+00:00"

    # Edited scope -> hash mismatch -> untrusted.
    entry["scope"] = ["4.2", "5.0"]
    assert ledger.verify_entry(entry) is False


def test_check_cli_ledger_busy_never_crashes_the_run(tmp_path, monkeypatch):
    """A busy ledger lock degrades the run, never a traceback.

    Cron reliability: acquisition must not crash the command - warn
    on stderr and continue without ledger enrichment.
    """
    from click.testing import CliRunner

    from cli.main import cli as _cli
    from core.detections import ledger as ledger_mod

    watchlist = _write_watchlist(tmp_path)
    ledger_root = tmp_path / "ledger"
    (ledger_root / "django").mkdir(parents=True)
    # The ledger lock is genuinely held by someone else for the whole run.
    monkeypatch.setattr(ledger_mod, "_LOCK_WAIT_SECONDS", 0.05)
    with ledger_mod.ledger_lock(ledger_root, "django", wait_seconds=1):
        out = CliRunner().invoke(
            _cli,
            [
                "check",
                "--watchlist",
                str(watchlist),
                "--event",
                "data/fixtures/django-eol/event.json",
                "--ledger",
                str(ledger_root),
            ],
        )
    assert out.exit_code == 0, (out.output, out.exception)
    assert "django==4.2: AFFECTED" in out.output
    assert "ledger busy" in out.output
    # No claim was made: degraded to per-run behavior.
    assert "first detected" not in out.output
