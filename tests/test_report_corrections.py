"""The published 2026 editions stay corrected.

September to December 2026 were generated while OpenPulse read endoflife.date's
``support: true`` as "support ended" (#409). They were corrected on 2026-12-31
against the endoflife.date data of each report date.
"""

import json
import re
from pathlib import Path

import pytest

REPORTS = Path(__file__).resolve().parents[1] / "reports"

#: Release lines whose active support continued on the report date.
SUPPORTED = {
    "2026-09": {
        "apache-airflow": ["3.3"], "gradle": ["9"], "grafana": ["13.2"], "react": ["19"],
        "redis": ["8.10"], "traefik": ["3.7"], "vue": ["3.5"], "zookeeper": ["3.9", "3.8"],
    },
    "2026-10": {
        "apache-airflow": ["3.3"], "gradle": ["9"], "grafana": ["13.2"], "react": ["19"],
        "redis": ["8.10"], "traefik": ["3.7"], "vue": ["3.5"], "zookeeper": ["3.9", "3.8"],
    },
    "2026-11": {
        "apache-airflow": ["3.3"], "gradle": ["9"], "grafana": ["13.3"], "mysql": ["26.10"],
        "react": ["19"], "redis": ["8.10"], "traefik": ["3.7"], "vue": ["3.5"],
        "zookeeper": ["3.9", "3.8"],
    },
    "2026-12": {
        "apache-airflow": ["3.4"], "gradle": ["9"], "grafana": ["13.3"], "mysql": ["26.10"],
        "nestjs": ["12"], "react": ["19"], "redis": ["8.12"], "traefik": ["3.8"],
        "vue": ["3.5"], "zookeeper": ["3.9", "3.8"],
    },
}  # fmt: skip


def _support_ended(text):
    """(product, version) pairs the edition reports as out of active support."""
    out = set()
    for product, versions in re.findall(
        r"([\w-]+) lifecycle: ended active support \(([^)]*)\)", text
    ):
        out |= {(product, v.strip()) for v in versions.split(",")}
    out |= set(re.findall(r"([\w-]+) ([\w.]+) (?:ended active support|support ended)", text))
    return out


@pytest.mark.parametrize("month", sorted(SUPPORTED))
@pytest.mark.parametrize("name", ["{}-openpulse.md", "lifecycle-{}.md"])
def test_supported_lines_are_not_reported_as_ended(month, name):
    text = (REPORTS / name.format(month)).read_text(encoding="utf-8")
    ended = _support_ended(text)
    assert ended, "the edition still reports real support ends"
    wrong = {(p, v) for p, versions in SUPPORTED[month].items() for v in versions}
    assert not ended & wrong
    assert "**Correction, 2026-12-31.**" in text


@pytest.mark.parametrize("month", ["2026-10", "2026-11", "2026-12"])
def test_metadata_counts_match_the_corrected_edition(month):
    text = (REPORTS / f"{month}-openpulse.md").read_text(encoding="utf-8")
    meta = json.loads((REPORTS / f"{month}-openpulse.meta.json").read_text(encoding="utf-8"))
    counts = meta["counts"]
    current = counts["narrated_findings"] - counts["historical_findings"]
    assert sum(counts["by_status"].values()) == counts["narrated_findings"]
    assert sum(counts["by_category"].values()) == counts["narrated_findings"]
    assert "- Scope established for " in text and f"/{current} findings." in text
    appendix = text.split("### B. All current findings", 1)[1]
    assert len(re.findall(r"^### \*\*", appendix, re.M)) == current
    assert meta["corrections"][0]["date"] == "2026-12-31"
