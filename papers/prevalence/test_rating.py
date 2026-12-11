"""Tests for the rating packets (PROTOCOL.md §6, RATING_GUIDE.md).

python -m pytest papers/prevalence/test_rating.py
"""

import base64

import pytest
from rating import (
    ANSWERS,
    check_sheet,
    cohen_kappa,
    decode_readme,
    guide_section,
    item_html,
    read_packets,
    select_items,
)


def _row(i, **kw):
    base = {
        "ecosystem": "npm",
        "name": f"pkg{i}",
        "rank": i,
        "stratum": "top" if i <= 50 else "tail",
        "repository": f"o/r{i}",
        "dependent_repos_count": 1000 - i,
        "archived": False,
        "osv_matched": [],
        "eol_product": False,
    }
    return {**base, **kw}


MEASURES = (
    [_row(i, archived=True) for i in range(1, 11)]  # Top, archived: Task A
    + [_row(i, archived=True) for i in range(60, 64)]  # Tail, archived: not Task A
    + [_row(i, osv_matched=["GHSA-x"]) for i in range(100, 105)]
    + [_row(i, eol_product=True) for i in range(105, 108)]
    + [_row(i) for i in range(200, 400)]
)


def test_task_a_is_every_archived_top_repository():
    a = [i for i in select_items(MEASURES) if i["task"] == "A" and not i.get("practice")]
    assert sorted(i["package"] for i in a) == sorted(f"pkg{i}" for i in range(1, 11))


def test_task_b_takes_all_matched_when_fewer_than_the_arm_and_samples_the_rest():
    b = [i for i in select_items(MEASURES, practice=0) if i["task"] == "B"]
    assert sum(i["matched"] for i in b) == 8
    assert sum(not i["matched"] for i in b) == 100


def test_selection_is_reproducible_and_shuffled():
    first, second = select_items(MEASURES), select_items(MEASURES)
    assert first == second
    a = [i["package"] for i in first if i["task"] == "A"]
    assert a != sorted(a, key=lambda p: int(p[3:]))  # not in rank order


def test_practice_items_are_drawn_last_and_outside_both_tasks():
    with_practice = select_items(MEASURES)
    without = select_items(MEASURES, practice=0)
    counted = [i for i in with_practice if not i.get("practice")]
    assert _without_subsample(counted) == _without_subsample(without)
    practice = [i for i in with_practice if i.get("practice")]
    assert [i["item"][2:] for i in practice if i["task"] == "B"] == [f"P{n}" for n in range(1, 6)]
    taken = {i["package"] for i in counted}
    assert not taken & {i["package"] for i in practice}
    # Task A practice: archived Tail repositories that Task B didn't take.
    spare_a = {f"pkg{i}" for i in range(60, 64)} - taken
    assert {i["package"] for i in practice if i["task"] == "A"} == spare_a


def test_subsample_is_forty_percent_of_each_task_and_arm_and_changes_nothing_else():
    items = select_items(MEASURES)
    counted = [i for i in items if not i.get("practice")]
    for task, matched in (("A", None), ("B", True), ("B", False)):
        group = [i for i in counted if i["task"] == task and i.get("matched") == matched]
        assert sum(i["subsample"] for i in group) == round(0.4 * len(group))
    assert not any("subsample" in i for i in items if i.get("practice"))
    # Drawn last: the items and their order are those of a draw without it.
    assert _without_subsample(items) == _without_subsample(select_items(MEASURES, subsample=0))
    assert select_items(MEASURES) == items  # reproducible


def _without_subsample(items):
    return [{k: v for k, v in i.items() if k != "subsample"} for i in items]


def test_items_carry_no_rank_or_dependent_counts():
    for item in select_items(MEASURES):
        assert not {"rank", "dependent_repos_count", "dependent_packages_count"} & set(item)


def test_decode_readme():
    body = {"encoding": "base64", "content": base64.b64encode(b"# Moved\n").decode()}
    assert decode_readme(body) == "# Moved\n"
    assert decode_readme({"message": "Not Found"}) is None


def test_guide_section_is_the_tasks_own_text():
    a = guide_section("A")
    assert a.startswith("## Task A:") and "`moved`" in a and "Task B" not in a
    assert guide_section("B").startswith("## Task B:")


def test_packets_escape_the_text_they_show():
    packet = {
        "item": "A001",
        "task": "A",
        "ecosystem": "npm",
        "package": "x",
        "repository": {"url": "https://github.com/o/r", "status": 200, "fields": {}},
        "readme": "<script>alert(1)</script>",
        "registry": {"url": "https://www.npmjs.com/package/x", "status": 200, "fields": {}},
    }
    out = item_html(packet)
    assert "<script>" not in out and "&lt;script&gt;" in out


def _sheet(answers, rater="r1"):
    return [
        {"item": item, "answer": ans, "evidence": "quote", "rater": rater, "rated_at": "t"}
        for item, ans in answers.items()
    ]


def test_check_accepts_a_complete_sheet():
    assert check_sheet(_sheet({"A001": "moved", "A002": "unstated"})) == []


@pytest.mark.parametrize(
    ("rows", "fragment"),
    [
        (_sheet({"A001": "gone"}), "not one of"),
        (_sheet({"B001": "moved"}), "not one of"),
        ([{**_sheet({"A001": "moved"})[0], "evidence": ""}], "needs a line of evidence"),
        (_sheet({"A001": "moved"}) + _sheet({"A002": "moved"}, rater="r2"), "rater"),
        (_sheet({"A001": "moved"}) + _sheet({"B001": "no"}), "one task"),
    ],
)
def test_check_rejects_problems(rows, fragment):
    assert any(fragment in p for p in check_sheet(rows))


def test_unstated_and_no_need_no_evidence():
    rows = [{**r, "evidence": ""} for r in _sheet({"A001": "unstated"})]
    assert check_sheet(rows) == []
    assert set(ANSWERS["B"]) == {"yes", "no-other", "no"}


def test_kappa():
    a = _sheet({"A1": "moved", "A2": "moved", "A3": "unstated", "A4": "unstated"})
    assert cohen_kappa(a, a) == 1.0
    b = _sheet({"A1": "moved", "A2": "unstated", "A3": "moved", "A4": "unstated"})
    assert cohen_kappa(a, b) == pytest.approx(0.0)
    with pytest.raises(ValueError, match="same items"):
        cohen_kappa(a, b[:2])


def test_resume_drops_a_torn_line(tmp_path):
    path = tmp_path / "packets.jsonl"
    path.write_text('{"item": "A001", "x": 1}\n{"item": "A0\n{"item": "A002"}\n', encoding="utf-8")
    assert sorted(read_packets(str(path))) == ["A001", "A002"]
