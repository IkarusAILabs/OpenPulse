"""``bun.lock`` is JSON with trailing commas; only registry packages are pins."""

import json
import re

import pytest

from core import github_reader
from core.lockfile_reader import lockfile_digests, read_lockfile

LOCK = """{
  "lockfileVersion": 1,
  "configVersion": 1,
  "workspaces": {
    "": { "name": "app", "dependencies": { "minimist": "1.2.5", }, },
  },
  "packages": {
    "minimist": ["minimist@1.2.5", "", {}, "sha512-AAAA"],

    "@scope/pkg": ["@scope/pkg@2.0.0-rc.1", "", { "bin": { "a": "x,}", }, }, "sha512-BBBB"],

    "renamed": ["left-pad@1.3.0", "https://registry.npmjs.org/left-pad", {}, "sha512-CCCC"],

    "parent/minimist": ["minimist@1.2.8", "", {}, "sha512-DDDD"],

    "other/minimist": ["minimist@1.2.5", "", {}, "sha512-AAAA"],

    "nodigest": ["nodigest@1.0.0", "", {}],

    "member": ["member@workspace:packages/member"],

    "linked": ["linked@link:../linked", {}],

    "fromgit": ["fromgit@github:owner/repo#abc1234", {}, "owner-repo-abc1234"],

    "tarball": ["tarball@https://example.com/t-1.0.0.tgz", {}],

    "private": ["private@1.0.0", "https://npm.example.com/", {}, "sha512-EEEE"],

    "broken": "broken@1.0.0",
  }
}
"""
PINS = [
    ("minimist", "1.2.5"),
    ("@scope/pkg", "2.0.0-rc.1"),
    ("left-pad", "1.3.0"),
    ("minimist", "1.2.8"),
    ("nodigest", "1.0.0"),
]


def _write(tmp_path, text):
    path = tmp_path / "bun.lock"
    path.write_text(text, encoding="utf-8")
    return str(path)


def _without_trailing_commas(text):
    plain = re.sub(r",(\s*[}\]])", r"\1", text.replace('"x,}"', '"x"'))
    json.loads(plain)
    return plain


@pytest.mark.parametrize("text", [LOCK, _without_trailing_commas(LOCK)])
def test_registry_packages_are_read_and_the_rest_is_skipped(tmp_path, text):
    deps, skipped, fmt = read_lockfile(_write(tmp_path, text))
    assert fmt == "bun"
    assert [(d["package"], d["version"]) for d in deps] == PINS
    assert {d["ecosystem"] for d in deps} == {"npm"}
    assert [s.split("`")[1] for s in skipped] == [
        "member",
        "linked",
        "fromgit",
        "tarball",
        "private",
        "broken",
    ]
    assert "not from the public npm registry" in skipped[4]


@pytest.mark.parametrize("text", [LOCK, _without_trailing_commas(LOCK)])
def test_digests(tmp_path, text):
    digests = lockfile_digests(_write(tmp_path, text))
    assert digests[("npm", "minimist", "1.2.5")] == {"integrity": ["sha512-AAAA"]}
    assert digests[("npm", "left-pad", "1.3.0")] == {"integrity": ["sha512-CCCC"]}
    assert ("npm", "nodigest", "1.0.0") not in digests
    assert ("npm", "private", "1.0.0") not in digests


def test_a_comma_inside_a_string_is_kept(tmp_path):
    text = LOCK.replace("sha512-AAAA", r"sha512-A\",}")
    assert lockfile_digests(_write(tmp_path, text))[("npm", "minimist", "1.2.5")] == {
        "integrity": ['sha512-A",}']
    }


@pytest.mark.parametrize(
    "old, new, message",
    [
        ('"lockfileVersion": 1', '"lockfileVersion": 2', "supported lockfileVersion"),
        ('"packages": {', '"packages": [], "x": {', "`packages` must be a mapping"),
        ('"lockfileVersion": 1,', '"lockfileVersion": 1', "neither npm JSON nor valid TOML"),
    ],
)
def test_an_unsupported_or_broken_file_is_refused(tmp_path, old, new, message):
    with pytest.raises(ValueError, match=message):
        read_lockfile(_write(tmp_path, LOCK.replace(old, new, 1)))


def test_an_npm_lockfile_is_still_npm(tmp_path):
    lock = {
        "lockfileVersion": 3,
        "packages": {"": {"workspaces": ["a"]}, "node_modules/a": {"version": "1.0.0"}},
    }
    assert read_lockfile(_write(tmp_path, json.dumps(lock)))[2] == "npm"


def test_an_unterminated_string_does_not_take_quadratic_time(tmp_path):
    # Half a million escaped quotes: seconds when linear, hours when not.
    with pytest.raises(ValueError):
        read_lockfile(_write(tmp_path, '{"a": "' + '\\"' * 500_000))


@pytest.mark.parametrize(
    "paths, coverage",
    [
        (["bun.lock"], github_reader.COVERAGE_COMPLETE),
        (["package.json", "bun.lock"], github_reader.COVERAGE_COMPLETE),
        (["package.json", "bun.lock", "packages/a/package.json"], github_reader.COVERAGE_PARTIAL),
    ],
)
def test_a_repository_with_bun_lock_is_inspected(monkeypatch, paths, coverage):
    lock = '{"lockfileVersion": 1, "workspaces": {}, "packages": {"a": ["a@1.0.0", "", {}, "s"],},}'
    tree = [{"type": "blob", "path": p, "size": 9, "sha": p} for p in paths]
    monkeypatch.setattr(
        github_reader, "_get_repo_revision", lambda repo, token, timeout: ("main", "c" * 40)
    )
    monkeypatch.setattr(github_reader, "_get_repo_tree", lambda *a, **k: tree)
    monkeypatch.setattr(
        github_reader, "_get_blob_content", lambda repo, sha, token, timeout=30.0: (lock, None)
    )
    inspection = github_reader.inspect_github_repo("owner/repo")
    assert inspection.coverage == coverage
    assert [(d["package"], d["version"]) for d in inspection.dependencies] == [("a", "1.0.0")]
