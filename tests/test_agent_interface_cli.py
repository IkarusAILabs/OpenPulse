"""attest --change-evidence and --agent-routes, and the Action (Phase 16 A3, step 4).

The evidence document lists what the pull request added or changed, labelled
with SafeAI's routes when the routes document is accepted. A malformed routes
document stops the run; a stale or foreign one is recorded as refused. No exit
code changes.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from cli.main import cli

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "schemas" / "agent-interface" / "v0.1"
LOCK = ROOT / "data" / "fixtures" / "lockfiles" / "package-lock.json"
EVENT = str(ROOT / "data" / "fixtures" / "django-eol" / "event.json")
HEAD = "2" * 40


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A checkout whose lockfile adds left-pad to the base copy."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "base").mkdir()
    shutil.copy(LOCK, tmp_path / "base" / "package-lock.json")
    doc = json.loads(LOCK.read_text(encoding="utf-8"))
    doc["packages"]["node_modules/left-pad"] = {
        "version": "1.3.0",
        "resolved": "https://registry.npmjs.org/left-pad/-/left-pad-1.3.0.tgz",
        "integrity": "sha512-" + "A" * 86 + "==",
    }
    (tmp_path / "package-lock.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return tmp_path


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _routes(repo: Path, **over) -> str:
    doc = json.loads((BASE / "examples" / "agent-dependency-routes.json").read_text("utf-8"))
    doc["head_commit"] = HEAD
    doc["changed_dependency_files"] = [
        {
            "path": "package-lock.json",
            "base_sha256": _sha(repo / "base" / "package-lock.json"),
            "head_sha256": _sha(repo / "package-lock.json"),
        }
    ]
    doc.update(over)
    path = repo / "routes.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return str(path)


def _attest(*extra):
    args = [
        "attest", "--lockfile", "package-lock.json", "--event", EVENT, "--replay",
        "--output", "c.jsonl", "--change-evidence", "ev.json", *extra,
    ]  # fmt: skip
    return CliRunner().invoke(cli, args)


def _evidence(repo: Path) -> dict:
    return json.loads((repo / "ev.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def schema():
    jsonschema = pytest.importorskip("jsonschema")
    referencing = pytest.importorskip("referencing")
    from referencing.jsonschema import DRAFT202012

    schemas = [
        json.loads((BASE / n).read_text(encoding="utf-8"))
        for n in ("agent-dependency-routes.schema.json", "dependency-change-evidence.schema.json")
    ]
    registry = referencing.Registry().with_resources(
        (s["$id"], DRAFT202012.create_resource(s)) for s in schemas
    )
    validator = jsonschema.Draft202012Validator(schemas[1], registry=registry)

    def check(doc):
        assert [e.message for e in validator.iter_errors(doc)] == []
        return doc

    return check


def test_against_the_base_only_the_added_dependency_is_listed(repo, schema):
    result = _attest("--base-lockfile", "base/package-lock.json")
    assert result.exit_code == 0, result.output
    doc = schema(_evidence(repo))
    assert [(d["label"], d["change"]) for d in doc["dependencies"]] == [
        ("npm:left-pad==1.3.0", "added")
    ]
    [lock] = doc["files"]
    assert lock["path"] == "package-lock.json" and lock["agreement"] == "not_compared"
    assert lock["head_sha256"] == _sha(repo / "package-lock.json")
    contracts = [json.loads(line) for line in (repo / "c.jsonl").read_text().splitlines()]
    left_pad = [c for c in contracts if "left-pad" in c["affected_dependency"]["label"]]
    assert doc["dependencies"][0]["contract_hashes"] == [
        c["provenance"]["content_hash"] for c in left_pad
    ]


def test_without_a_base_every_dependency_is_added_and_said_so(repo, schema):
    assert _attest().exit_code == 0
    doc = schema(_evidence(repo))
    assert all(d["change"] == "added" for d in doc["dependencies"])
    assert any(u["field"] == "dependencies" for u in doc["unknowns"])


def test_an_accepted_routes_document_agrees_and_names_the_agent(repo, schema):
    result = _attest(
        "--base-lockfile", "base/package-lock.json",
        "--agent-routes", _routes(repo),
        "--repository", "example-org/example-app", "--pull-request", "123",
        "--head-commit", HEAD,
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    doc = schema(_evidence(repo))
    assert doc["files"][0]["agreement"] == "match"
    assert doc["attribution"]["agents_with_routes"] == ["claude-code:.claude/settings.json"]
    assert doc["routes_document_digest"] == "sha256:" + _sha(repo / "routes.json")
    assert "1 agent(s) with routes" in result.output


def test_a_stale_routes_document_is_recorded_as_refused(repo, schema):
    routes = _routes(repo)
    (repo / "package-lock.json").write_text("{}", encoding="utf-8")  # changed after SafeAI
    shutil.copy(LOCK, repo / "package-lock.json")
    result = _attest("--agent-routes", routes)
    assert result.exit_code == 0, result.output
    assert "agent routes: refused, package-lock.json" in result.output
    doc = schema(_evidence(repo))
    assert doc["attribution"] is None
    assert doc["files"][0]["agreement"] == "hash_mismatch"


def test_a_routes_document_for_another_pull_request_is_refused(repo, schema):
    result = _attest("--agent-routes", _routes(repo), "--pull-request", "7")
    assert result.exit_code == 0, result.output
    doc = schema(_evidence(repo))
    assert doc["attribution"] is None and doc["pull_request"] == 7


def test_a_malformed_routes_document_stops_the_run_before_any_output(repo):
    bad = repo / "routes.json"
    bad.write_text(json.dumps({"document": "safeai.agent-dependency-routes", "version": "9"}))
    result = _attest("--agent-routes", str(bad))
    assert result.exit_code != 0
    assert "version '9' is not supported" in result.output
    assert not (repo / "ev.json").exists() and not (repo / "c.jsonl").exists()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--agent-routes", "routes.json"], "are for --change-evidence"),
        (["--pull-request", "3"], "are for --change-evidence"),
    ],
)
def test_the_context_options_need_change_evidence(repo, args, message):
    base = ["attest", "--lockfile", "package-lock.json", "--event", EVENT, "--replay"]
    result = CliRunner().invoke(cli, [*base, *args])
    assert result.exit_code == 2 and message in result.output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--repository", "https://github.com/o/r"], "OWNER/NAME"),
        (["--head-commit", "abc"], "full lower-case commit SHA"),
        (["--pull-request", "0"], "--pull-request"),
    ],
)
def test_bad_context_is_a_usage_error(repo, args, message):
    result = _attest(*args)
    assert result.exit_code == 2 and message in result.output


def test_the_evidence_never_changes_the_exit_code(repo, monkeypatch):
    plain = CliRunner().invoke(
        cli, ["attest", "--lockfile", "package-lock.json", "--event", EVENT, "--replay",
              "--fail-on", "affected", "--output", "c.jsonl"],
    )  # fmt: skip
    with_evidence = _attest("--fail-on", "affected", "--agent-routes", _routes(repo))
    assert plain.exit_code == with_evidence.exit_code


# --- the Action ------------------------------------------------------------------------------


def test_the_action_passes_routes_and_context_by_env_only():
    action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    assert action["inputs"]["change-evidence"]["default"] == "off"
    assert action["inputs"]["agent-routes"]["default"] == ""
    assert action["outputs"]["change-evidence-file"]["value"] == (
        "${{ steps.run.outputs.change-evidence-file }}"
    )
    run = next(s for s in action["runs"]["steps"] if s.get("id") == "run")
    assert run["env"]["IN_AGENT_ROUTES"] == "${{ inputs.agent-routes }}"
    assert run["env"]["PR_NUMBER"] == "${{ github.event.pull_request.number }}"
    script = run["run"]
    assert "inputs.agent-routes" not in script and "pull_request.number" not in script
    assert '--agent-routes "$IN_AGENT_ROUTES"' in script
    assert 'echo "change-evidence-file=$evidence_file"' in script
