"""The first end-to-end run of the agent interface, recorded (Phase 16 A3).

data/fixtures/agent-interface-e2e/README.md: SafeAI's real exporter output for a
real dependency change, and the change-evidence documents OpenPulse wrote from
it. These tests keep both sides' recorded documents valid against the v0.1
schemas and OpenPulse's strict reader, so a change on either side that would
break the real exchange fails here, not only on hand-written examples.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import agent_interface

ROOT = Path(__file__).resolve().parents[1]
RECORDED = ROOT / "data" / "fixtures" / "agent-interface-e2e"
SCHEMAS = ROOT / "schemas" / "agent-interface" / "v0.1"
ROUTES = RECORDED / "agent-dependency-routes.json"
EVIDENCE = RECORDED / "dependency-change-evidence.json"
STALE = RECORDED / "dependency-change-evidence-stale.json"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_strict_reader_accepts_safeais_real_output():
    doc, digest = agent_interface.load_routes(ROUTES)
    assert doc["repository"] == "actions/checkout"
    assert doc["pull_request"] == 2462
    assert [a["routes"] for a in doc["agents"]] == [
        ["manifest:package-lock.json", "manifest:package.json", "npm:install"]
    ]
    assert {f["path"] for f in doc["changed_dependency_files"]} == {
        "package-lock.json",
        "package.json",
    }
    # The bytes are kept exactly (.gitattributes): the evidence references this digest.
    assert digest == _load(EVIDENCE)["routes_document_digest"]


def test_the_recorded_evidence_matches_on_the_lockfile():
    doc = _load(EVIDENCE)
    agreement = {f["path"]: f["agreement"] for f in doc["files"]}
    # package.json is not an input to attest for npm: OpenPulse did not compare it (#395).
    assert agreement == {"package-lock.json": "match", "package.json": "not_compared"}
    assert doc["attribution"]["agents_with_routes"] == ["agent-ea4ac20be42c"]
    assert [u["field"] for u in doc["unknowns"]] == ["files"]
    assert doc["unknowns"][0]["reason"].endswith(": package.json")
    assert len(doc["dependencies"]) == 8


def test_a_stale_checkout_refused_the_real_routes_document():
    doc = _load(STALE)
    agreement = {f["path"]: f["agreement"] for f in doc["files"]}
    assert agreement == {"package-lock.json": "hash_mismatch", "package.json": "not_compared"}
    assert doc["attribution"] is None
    assert [u["field"] for u in doc["unknowns"]] == ["attribution"]


@pytest.mark.parametrize(
    ("schema", "path"),
    [
        ("agent-dependency-routes.schema.json", ROUTES),
        ("dependency-change-evidence.schema.json", EVIDENCE),
        ("dependency-change-evidence.schema.json", STALE),
    ],
)
def test_the_recorded_documents_validate(schema, path):
    jsonschema = pytest.importorskip("jsonschema")
    referencing = pytest.importorskip("referencing")
    from referencing.jsonschema import DRAFT202012

    schemas = [_load(p) for p in sorted(SCHEMAS.glob("*.schema.json"))]
    registry = referencing.Registry().with_resources(
        (s["$id"], DRAFT202012.create_resource(s)) for s in schemas
    )
    validator = jsonschema.Draft202012Validator(_load(SCHEMAS / schema), registry=registry)
    errors = [e.message for e in validator.iter_errors(_load(path))]
    assert errors == []
