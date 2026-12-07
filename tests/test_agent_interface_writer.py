"""OpenPulse's dependency-change-evidence document (Phase 16 A3, step 3).

``build_change_evidence`` lists each added or changed dependency with its
verdicts, trust summary and contract hashes; says per file whether SafeAI's
routes document agrees; carries SafeAI's attribution only when the document
is accepted; and refuses a stale or foreign one. Every document built here is
validated against the published v0.1 schema where jsonschema is installed.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from core import agent_interface as ai
from core import policy_outcome as po

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "schemas" / "agent-interface" / "v0.1"
ROUTES_EXAMPLE = BASE / "examples" / "agent-dependency-routes.json"
SHA_LOCK = "4444444444444444444444444444444444444444444444444444444444444444"


def _dep(name, version, ecosystem="npm"):
    return {"kind": "package", "package": name, "version": version, "ecosystem": ecosystem}


def _contract(relationship="UNKNOWN", n=7, trust=True):
    doc = {
        "affected_dependency": {"relationship": relationship},
        "provenance": {"content_hash": "sha256:" + str(n) * 64},
    }
    if trust:
        doc["trust_assurance"] = {
            "checks": [],
            "summary": {
                "CONFIRMED_MALICIOUS": 0,
                "VERIFIED_FAILURE": 0,
                "SUSPICIOUS_INCONCLUSIVE": 0,
                "MISSING_EVIDENCE": 1,
                "VERIFIED_RELATIONSHIP": 2,
                "NOT_PERFORMED": 1,
            },
        }
    return doc


def _routes(**over):
    doc = json.loads(ROUTES_EXAMPLE.read_text(encoding="utf-8"))
    doc.update(over)
    return doc, "sha256:" + "6" * 64


LEFT_PAD = {
    "dep": _dep("left-pad", "1.3.0"),
    "file": "package-lock.json",
    "contracts": [_contract()],
}
LOCK = {
    "path": "package-lock.json",
    "head_sha256": SHA_LOCK,
    "changed": True,
    "inspection_coverage": "NOT_APPLICABLE",
}


@pytest.fixture(scope="module")
def schema():
    jsonschema = pytest.importorskip("jsonschema")
    referencing = pytest.importorskip("referencing")
    from referencing.jsonschema import DRAFT202012

    schemas = [
        json.loads((BASE / name).read_text(encoding="utf-8"))
        for name in (
            "agent-dependency-routes.schema.json",
            "dependency-change-evidence.schema.json",
        )
    ]
    registry = referencing.Registry().with_resources(
        (s["$id"], DRAFT202012.create_resource(s)) for s in schemas
    )
    validator = jsonschema.Draft202012Validator(schemas[1], registry=registry)

    def check(doc):
        errors = [e.message for e in validator.iter_errors(doc)]
        assert errors == [], errors
        return doc

    return check


# --- standalone: no routes document --------------------------------------------------------


def test_without_routes_or_base_everything_is_added_and_said_so(schema):
    doc = schema(ai.build_change_evidence(dependencies=[LEFT_PAD], files=[LOCK], base_keys=None))
    assert doc["document"] == "openpulse.dependency-change-evidence" and doc["version"] == "0.1"
    assert doc["routes_document_digest"] is None and doc["attribution"] is None
    assert doc["repository"] is None and doc["pull_request"] is None
    assert [f["agreement"] for f in doc["files"]] == ["not_compared"]
    [dep] = doc["dependencies"]
    assert (dep["label"], dep["change"], dep["file"]) == (
        "npm:left-pad==1.3.0",
        "added",
        "package-lock.json",
    )
    assert dep["relationships"] == ["UNKNOWN"]
    assert dep["contract_hashes"] == ["sha256:" + "7" * 64]
    assert dep["trust_summary"]["NOT_PERFORMED"] == 1
    assert {
        "field": "dependencies",
        "reason": "no base files were given, so every dependency is listed as added",
    } in doc["unknowns"]


def test_with_a_base_only_added_and_changed_dependencies_are_listed(schema):
    base = {("npm", "lodash", "4.17.21"), ("npm", "react", "18.2.0")}
    deps = [
        {"dep": _dep("lodash", "4.17.21"), "file": "package-lock.json", "contracts": [_contract()]},
        {"dep": _dep("react", "18.3.0"), "file": "package-lock.json", "contracts": [_contract()]},
        dict(LEFT_PAD),
    ]
    doc = schema(ai.build_change_evidence(dependencies=deps, files=[LOCK], base_keys=base))
    assert [(d["label"], d["change"]) for d in doc["dependencies"]] == [
        ("npm:react==18.3.0", "changed"),
        ("npm:left-pad==1.3.0", "added"),
    ]
    assert not any(u["field"] == "dependencies" for u in doc["unknowns"])


def test_no_trust_checks_is_null_never_a_clean_summary(schema):
    item = {
        "dep": _dep("x", "1.0.0"),
        "file": "package-lock.json",
        "contracts": [_contract(trust=False)],
    }
    doc = schema(ai.build_change_evidence(dependencies=[item], files=[LOCK], base_keys=None))
    assert doc["dependencies"][0]["trust_summary"] is None


def test_the_policy_outcome_is_carried(schema):
    policy = {
        "outcome": po.INSUFFICIENT,
        "insufficient": [
            po.item(po.CHECK_NOT_RUN, "npm:left-pad==1.3.0", condition="confirmed_malicious"),
            po.item(po.ENTRY_UNPINNED, "local-crate"),
        ],
    }
    doc = schema(
        ai.build_change_evidence(
            dependencies=[LEFT_PAD], files=[LOCK], base_keys=None, policy=policy
        )
    )
    assert doc["policy"]["outcome"] == "INSUFFICIENT_EVIDENCE"
    assert doc["policy"]["not_established"][0] == {
        "reason": "check_not_run",
        "dependency": "npm:left-pad==1.3.0",
        "condition": "confirmed_malicious",
    }


# --- with SafeAI's routes document ---------------------------------------------------------


def test_an_accepted_document_agrees_and_names_the_agent_whose_route_covers_the_file(schema):
    routes = _routes()
    routes[0]["agents"].append(
        {"agent_id": "pip-only-agent", "routes": ["pip:install"], "route_status": "observed"}
    )
    doc = schema(
        ai.build_change_evidence(
            dependencies=[LEFT_PAD], files=[LOCK], base_keys=set(), routes=routes, mismatches={}
        )
    )
    assert doc["routes_document_digest"] == "sha256:" + "6" * 64
    assert [f["agreement"] for f in doc["files"]] == ["match"]
    assert doc["attribution"]["agents_with_routes"] == ["claude-code:.claude/settings.json"]
    # The pull request context comes from the accepted document.
    assert (doc["repository"], doc["pull_request"]) == ("example-org/example-app", 123)


def test_a_change_safeai_did_not_list_and_one_openpulse_did_not_see_are_both_reported(schema):
    routes = _routes()
    routes[0]["changed_dependency_files"].append(
        {"path": "services/api/requirements.txt", "base_sha256": None, "head_sha256": "a" * 64}
    )
    other = dict(LOCK, path="web/package-lock.json")
    unchanged_listed = dict(LOCK, changed=False)
    doc = schema(
        ai.build_change_evidence(
            dependencies=[],
            files=[unchanged_listed, other],
            base_keys=set(),
            routes=routes,
            mismatches={},
        )
    )
    agreements = {f["path"]: f["agreement"] for f in doc["files"]}
    assert agreements == {
        "package-lock.json": "only_safeai",  # listed by SafeAI, unchanged for OpenPulse
        "web/package-lock.json": "only_openpulse",
        # Not an input to this run: OpenPulse did not look, so it did not "not find" it.
        "services/api/requirements.txt": "not_compared",
    }
    uninspected = [u for u in doc["unknowns"] if u["field"] == "files"]
    assert len(uninspected) == 1
    assert "services/api/requirements.txt" in uninspected[0]["reason"]


def test_only_safeai_means_compared_and_unchanged(schema):
    """only_safeai is kept for a file OpenPulse compared with its base and found unchanged."""
    doc = schema(
        ai.build_change_evidence(
            dependencies=[],
            files=[dict(LOCK, changed=False)],
            base_keys=set(),
            routes=_routes(),
            mismatches={},
        )
    )
    assert [f["agreement"] for f in doc["files"]] == ["only_safeai"]
    assert not [u for u in doc["unknowns"] if u["field"] == "files"]


def test_a_listed_manifest_attest_was_not_given_is_not_compared(schema):
    """SafeAI lists package.json next to the lockfile; attest read only the lockfile."""
    routes = _routes()
    routes[0]["changed_dependency_files"].append(
        {"path": "package.json", "base_sha256": "b" * 64, "head_sha256": "c" * 64}
    )
    doc = schema(
        ai.build_change_evidence(
            dependencies=[LEFT_PAD], files=[LOCK], base_keys=set(), routes=routes, mismatches={}
        )
    )
    agreements = {f["path"]: f["agreement"] for f in doc["files"]}
    assert agreements == {"package-lock.json": "match", "package.json": "not_compared"}
    package_json = next(f for f in doc["files"] if f["path"] == "package.json")
    assert package_json["head_sha256"] == "c" * 64
    assert doc["attribution"]["agents_with_routes"] == ["claude-code:.claude/settings.json"]


def test_the_uninspected_unknown_stays_within_the_schema_limit(schema):
    routes = _routes()
    routes[0]["changed_dependency_files"].extend(
        {"path": f"pkg{i:03d}/{'x' * 40}/requirements.txt", "base_sha256": None,
         "head_sha256": "a" * 64}
        for i in range(50)
    )  # fmt: skip
    doc = schema(
        ai.build_change_evidence(
            dependencies=[], files=[LOCK], base_keys=set(), routes=routes, mismatches={}
        )
    )
    reason = next(u["reason"] for u in doc["unknowns"] if u["field"] == "files")
    assert reason.startswith("50 file(s)") and len(reason) == 500


def test_a_stale_document_is_refused_and_attribution_dropped(schema):
    doc = schema(
        ai.build_change_evidence(
            dependencies=[LEFT_PAD],
            files=[LOCK],
            base_keys=set(),
            routes=_routes(),
            mismatches={"package-lock.json": "the routes document names other bytes"},
        )
    )
    assert doc["attribution"] is None
    assert [f["agreement"] for f in doc["files"]] == ["hash_mismatch"]
    assert doc["repository"] is None  # a refused document provides no context
    assert any(
        u["field"] == "attribution" and u["reason"].startswith("routes document refused")
        for u in doc["unknowns"]
    )
    # The evidence itself is unchanged by the refusal.
    assert [d["label"] for d in doc["dependencies"]] == ["npm:left-pad==1.3.0"]


@pytest.mark.parametrize(
    "context",
    [
        {"repository": "someone/else"},
        {"pull_request": 7},
        {"head_commit": "9" * 40},
    ],
)
def test_a_document_for_another_pull_request_is_refused(schema, context):
    doc = schema(
        ai.build_change_evidence(
            dependencies=[LEFT_PAD],
            files=[LOCK],
            base_keys=set(),
            routes=_routes(),
            mismatches={},
            context=context,
        )
    )
    assert doc["attribution"] is None
    assert any("another" in u["reason"] for u in doc["unknowns"] if u["field"] == "attribution")
    assert [f["agreement"] for f in doc["files"]] == ["not_compared"]


def test_the_routes_document_never_changes_which_dependencies_are_listed(schema):
    without = ai.build_change_evidence(dependencies=[LEFT_PAD], files=[LOCK], base_keys=set())
    routes = _routes(changed_dependency_files=[])
    with_routes = ai.build_change_evidence(
        dependencies=[LEFT_PAD], files=[LOCK], base_keys=set(), routes=routes, mismatches={}
    )
    assert schema(with_routes)["dependencies"] == schema(without)["dependencies"]


# --- which route covers which file ---------------------------------------------------------


@pytest.mark.parametrize(
    ("route", "path", "covers"),
    [
        ("npm:install", "package-lock.json", True),
        ("npm:install", "web/package.json", True),
        ("npm:publish", "package-lock.json", False),  # publishing changes no file here
        ("pip:install", "requirements-dev.txt", True),
        ("pip:install", "package-lock.json", False),
        ("poetry:install", "poetry.lock", True),
        ("twine:publish", "pyproject.toml", False),
        ("gem:install", "Gemfile.lock", False),  # an unknown manager covers nothing
        ("manifest:package-lock.json", "package-lock.json", True),
        ("manifest:package-lock.json", "web/package-lock.json", False),
    ],
)
def test_route_coverage(route, path, covers):
    assert ai.route_covers(route, path) is covers


def test_checkout_mismatches_lists_every_bad_file_without_raising(tmp_path):
    routes, _ = _routes()
    routes = copy.deepcopy(routes)
    routes["changed_dependency_files"].append(
        {"path": "gone.lock", "base_sha256": None, "head_sha256": None}
    )
    (tmp_path / "package-lock.json").write_bytes(b"other bytes")
    (tmp_path / "gone.lock").write_bytes(b"still here")
    found = ai.checkout_mismatches(routes, tmp_path)
    assert set(found) == {"package-lock.json", "gone.lock"}
    with pytest.raises(ai.RoutesError):
        ai.verify_checkout(routes, tmp_path)


def test_real_evidence_contracts_fit_the_document(schema, tmp_path):
    """The fields read here are the ones attest actually writes."""
    from click.testing import CliRunner

    from cli.main import cli

    out = tmp_path / "c.jsonl"
    args = [
        "attest", "--lockfile", str(ROOT / "data/fixtures/lockfiles/package-lock.json"),
        "--event", str(ROOT / "data/fixtures/django-eol/event.json"), "--replay",
        "--output", str(out),
    ]  # fmt: skip
    assert CliRunner().invoke(cli, args).exit_code == 0
    contracts = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert contracts
    item = {"dep": _dep("lodash", "4.17.21"), "file": "package-lock.json", "contracts": contracts}
    doc = schema(ai.build_change_evidence(dependencies=[item], files=[LOCK], base_keys=None))
    [dep] = doc["dependencies"]
    assert dep["contract_hashes"] == [c["provenance"]["content_hash"] for c in contracts]
    assert dep["relationships"] == [c["affected_dependency"]["relationship"] for c in contracts]
