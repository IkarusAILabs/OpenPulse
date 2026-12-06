"""Insufficient evidence as its own outcome (Phase 16 item A4, docs/INSUFFICIENT_EVIDENCE.md).

Exit criterion for this step: every policy evaluation has one outcome,
PASS, VIOLATION or INSUFFICIENT_EVIDENCE, and `openpulse gate` never counts a
package as checked when no check exists for its ecosystem. No exit code
changes: a package in an ecosystem the checks do not cover is reported, not
failed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from cli.main import cli
from core import gate_receipt
from core import policy_outcome as po

ROOT = Path(__file__).resolve().parents[1]
COMPOSER = ROOT / "data/fixtures/lockfiles/composer.lock"
CARGO = ROOT / "data/fixtures/lockfiles/Cargo.lock"


# --- the outcome ---------------------------------------------------------------------------


def test_a_violation_outranks_everything_not_established():
    missing = [po.item(po.CHECK_NOT_RUN, "PyPI:flask==3.0.3")]
    assert po.outcome([{"condition": "confirmed_malicious"}], missing) == po.VIOLATION
    assert po.outcome([], missing) == po.INSUFFICIENT
    assert po.outcome([], []) == po.PASS


def test_listed_inputs_do_not_change_the_outcome():
    listed = [
        po.item(po.ENTRY_UNPINNED, "flask"),
        po.item(po.COVERAGE_PARTIAL, "acme/app"),
    ]
    assert not any(i["counted"] for i in listed)
    assert po.outcome([], listed) == po.PASS
    assert po.summary_line(po.PASS, listed) == "policy outcome: PASS"


def test_every_reason_is_named_and_an_unknown_one_is_refused():
    assert set(po.REASONS) == {
        "check_not_run",
        "budget_spent",
        "ecosystem_not_covered",
        "file_unreadable",
        "entry_unpinned",
        "coverage_partial",
    }
    with pytest.raises(ValueError):
        po.item("looks_fine", "x")


def test_a_spent_budget_is_told_apart_from_a_source_that_did_not_answer():
    budget = {
        "condition": "unchecked confirmed_malicious",
        "dependency": "npm:left-pad==1.3.0",
        "check": "malicious",
        "statement": "malicious-package records not checked: the session lookup budget is spent",
    }
    down = dict(budget, statement="malicious-package records not checked: OSV did not answer")
    assert po.from_unchecked(budget)["reason"] == po.BUDGET_SPENT
    assert po.from_unchecked(down)["reason"] == po.CHECK_NOT_RUN
    assert po.from_unchecked(down)["condition"] == "confirmed_malicious"


def test_the_summary_counts_each_reason_in_a_fixed_order():
    items = [
        po.item(po.ECOSYSTEM_NOT_COVERED, "crates.io:serde==1.0.210"),
        po.item(po.CHECK_NOT_RUN, "PyPI:flask==3.0.3"),
        po.item(po.CHECK_NOT_RUN, "PyPI:django==4.2"),
        po.item(po.ENTRY_UNPINNED, "local-crate"),
    ]
    assert po.summary_line(po.INSUFFICIENT, items) == (
        "policy outcome: INSUFFICIENT_EVIDENCE "
        "(3 not established: 2 check_not_run, 1 ecosystem_not_covered)"
    )


# --- the receipt ---------------------------------------------------------------------------


def test_a_receipt_records_reasons_and_labels_never_statements():
    item = po.item(
        po.CHECK_NOT_RUN,
        "PyPI:flask==3.0.3",
        condition="confirmed_malicious",
        check="malicious",
        detail="OSV said: <script>alert(1)</script>",
    )
    receipt = gate_receipt.build(
        files=[],
        decision="failed",
        version="0",
        policy=None,
        private_names=None,
        base_ref=None,
        base_files=None,
        dependencies=1,
        added=None,
        violations=[],
        outcome=po.INSUFFICIENT,
        insufficient=[item, dict(item, dependency="bad label with spaces", reason="made_up")],
    )
    assert receipt["receipt_version"] == "1.1"
    assert receipt["insufficient"][0] == {
        "reason": "check_not_run",
        "condition": "confirmed_malicious",
        "check": "malicious",
        "dependency": "PyPI:flask==3.0.3",
        "counted": True,
    }
    assert receipt["insufficient"][1]["dependency"] is None
    assert receipt["insufficient"][1]["reason"] is None
    assert "script" not in json.dumps(receipt)
    with pytest.raises(ValueError):
        gate_receipt.build(
            files=[],
            decision="passed",
            version="0",
            policy=None,
            private_names=None,
            base_ref=None,
            base_files=None,
            dependencies=0,
            added=None,
            violations=[],
            outcome="LOOKS_FINE",
        )


# --- gate on ecosystems with no checks -----------------------------------------------------


@pytest.fixture
def policy(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "policy.yml"
    path.write_text(
        yaml.safe_dump({"version": 1, "prohibit": ["confirmed_malicious"]}), encoding="utf-8"
    )
    return str(path)


def _gate(*args):
    return CliRunner().invoke(cli, ["gate", *args])


def test_the_gate_never_counts_an_uncovered_package_as_checked(policy, tmp_path):
    result = _gate(str(COMPOSER), str(CARGO), "--policy", policy, "--receipt", "r.json")
    # Exit code unchanged: reported, not failed (the note's open question 1).
    assert result.exit_code == 0, result.output
    assert "5 checked" not in result.output
    assert "gate: passed (5 dependencies; 0 checked, 5 not covered by the policy's checks)" in (
        result.output
    )
    assert (
        "policy outcome: INSUFFICIENT_EVIDENCE (5 not established: 5 ecosystem_not_covered)"
        in result.output
    )
    receipt = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert (receipt["decision"], receipt["exit_code"]) == ("passed", 0)
    assert receipt["outcome"] == "INSUFFICIENT_EVIDENCE"
    uncovered = [i for i in receipt["insufficient"] if i["reason"] == "ecosystem_not_covered"]
    assert {i["dependency"] for i in uncovered} == {
        "Packagist:monolog/monolog==2.9.1",
        "Packagist:psr/log==1.1.4",
        "Packagist:phpunit/phpunit==9.5.20",
        "crates.io:serde==1.0.210",
        "crates.io:serde_derive==1.0.210",
    }
    # digest_mismatch is implied by the gate, so it is named alongside the policy's rule.
    assert all(i["condition"] == "confirmed_malicious, digest_mismatch" for i in uncovered)
    unpinned = {i["dependency"] for i in receipt["insufficient"] if not i["counted"]}
    assert unpinned == {"unpinned/pkg", "local-crate", "git-sourced-crate"}


def test_a_blocklist_still_covers_every_ecosystem(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "policy.yml"
    path.write_text(
        yaml.safe_dump({"version": 1, "blocklist": ["Packagist:psr/log"]}), encoding="utf-8"
    )
    result = _gate(str(COMPOSER), "--policy", str(path))
    assert result.exit_code == 1
    assert "policy: PROHIBITED blocklisted: Packagist:psr/log==1.1.4" in result.output
    assert "policy outcome: VIOLATION" in result.output


def test_a_covered_pass_keeps_its_line_and_says_pass(tmp_path, monkeypatch, policy):
    monkeypatch.setattr("core.malicious.default_query", lambda body: (200, {}))
    (tmp_path / "requirements.txt").write_text("flask==3.0.3\n", encoding="utf-8")
    result = _gate("requirements.txt", "--policy", policy)
    assert result.exit_code == 0, result.output
    assert "gate: passed (1 dependencies, 1 checked, no violation)" in result.output
    assert "policy outcome: PASS" in result.output


def test_without_a_policy_nothing_is_said_about_an_outcome(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = _gate(str(COMPOSER))
    assert result.exit_code == 0
    assert "policy outcome" not in result.output
