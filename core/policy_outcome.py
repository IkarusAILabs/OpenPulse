"""One outcome for a trust-policy run (Phase 16 item A4, docs/INSUFFICIENT_EVIDENCE.md).

``openpulse gate``, ``check --policy`` and ``attest --policy`` used to answer
"no violation" or "violation". A third answer is real: the run could not
establish whether a prohibited condition holds. This module names it, so
every command and output computes it the same way:

- ``VIOLATION``: a prohibited condition holds;
- ``INSUFFICIENT_EVIDENCE``: no violation, but something the policy asks
  about could not be established;
- ``PASS``: every check the policy asks about ran where it applies, and
  none holds.

Each item that could not be established carries one reason from a closed
list (:data:`REASONS`). Whether an item makes the outcome insufficient
(``counted``) is fixed per reason; whether it changes an exit code is the
caller's decision and, by default, stays what it was before this module
existed.

Nothing here reads upstream text into a decision: reasons are derived from
fixed statements the checks themselves write.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

PASS = "PASS"  # noqa: S105 - an outcome name, not a credential
VIOLATION = "VIOLATION"
INSUFFICIENT = "INSUFFICIENT_EVIDENCE"
OUTCOMES = (PASS, VIOLATION, INSUFFICIENT)

CHECK_NOT_RUN = "check_not_run"
BUDGET_SPENT = "budget_spent"
ECOSYSTEM_NOT_COVERED = "ecosystem_not_covered"
FILE_UNREADABLE = "file_unreadable"
ENTRY_UNPINNED = "entry_unpinned"
COVERAGE_PARTIAL = "coverage_partial"

#: reason -> whether it makes the outcome INSUFFICIENT_EVIDENCE. Inputs that
#: are not exactly pinned, and PARTIAL repository coverage, are listed for
#: consumers but do not change the outcome (decision 15 owns PARTIAL).
REASONS: dict[str, bool] = {
    CHECK_NOT_RUN: True,
    BUDGET_SPENT: True,
    ECOSYSTEM_NOT_COVERED: True,
    FILE_UNREADABLE: True,
    ENTRY_UNPINNED: False,
    COVERAGE_PARTIAL: False,
}

#: Reasons that already failed ``openpulse gate`` (exit 1) under
#: ``unchecked: fail`` before this module existed. Only these may fail it by
#: default; anything else fails only when the user opts in.
GATE_FAILING = (CHECK_NOT_RUN, BUDGET_SPENT)


def reason_for_not_performed(statement: str | None) -> str:
    """``budget_spent`` when the check's fixed statement says the budget ran out."""
    return BUDGET_SPENT if "budget" in str(statement or "").lower() else CHECK_NOT_RUN


def item(
    reason: str,
    dependency: str,
    *,
    condition: str | None = None,
    check: str | None = None,
    detail: str = "",
) -> dict[str, Any]:
    """One thing the run could not establish."""
    if reason not in REASONS:
        raise ValueError(f"unknown insufficient-evidence reason {reason!r}")
    return {
        "reason": reason,
        "dependency": str(dependency),
        "condition": condition,
        "check": check,
        "detail": str(detail),
        "counted": REASONS[reason],
    }


def from_unchecked(violation: dict[str, Any]) -> dict[str, Any]:
    """The item for an ``unchecked <condition>`` record (``trust_policy.unchecked``)."""
    condition = str(violation.get("condition") or "").removeprefix("unchecked ")
    statement = str(violation.get("statement") or "")
    return item(
        reason_for_not_performed(statement),
        str(violation.get("dependency") or ""),
        condition=condition or None,
        check=violation.get("check"),
        detail=statement,
    )


def outcome(violations: list[Any], insufficient: list[dict[str, Any]]) -> str:
    """VIOLATION over INSUFFICIENT_EVIDENCE over PASS."""
    if violations:
        return VIOLATION
    if any(i.get("counted") for i in insufficient):
        return INSUFFICIENT
    return PASS


def counts(insufficient: list[dict[str, Any]], counted: bool = True) -> dict[str, int]:
    """Items per reason, in the order of :data:`REASONS`."""
    seen = Counter(i["reason"] for i in insufficient if bool(i.get("counted")) == counted)
    return {reason: seen[reason] for reason in REASONS if seen[reason]}


def summary_line(result: str, insufficient: list[dict[str, Any]]) -> str:
    """``policy outcome: INSUFFICIENT_EVIDENCE (3 not established: 2 check_not_run, ...)``."""
    per = counts(insufficient)
    if result != INSUFFICIENT or not per:
        return f"policy outcome: {result}"
    total = sum(per.values())
    parts = ", ".join(f"{n} {reason}" for reason, n in per.items())
    return f"policy outcome: {result} ({total} not established: {parts})"


def dependency_labels(insufficient: list[dict[str, Any]], reason: str) -> set[str]:
    """Distinct dependency labels with an item of ``reason``."""
    return {i["dependency"] for i in insufficient if i["reason"] == reason}


__all__ = [
    "BUDGET_SPENT",
    "CHECK_NOT_RUN",
    "COVERAGE_PARTIAL",
    "ECOSYSTEM_NOT_COVERED",
    "ENTRY_UNPINNED",
    "FILE_UNREADABLE",
    "GATE_FAILING",
    "INSUFFICIENT",
    "OUTCOMES",
    "PASS",
    "REASONS",
    "VIOLATION",
    "counts",
    "dependency_labels",
    "from_unchecked",
    "item",
    "outcome",
    "reason_for_not_performed",
    "summary_line",
]
