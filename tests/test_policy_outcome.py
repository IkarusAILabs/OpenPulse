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


# --- check, attest and --exit-insufficient (step 3) ----------------------------------------

EVENT = str(ROOT / "data/fixtures/django-eol/event.json")
MANIFEST = str(ROOT / "data/fixtures/manifests/requirements.txt")
MAL = {"vulns": [{"id": "MAL-2026-0001"}]}


def _check(*extra):
    args = ["check", "--manifest", MANIFEST, "--event", EVENT, "--replay", "--ledger", ""]
    return CliRunner().invoke(cli, [*args, *extra])


def _attest(tmp_path, *extra):
    args = ["attest", "--manifest", MANIFEST, "--event", EVENT, "--replay"]
    return CliRunner().invoke(cli, [*args, "--output", str(tmp_path / "c.jsonl"), *extra])


def test_check_says_insufficient_without_changing_its_exit_code(policy):
    # conftest: OSV does not answer, so the prohibited check did not run.
    result = _check("--policy", policy)
    assert result.exit_code == 0, result.output
    assert "prohibited check(s) did not run" in result.output  # the existing line, unchanged
    assert "policy outcome: INSUFFICIENT_EVIDENCE" in result.output
    assert "check_not_run" in result.output


def test_check_exits_with_the_opt_in_code_when_insufficient(policy):
    assert _check("--policy", policy, "--exit-insufficient", "3").exit_code == 3


def test_attest_reports_and_opts_in_like_check(policy, tmp_path):
    plain = _attest(tmp_path, "--policy", policy)
    assert plain.exit_code == 0, plain.output
    assert "policy outcome: INSUFFICIENT_EVIDENCE" in plain.output
    assert _attest(tmp_path, "--policy", policy, "--exit-insufficient", "3").exit_code == 3


def test_a_violation_still_exits_1_with_the_opt_in(policy, tmp_path, monkeypatch):
    monkeypatch.setattr("core.malicious.default_query", lambda _body: (200, MAL))
    assert _check("--policy", policy, "--exit-insufficient", "3").exit_code == 1
    result = _attest(tmp_path, "--policy", policy, "--exit-insufficient", "3")
    assert result.exit_code == 1
    assert "policy outcome: VIOLATION" in result.output


def test_a_breached_fail_on_outranks_insufficient_evidence(policy):
    # django==4.2 is affected by the end-of-life event: --fail-on still exits 1.
    result = _check("--policy", policy, "--fail-on", "affected", "--exit-insufficient", "3")
    assert result.exit_code == 1, result.output


def test_without_a_policy_the_opt_in_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = _check("--exit-insufficient", "3")
    assert result.exit_code == 0, result.output
    assert "policy outcome" not in result.output


def test_the_gate_keeps_exit_1_for_an_unchecked_check_unless_opted_in(policy, tmp_path):
    (tmp_path / "requirements.txt").write_text("flask==3.0.3\n", encoding="utf-8")
    default = _gate("requirements.txt", "--policy", policy)
    assert default.exit_code == 1
    assert "policy: PROHIBITED unchecked confirmed_malicious" in default.output
    opted = _gate(
        "requirements.txt", "--policy", policy, "--exit-insufficient", "3", "--receipt", "r.json"
    )
    assert opted.exit_code == 3
    assert "policy: PROHIBITED unchecked confirmed_malicious" in opted.output  # still listed
    receipt = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert (receipt["decision"], receipt["exit_code"], receipt["outcome"]) == (
        "failed",
        3,
        "INSUFFICIENT_EVIDENCE",
    )


def test_the_gate_opt_in_counts_an_uncovered_ecosystem(policy):
    assert _gate(str(COMPOSER), "--policy", policy).exit_code == 0
    assert _gate(str(COMPOSER), "--policy", policy, "--exit-insufficient", "3").exit_code == 3


def test_the_gate_keeps_1_for_a_violation_and_2_for_an_unreadable_file(
    policy, tmp_path, monkeypatch
):
    (tmp_path / "package-lock.json").write_text("{not json", encoding="utf-8")
    assert _gate("package-lock.json", "--policy", policy, "--exit-insufficient", "3").exit_code == 2
    monkeypatch.setattr("core.malicious.default_query", lambda _body: (200, MAL))
    (tmp_path / "requirements.txt").write_text("flask==3.0.3\n", encoding="utf-8")
    assert _gate("requirements.txt", "--policy", policy, "--exit-insufficient", "3").exit_code == 1


@pytest.mark.parametrize("code", ["0", "2", "126"])
def test_an_exit_code_that_would_be_ambiguous_is_refused(policy, code):
    result = _gate(str(COMPOSER), "--policy", policy, "--exit-insufficient", code)
    assert result.exit_code == 2
    assert "--exit-insufficient" in result.output


# --- SARIF, the job summary and the Action (step 4) ----------------------------------------

LOCKFILE_COMPOSER = str(COMPOSER)


def test_attest_puts_what_was_not_established_in_sarif_and_the_summary(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    policy = tmp_path / "policy.yml"
    policy.write_text(
        yaml.safe_dump({"version": 1, "prohibit": ["digest_mismatch"]}), encoding="utf-8"
    )
    args = [
        "attest", "--lockfile", LOCKFILE_COMPOSER, "--event", EVENT, "--replay",
        "--policy", str(policy), "--output", "c.jsonl", "--sarif", "r.sarif", "--summary", "s.md",
    ]  # fmt: skip
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0, result.output
    run = json.loads((tmp_path / "r.sarif").read_text(encoding="utf-8"))["runs"][0]
    assert run["properties"]["policy_outcome"] == "INSUFFICIENT_EVIDENCE"
    assert run["properties"]["policy_not_established"] == 3
    notes = [r for r in run["results"] if r["ruleId"] == "openpulse/policy/insufficient-evidence"]
    assert len(notes) == 3 and {r["level"] for r in notes} == {"note"}
    assert {r["properties"]["reason"] for r in notes} == {"ecosystem_not_covered"}
    assert all(r["properties"]["used_in_verdict"] is False for r in notes)
    assert all(
        r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"].endswith("composer.lock")
        for r in notes
    )
    rule = {r["id"]: r for r in run["tool"]["driver"]["rules"]}
    assert "openpulse/policy/insufficient-evidence" in rule
    summary = (tmp_path / "s.md").read_text(encoding="utf-8")
    assert "- Trust policy outcome: **INSUFFICIENT_EVIDENCE**" in summary
    assert "### Trust policy: not established" in summary
    # Notes never land in the verdict table.
    verdict_table = summary.split("### Trust policy")[0]
    assert "ecosystem_not_covered" not in verdict_table


def test_without_a_policy_sarif_names_no_outcome(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    args = [
        "attest", "--lockfile", LOCKFILE_COMPOSER, "--event", EVENT, "--replay",
        "--output", "c.jsonl", "--sarif", "r.sarif", "--summary", "s.md",
    ]  # fmt: skip
    assert CliRunner().invoke(cli, args).exit_code == 0
    run = json.loads((tmp_path / "r.sarif").read_text(encoding="utf-8"))["runs"][0]
    assert run["properties"]["policy_outcome"] is None
    assert not [r for r in run["results"] if r["ruleId"].startswith("openpulse/policy/")]
    assert "Trust policy" not in (tmp_path / "s.md").read_text(encoding="utf-8")


def test_the_action_exposes_the_policy_outcome_from_both_paths():
    action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    value = action["outputs"]["policy-outcome"]["value"]
    assert "steps.run.outputs.policy-outcome" in value
    assert "steps.gate.outputs.policy-outcome" in value
    run = next(s for s in action["runs"]["steps"] if s.get("id") == "run")["run"]
    assert 'echo "policy-outcome=$outcome"' in run
    assert '.get("policy_outcome")' in run
