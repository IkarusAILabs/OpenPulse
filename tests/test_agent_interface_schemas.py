"""The agent-to-dependency attribution interface schemas, v0.1 (Phase 16 A3, decision 22).

docs/AGENT_ATTRIBUTION_INTERFACE.md. Two documents per pull request: SafeAI's
agent-dependency-routes and OpenPulse's dependency-change-evidence. These
tests pin the schemas, their examples, what they refuse, and that their
vocabularies stay the evidence contract's and the policy outcome's: a
change on one side without the other fails here.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from core import policy_outcome

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "schemas" / "agent-interface" / "v0.1"
ROUTES = BASE / "agent-dependency-routes.schema.json"
EVIDENCE = BASE / "dependency-change-evidence.schema.json"
CONTRACT = ROOT / "schemas" / "evidence-contract" / "v2.4" / "schema.json"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _example(name: str) -> dict:
    return _load(BASE / "examples" / name)


# --- vocabularies (no jsonschema needed) ---------------------------------------------------


def test_relationships_and_coverage_are_the_evidence_contracts():
    contract = _load(CONTRACT)
    evidence = _load(EVIDENCE)
    dependency = evidence["properties"]["dependencies"]["items"]["properties"]
    assert dependency["relationships"]["items"]["enum"] == contract["$defs"]["relationship"]["enum"]
    files = evidence["properties"]["files"]["items"]["properties"]
    coverage = contract["properties"]["inspection_coverage"]["properties"]["status"]["enum"]
    assert files["inspection_coverage"]["enum"] == coverage


def test_the_trust_summary_is_the_evidence_contracts():
    contract = _load(CONTRACT)
    trust = next(
        option
        for option in contract["properties"]["trust_assurance"]["anyOf"]
        if option.get("type") == "object"
    )
    summary = trust["properties"]["summary"]
    ours = next(
        option
        for option in _load(EVIDENCE)["properties"]["dependencies"]["items"]["properties"][
            "trust_summary"
        ]["anyOf"]
        if option.get("type") == "object"
    )
    assert ours["required"] == summary["required"]


def test_the_policy_vocabulary_is_the_policy_outcome_modules():
    policy = next(
        option
        for option in _load(EVIDENCE)["properties"]["policy"]["anyOf"]
        if option.get("type") == "object"
    )
    assert tuple(policy["properties"]["outcome"]["enum"]) == (
        policy_outcome.PASS,
        policy_outcome.VIOLATION,
        policy_outcome.INSUFFICIENT,
    )
    reasons = policy["properties"]["not_established"]["items"]["properties"]["reason"]["enum"]
    assert set(reasons) == set(policy_outcome.REASONS)


def test_the_schemas_ship_with_the_package():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"agent-interface/*/*.schema.json"' in text


# --- validation (jsonschema) ---------------------------------------------------------------


@pytest.fixture(scope="module")
def validators():
    jsonschema = pytest.importorskip("jsonschema")
    referencing = pytest.importorskip("referencing")
    from referencing.jsonschema import DRAFT202012

    schemas = {path: _load(path) for path in (ROUTES, EVIDENCE)}
    for schema in schemas.values():
        jsonschema.Draft202012Validator.check_schema(schema)
    registry = referencing.Registry().with_resources(
        (schema["$id"], DRAFT202012.create_resource(schema)) for schema in schemas.values()
    )
    return {
        "routes": jsonschema.Draft202012Validator(schemas[ROUTES], registry=registry),
        "evidence": jsonschema.Draft202012Validator(schemas[EVIDENCE], registry=registry),
    }


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        ("routes", "agent-dependency-routes.json"),
        ("evidence", "dependency-change-evidence.json"),
        ("evidence", "dependency-change-evidence-standalone.json"),
    ],
)
def test_the_examples_validate(validators, kind, name):
    errors = list(validators[kind].iter_errors(_example(name)))
    assert errors == [], [e.message for e in errors]


def _set(doc, path, value):
    target = doc
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return doc


ROUTES_REFUSED = [
    (("version",), "1.0"),
    (("document",), "openpulse.dependency-change-evidence"),
    (("repository",), "https://github.com/example-org/example-app"),
    (("pull_request",), 0),
    (("base_commit",), "not-a-commit"),
    (("agents", 0, "route_status"), "confirmed"),  # SafeAI states authority, not what ran
    (("agents", 0, "routes"), ["npm:run"]),
    (("agents", 0, "routes"), ["manifest:../outside/package.json"]),
    (("agents", 0, "routes"), ["npm:install", "npm:install"]),
    (("changed_dependency_files", 0, "path"), "/etc/passwd"),
    (("changed_dependency_files", 0, "path"), "a/../../b"),
    (("changed_dependency_files", 0, "path"), "a\\b"),
    (("changed_dependency_files", 0, "head_sha256"), "NOTHEX"),
    (("safeai_manifest_digest",), "sha1:abc"),
    (("extra",), "an unknown field"),
]


@pytest.mark.parametrize(("path", "value"), ROUTES_REFUSED)
def test_a_malformed_routes_document_is_refused(validators, path, value):
    doc = _set(copy.deepcopy(_example("agent-dependency-routes.json")), path, value)
    assert list(validators["routes"].iter_errors(doc)), (path, value)


EVIDENCE_REFUSED = [
    (("files", 0, "agreement"), "probably"),
    (("dependencies", 0, "change"), "removed"),
    (("dependencies", 0, "relationships"), ["SAFE"]),
    (("dependencies", 0, "trust_summary"), {"CONFIRMED_MALICIOUS": 0}),
    (("dependencies", 0, "contract_hashes"), ["md5:abc"]),
    (("policy", "outcome"), "WARN"),
    (("policy", "not_established", 0, "reason"), "looked_fine"),
    (("attribution", "verified"), True),  # attribution is carried, never verified
]


@pytest.mark.parametrize(("path", "value"), EVIDENCE_REFUSED)
def test_a_malformed_evidence_document_is_refused(validators, path, value):
    doc = _set(copy.deepcopy(_example("dependency-change-evidence.json")), path, value)
    assert list(validators["evidence"].iter_errors(doc)), (path, value)


def test_routes_documents_are_never_evidence_documents(validators):
    assert list(validators["evidence"].iter_errors(_example("agent-dependency-routes.json")))
    assert list(validators["routes"].iter_errors(_example("dependency-change-evidence.json")))
