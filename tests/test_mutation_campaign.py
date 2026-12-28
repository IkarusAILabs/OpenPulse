"""The defect re-injection campaign (conformance/mutation.py) can still run.

`reproduce.py --check` reads the stored mutation.json, so nothing noticed when
the script's own baseline check began to refuse clean code (#365). Pinned here:
the clean baseline is accepted, a failing one is refused, and one mutant goes
through the real command with the published outcome.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONFORMANCE = ROOT / "conformance"
sys.path.insert(0, str(CONFORMANCE))

import mutation  # noqa: E402

PUBLISHED = json.loads((CONFORMANCE / "results" / "mutation.json").read_text(encoding="utf-8"))


@pytest.fixture
def other_detectors_clean(monkeypatch):
    """Leave the matrix as the only detector that can refuse."""
    for name in (
        "_randomized_failures",
        "_regression_failures",
        "_differential_failures",
        "_invariant_failures",
    ):
        monkeypatch.setattr(mutation, name, lambda: 0)


def _recorded(monkeypatch, tmp_path, change):
    data = json.loads((CONFORMANCE / "results" / "matrix.json").read_text(encoding="utf-8"))
    change(data["disagreements"])
    (tmp_path / "matrix.json").write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(mutation, "RESULTS", tmp_path)


def _injected(mutant_id):
    _, _, module, function, old, new = next(m for m in mutation.MUTANTS if m[0] == mutant_id)
    return mutation.mutated(module, function, old, new)


def test_the_accepted_differences_do_not_fail_the_baseline(other_detectors_clean):
    signature = mutation.check_baseline()
    # They are still there: compared with what is recorded, not ignored.
    assert sum(signature.values()) == 72


def test_a_defect_the_matrix_sees_is_refused(other_detectors_clean):
    with _injected("D4"), pytest.raises(SystemExit, match="baseline already fails") as refused:
        mutation.check_baseline()
    assert "unexpected: " in str(refused.value)


def test_a_defect_only_another_detector_sees_is_refused(monkeypatch):
    # D16 is invisible to the matrix. The regression tests would run pytest
    # inside this process, so the invariants must refuse it here.
    monkeypatch.setattr(mutation, "_regression_failures", lambda: 0)
    with _injected("D16"):
        assert mutation._matrix_deviations() == []
        with pytest.raises(SystemExit, match="baseline already fails"):
            mutation.check_baseline()


def test_a_missing_accepted_difference_is_refused(monkeypatch, tmp_path, other_detectors_clean):
    def add(rows):
        rows.append({**rows[0], "dependency": "redis==0.0.0"})

    _recorded(monkeypatch, tmp_path, add)
    with pytest.raises(SystemExit, match="recorded but not observed"):
        mutation.check_baseline()


def test_recording_an_unsafe_difference_does_not_make_it_acceptable(
    monkeypatch, tmp_path, other_detectors_clean
):
    unsafe = "unsafe: clears what the specification does not"
    _recorded(monkeypatch, tmp_path, lambda rows: rows[0].update(severity=unsafe))
    with pytest.raises(SystemExit, match="recorded but not acceptable"):
        mutation.check_baseline()


def test_the_published_result_covers_every_mutant():
    assert [r["mutant"] for r in PUBLISHED["mutants"]] == [m[0] for m in mutation.MUTANTS]
    assert PUBLISHED["caught"] == PUBLISHED["total"] == len(mutation.MUTANTS)


def test_the_command_runs_one_mutant_with_the_published_outcome():
    """The whole command: the full baseline, then D16 against every detector."""
    stored = (CONFORMANCE / "results" / "mutation.json").read_bytes()
    # The command runs pytest itself; this run's settings must not reach it.
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    done = subprocess.run(  # noqa: S603 - this interpreter, fixed script path
        [sys.executable, str(CONFORMANCE / "mutation.py"), "--only", "D16"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    row = next(r for r in PUBLISHED["mutants"] if r["mutant"] == "D16")
    outcome = (
        f"matrix={row['matrix']!s:5} random={row['randomized']!s:5} "
        f"tests={row['regression_tests']!s:5} versions={row['version_differential']!s:5} "
        f"invariants={row['invariants']!s:5}"
    )
    assert outcome in done.stdout
    assert "caught 1 of 1 mutants" in done.stdout
    # A partial run leaves the published result alone.
    assert (CONFORMANCE / "results" / "mutation.json").read_bytes() == stored
