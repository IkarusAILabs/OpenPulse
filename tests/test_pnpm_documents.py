"""A pnpm lockfile can hold two documents: pnpm's own packages, then the project's.

Version 13.0 writes the project's as JSON with trailing commas.
"""

import json

import pytest

from core.lockfile_reader import lockfile_digests, read_lockfile, read_lockfile_members

PNPM_ITSELF = """---
lockfileVersion: '9.0'
importers:
  .:
    configDependencies: {}
    packageManagerDependencies:
      pnpm:
        specifier: 12.30.1
        version: 12.30.1
packages:
  pnpm@12.30.1:
    resolution: {integrity: sha512-AAAA}
snapshots:
  pnpm@12.30.1: {}
"""
PROJECT = """---
lockfileVersion: '9.0'
importers:
  .:
    dependencies:
      minimist:
        specifier: 1.2.5
        version: 1.2.5
      shared:
        specifier: workspace:*
        version: link:packages/shared
packages:
  minimist@1.2.5:
    resolution: {integrity: sha512-BBBB}
snapshots:
  minimist@1.2.5: {}
"""


def _write(tmp_path, text):
    path = tmp_path / "pnpm-lock.yaml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def _names(deps):
    return [(d["package"], d["version"]) for d in deps]


def test_both_documents_are_read(tmp_path):
    path = _write(tmp_path, PNPM_ITSELF + PROJECT)
    deps, skipped, fmt = read_lockfile(path)
    assert (_names(deps), fmt) == ([("pnpm", "12.30.1"), ("minimist", "1.2.5")], "pnpm")
    assert skipped == ["`.:shared`: workspace link has no npm identity"]
    assert lockfile_digests(path) == {
        ("npm", "pnpm", "12.30.1"): {"integrity": ["sha512-AAAA"]},
        ("npm", "minimist", "1.2.5"): {"integrity": ["sha512-BBBB"]},
    }


def test_a_package_in_both_documents_is_listed_once(tmp_path):
    deps, _, _ = read_lockfile(_write(tmp_path, PROJECT + PROJECT))
    assert _names(deps) == [("minimist", "1.2.5")]


def test_an_empty_document_is_ignored(tmp_path):
    deps, _, _ = read_lockfile(_write(tmp_path, PROJECT + "---\n"))
    assert _names(deps) == [("minimist", "1.2.5")]


@pytest.mark.parametrize(
    "second",
    [
        PROJECT.replace("'9.0'", "'10.0'"),
        "---\nnote: not a lockfile\n",
        "---\n- a list\n",
    ],
)
def test_one_unsupported_document_refuses_the_file(tmp_path, second):
    with pytest.raises(ValueError, match="supported lockfileVersion"):
        read_lockfile(_write(tmp_path, PNPM_ITSELF + second))


# The shape of vitejs/vite's lockfile (29 December 2026) and of pnpm's own
# definition of the format (pnpm/crates/lockfile/src/next_format).
PROJECT_13 = """---
{
\t"lockfileVersion": "13.0",

\t"settings": {
\t\t"overrides": {"a,}": "b,]",},
\t},

\t"projects": {
\t\t".": {
\t\t\t"dependencies": {
\t\t\t\t"minimist": {"specifier": "^1.2.5", "version": "1.2.5",},
\t\t\t\t"shared": "workspace:*",
\t\t\t\t"marked": {"specifier": "workspace:*", "injected": true,},
\t\t\t},
\t\t},
\t\t"packages/shared": {},
\t},

\t"packages": {
\t\t"minimist@1.2.5": {
\t\t\t"integrity": "sha512-BBBB",
\t\t\t"engines": {"node": ">=6"},
\t\t},
\t\t"@scope/patched@2.0.0(patch_hash=abc)": {"integrity": "sha512-CCCC",},
\t},
}
"""


def _json_13(packages, **extra):
    return json.dumps(
        {"lockfileVersion": "13.0", "projects": {".": {}}, "packages": packages, **extra}
    )


def _edited(old, new):
    assert old in PROJECT_13
    return PROJECT_13.replace(old, new)


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_version_13_is_read_after_a_yaml_document(tmp_path, newline):
    path = _write(tmp_path, "")
    text = (PNPM_ITSELF + PROJECT_13).replace("\n", newline)
    (tmp_path / "pnpm-lock.yaml").write_bytes(text.encode())
    deps, skipped, fmt, members = read_lockfile_members(path)
    assert fmt == "pnpm"
    assert _names(deps) == [("pnpm", "12.30.1"), ("minimist", "1.2.5"), ("@scope/patched", "2.0.0")]
    assert skipped == [
        "`.:shared`: workspace link has no npm identity",
        "`.:marked`: workspace link has no npm identity",
    ]
    assert members == [".", ".", "packages/shared"]
    assert lockfile_digests(path) == {
        ("npm", "pnpm", "12.30.1"): {"integrity": ["sha512-AAAA"]},
        ("npm", "minimist", "1.2.5"): {"integrity": ["sha512-BBBB"]},
        ("npm", "@scope/patched", "2.0.0"): {"integrity": ["sha512-CCCC"]},
    }


@pytest.mark.parametrize(
    "text",
    [
        PROJECT_13.removeprefix("---\n"),
        "\ufeff" + PROJECT_13,
        _json_13({"minimist@1.2.5": {"integrity": "sha512-BBBB"}}),
        "lockfileVersion: '13.0'\npackages:\n  minimist@1.2.5: {integrity: sha512-BBBB}\n",
    ],
    ids=["no-marker", "bom", "strict-json", "yaml"],
)
def test_version_13_is_read_however_it_is_written(tmp_path, text):
    path = _write(tmp_path, text)
    deps, _, fmt = read_lockfile(path)
    assert fmt == "pnpm"
    assert ("minimist", "1.2.5") in _names(deps)
    assert lockfile_digests(path)[("npm", "minimist", "1.2.5")] == {"integrity": ["sha512-BBBB"]}


@pytest.mark.parametrize(
    ("key", "entry"),
    [
        ("local@file:packages/local", {}),
        ("work-pkg@work:1.0.0", {"integrity": "sha512-A"}),
        ("node@tool:22.0.0", {"resolution": {"type": "variations", "variants": []}}),
        ("rg@crate:1.0.0", {"integrity": "sha512-A"}),
        ("pkg@1.0.0", {"resolution": {"type": "git", "repo": "r", "commit": "c"}}),
        (
            "pkg@1.0.0",
            {"integrity": "sha512-A", "resolution": {"tarball": "https://npm.corp.example/p.tgz"}},
        ),
        ("pkg@1.0.0", {"integrity": "sha512-A", "resolution": "odd"}),
    ],
)
def test_version_13_packages_without_a_public_npm_identity_are_skipped(tmp_path, key, entry):
    path = _write(tmp_path, _json_13({key: entry}))
    deps, skipped, _ = read_lockfile(path)
    assert deps == []
    assert len(skipped) == 1 and skipped[0].startswith(f"`{key}`: ")
    assert lockfile_digests(path) == {}


def test_a_version_13_public_tarball_keeps_the_integrity_beside_it(tmp_path):
    tarball = {"tarball": "https://registry.npmjs.org/pkg/-/pkg-1.0.0.tgz"}
    entry = {"integrity": "sha512-A", "resolution": tarball}
    path = _write(tmp_path, _json_13({"pkg@1.0.0": entry}))
    assert lockfile_digests(path) == {("npm", "pkg", "1.0.0"): {"integrity": ["sha512-A"]}}


def test_a_version_13_package_without_integrity_is_still_a_dependency(tmp_path):
    path = _write(tmp_path, _json_13({"pkg@1.0.0": {}}))
    assert _names(read_lockfile(path)[0]) == [("pkg", "1.0.0")]
    assert lockfile_digests(path) == {}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (_edited('"13.0"', '"13.1"'), "supported lockfileVersion"),
        (_edited('"packages": {', '"packages": {"broken"'), "invalid pnpm lockfile JSON"),
        (_edited('\t"packages": {', '\t"packages": {},\n\t"packages": {'), "repeats a key"),
        (
            _edited('"sha512-BBBB",', '"sha512-BBBB", "resolution": {"integrity": "sha512-X"},'),
            "two different integrity values",
        ),
    ],
    ids=["version", "syntax", "repeated-key", "two-integrities"],
)
def test_a_version_13_file_that_cannot_be_trusted_is_refused(tmp_path, text, message):
    path = _write(tmp_path, text)
    with pytest.raises(ValueError, match=message):
        read_lockfile(path)
    assert lockfile_digests(path) == {}


def test_a_version_13_file_that_nests_too_deeply_is_refused(tmp_path):
    path = _write(tmp_path, '{"lockfileVersion": "13.0", "packages": ' + "[" * 100_000)
    for read in (read_lockfile, lockfile_digests):
        with pytest.raises(ValueError, match="nests too deeply"):
            read(path)


def test_fields_of_another_format_do_not_hide_version_13_digests(tmp_path):
    """pnpm ignores unknown fields, so they must not send the file to another reader."""
    packages = {"minimist@1.2.5": {"integrity": "sha512-BBBB"}}
    path = _write(
        tmp_path,
        _json_13(packages, _meta={"pipfile-spec": 6}, default={}, develop={}, workspaces={}),
    )
    assert read_lockfile(path)[2] == "pnpm"
    assert lockfile_digests(path) == {("npm", "minimist", "1.2.5"): {"integrity": ["sha512-BBBB"]}}
