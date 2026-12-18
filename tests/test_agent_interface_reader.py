"""The strict reader for SafeAI's routes document (Phase 16 A3, step 2).

The document is untrusted: SafeAI builds it from configuration a pull
request can change. The reader validates it without jsonschema (not a
runtime dependency), refuses unknown versions, and refuses a document whose
files are not the checkout's. Where jsonschema is installed, a parity test
holds the reader to the published v0.1 schema: across mutations of the
example, the reader accepts exactly what the schema accepts.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path

import pytest

from core import agent_interface as ai

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "schemas" / "agent-interface" / "v0.1"
EXAMPLE = BASE / "examples" / "agent-dependency-routes.json"


def _doc() -> dict:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def _raw(doc) -> bytes:
    return json.dumps(doc).encode("utf-8")


def _refused(doc) -> bool:
    try:
        ai.validate_routes(doc)
    except ai.RoutesError:
        return True
    return False


# --- reading -------------------------------------------------------------------------------


def test_the_example_is_read_with_the_digest_of_its_bytes():
    doc, digest = ai.load_routes(EXAMPLE)
    assert doc["agents"][0]["routes"] == ["npm:install", "manifest:package-lock.json"]
    assert digest == "sha256:" + hashlib.sha256(EXAMPLE.read_bytes()).hexdigest()


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"\xff\xfe", "not UTF-8"),
        (b"{not json", "not JSON"),
        (b'{"document": "a", "document": "b"}', "duplicate key"),
        (b'{"pull_request": NaN}', "not JSON"),
        (b"[]", "not an object"),
    ],
)
def test_bytes_that_are_not_a_document_are_refused(raw, message):
    with pytest.raises(ai.RoutesError, match=message):
        ai.parse_routes(raw)


def test_an_oversized_document_is_refused_before_parsing(tmp_path):
    big = tmp_path / "routes.json"
    big.write_bytes(b" " * (ai.MAX_BYTES + 1))
    with pytest.raises(ai.RoutesError, match="limit"):
        ai.load_routes(big)


def test_a_missing_file_is_refused(tmp_path):
    with pytest.raises(ai.RoutesError, match="cannot read"):
        ai.load_routes(tmp_path / "absent.json")


def test_an_unknown_version_is_refused_by_name():
    doc = dict(_doc(), version="0.2")
    with pytest.raises(ai.RoutesError, match="'0.2' is not supported; this OpenPulse reads 0.1"):
        ai.parse_routes(_raw(doc))


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("document",), "openpulse.dependency-change-evidence"),
        (("pull_request",), True),  # a JSON boolean is not an integer
        (("agents", 0, "route_status"), "confirmed"),
        (("agents", 0, "routes"), ["manifest:../outside/package.json"]),
        (("agents", 0, "routes"), ["npm:install", "npm:install"]),
        (("agents", 0, "agent_id"), "bad\nid"),
        (("changed_dependency_files", 0, "path"), "a/../../b"),
        (("changed_dependency_files", 0, "path"), "C:\\temp\\x"),
        (("changed_dependency_files", 0, "head_sha256"), "A" * 64),  # upper-case hex
        (("safeai_manifest_digest",), "sha256:" + "0" * 63),
    ],
)
def test_malformed_fields_are_refused(path, value):
    doc = _doc()
    target = doc
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    assert _refused(doc)


# --- bound to the checkout -----------------------------------------------------------------


def _checkout(tmp_path, content=b'{"lockfileVersion": 3}'):
    (tmp_path / "package-lock.json").write_bytes(content)
    doc = _doc()
    doc["changed_dependency_files"][0]["head_sha256"] = hashlib.sha256(content).hexdigest()
    return doc


def test_a_document_naming_the_checkouts_bytes_is_accepted(tmp_path):
    ai.verify_checkout(_checkout(tmp_path), tmp_path)


def test_a_stale_document_is_refused(tmp_path):
    doc = _checkout(tmp_path)
    (tmp_path / "package-lock.json").write_bytes(b"changed after SafeAI ran")
    with pytest.raises(ai.RoutesError, match="stale or foreign"):
        ai.verify_checkout(doc, tmp_path)


def test_a_listed_file_that_is_missing_is_refused(tmp_path):
    doc = _checkout(tmp_path)
    (tmp_path / "package-lock.json").unlink()
    with pytest.raises(ai.RoutesError, match="not in the checkout"):
        ai.verify_checkout(doc, tmp_path)


def test_a_file_listed_as_deleted_must_be_gone(tmp_path):
    doc = _checkout(tmp_path)
    doc["changed_dependency_files"][0]["head_sha256"] = None
    with pytest.raises(ai.RoutesError, match="listed as deleted"):
        ai.verify_checkout(doc, tmp_path)
    (tmp_path / "package-lock.json").unlink()
    ai.verify_checkout(doc, tmp_path)


def test_a_symlink_out_of_the_checkout_is_refused_not_read(tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_bytes(b"secret")
    repo = tmp_path / "repo"
    repo.mkdir()
    try:
        os.symlink(outside, repo / "package-lock.json")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available here")
    doc = _doc()
    doc["changed_dependency_files"][0]["head_sha256"] = hashlib.sha256(b"secret").hexdigest()
    with pytest.raises(ai.RoutesError, match="outside the checkout"):
        ai.verify_checkout(doc, repo)


# --- parity with the published schema ------------------------------------------------------

BAD_VALUES = [
    None,
    True,
    0,
    -1,
    1.5,
    "",
    "x" * 600,
    [],
    {},
    "../x",
    "/abs",
    "a\\b",
    "\x01",
    "observed",
    "npm:install",
    "sha256:" + "a" * 64,
    "a" * 64,
    "a" * 40,
    "owner/name",
]


def _leaves(value, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _leaves(child, (*path, key))
        yield path
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from _leaves(child, (*path, i))
        yield path
    else:
        yield path


def _mutations():
    doc = _doc()
    for path in _leaves(doc):
        if not path:
            continue
        for bad in BAD_VALUES:
            mutated = copy.deepcopy(doc)
            target = mutated
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = bad
            yield mutated
        parent = copy.deepcopy(doc)
        target = parent
        for key in path[:-1]:
            target = target[key]
        if isinstance(target, dict):
            del target[path[-1]]
            yield parent
            extra = copy.deepcopy(doc)
            target = extra
            for key in path[:-1]:
                target = target[key]
            target["unexpected"] = 1
            yield extra


@pytest.fixture(scope="module")
def schema_validator():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((BASE / "agent-dependency-routes.schema.json").read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema)


def test_the_reader_accepts_exactly_what_the_schema_accepts(schema_validator):
    checked = disagreements = 0
    examples = []
    for doc in _mutations():
        checked += 1
        schema_ok = not list(schema_validator.iter_errors(doc))
        reader_ok = not _refused(doc)
        if schema_ok != reader_ok:
            disagreements += 1
            examples.append((schema_ok, reader_ok, json.dumps(doc)[:200]))
    assert checked > 400
    assert disagreements == 0, examples[:5]
