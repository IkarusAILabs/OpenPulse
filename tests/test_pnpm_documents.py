"""A pnpm lockfile can hold two documents: pnpm's own packages, then the project's."""

import pytest

from core.lockfile_reader import lockfile_digests, read_lockfile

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


@pytest.mark.parametrize("second", [
    PROJECT.replace("'9.0'", "'10.0'"),
    "---\nnote: not a lockfile\n",
    "---\n- a list\n",
])
def test_one_unsupported_document_refuses_the_file(tmp_path, second):
    with pytest.raises(ValueError, match="supported lockfileVersion"):
        read_lockfile(_write(tmp_path, PNPM_ITSELF + second))
