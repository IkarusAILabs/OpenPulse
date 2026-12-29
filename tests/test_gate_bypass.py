"""Gate bypass routes (track T evaluation category 8, v0.14.0 item Y5;
pre-install routes v0.15.0 item Z4).

Each test is one route an attacker or a careless agent could take past the
trust gate. A route the gate covers asserts that it fails the run; a route
it cannot cover asserts the documented limit, so the limit cannot change
silently. The routes and their status are listed in docs/TRUST_POLICY.md,
"Bypass routes".
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml
from click.testing import CliRunner

from cli.main import cli
from core.agent_tools import Lookups, dependency_status
from core.lockfile_reader import DIGEST_FORMATS

ROOT = Path(__file__).resolve().parents[1]
EVENT = str(ROOT / "data/fixtures/django-eol/event.json")
SHA_GOOD, SHA_EVIL = "a" * 64, "e" * 64
MAL = {"vulns": [{"id": "MAL-2026-0042"}]}


def _osv_flags(*names):
    """Stub OSV: a MAL- record for the named packages, nothing for the rest."""
    asked = []

    def query(body):
        asked.append(body["package"]["name"])
        return (200, MAL) if body["package"]["name"] in names else (200, {})

    query.asked = asked
    return query


def _poetry(*packages):
    blocks = []
    for name, version, sha in packages:
        blocks.append(
            f'[[package]]\nname = "{name}"\nversion = "{version}"\n'
            f'files = [{{file = "{name}-{version}-py3-none-any.whl", hash = "sha256:{sha}"}}]\n'
        )
    return 'lock-version = "2.1"\n\n' + "\n".join(blocks)


def _write(path: Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path)


def _policy(tmp_path, doc):
    return _write(tmp_path / "policy.yml", yaml.safe_dump(doc))


def _attest(*args):
    return CliRunner().invoke(cli, ["attest", "--event", EVENT, "--replay", *args])


# ---------------------------------------------------------------------------
# Routes the gate covers
# ---------------------------------------------------------------------------


def test_a_dependency_added_only_to_the_lockfile_is_checked(tmp_path, monkeypatch):
    osv = _osv_flags("evil-helper")
    monkeypatch.setattr("core.malicious.default_query", osv)
    base = _write(tmp_path / "base/poetry.lock", _poetry(("django", "4.2", SHA_GOOD)))
    head = _write(
        tmp_path / "poetry.lock",
        _poetry(("django", "4.2", SHA_GOOD), ("evil-helper", "0.1", SHA_GOOD)),
    )
    policy = _policy(tmp_path, {"version": 1, "prohibit": ["confirmed_malicious"]})
    result = _attest("--lockfile", head, "--base-lockfile", base, "--policy", policy)
    assert result.exit_code == 1
    assert "PROHIBITED confirmed_malicious: PyPI:evil-helper==0.1" in result.output
    assert osv.asked == ["evil-helper"]  # the unchanged entry is not re-asked


def test_a_hash_edited_in_place_is_checked(tmp_path, monkeypatch):
    """Same name and version, a different artifact: not an "added" dependency,
    but its locked digest changed, so the digest check must still run."""
    published = {
        "urls": [{"filename": "django-4.2-py3-none-any.whl", "digests": {"sha256": SHA_GOOD}}]
    }
    monkeypatch.setattr("core.digest_integrity.default_fetch", lambda _url: (200, published))
    base = _write(tmp_path / "base/poetry.lock", _poetry(("django", "4.2", SHA_GOOD)))
    head = _write(tmp_path / "poetry.lock", _poetry(("django", "4.2", SHA_EVIL)))
    policy = _policy(tmp_path, {"version": 1, "prohibit": ["digest_mismatch"]})
    result = _attest("--lockfile", head, "--base-lockfile", base, "--policy", policy)
    assert result.exit_code == 1, result.output
    assert "PROHIBITED digest_mismatch: PyPI:django==4.2" in result.output


def test_an_unchanged_lockfile_entry_is_not_rechecked(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(
        "core.digest_integrity.default_fetch", lambda url: asked.append(url) or (404, None)
    )
    lock = _poetry(("django", "4.2", SHA_GOOD))
    base = _write(tmp_path / "base/poetry.lock", lock)
    head = _write(tmp_path / "poetry.lock", lock)
    policy = _policy(tmp_path, {"version": 1, "prohibit": ["digest_mismatch"]})
    assert _attest("--lockfile", head, "--base-lockfile", base, "--policy", policy).exit_code == 0
    assert asked == []


def test_a_respelled_blocklisted_name_is_caught(tmp_path):
    head = _write(tmp_path / "requirements.txt", "Evil_Pkg==1.0\n")
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    result = _attest("--manifest", head, "--policy", policy)
    assert result.exit_code == 1 and "PROHIBITED blocklisted" in result.output


def test_an_agent_ignoring_the_mcp_warning_is_stopped_in_ci(tmp_path, monkeypatch):
    """The agent is told; it adds the package anyway; CI fails without any model."""
    osv = _osv_flags("evil-pkg")
    told = dependency_status(
        "evil-pkg",
        "1.0",
        "PyPI",
        lookups=Lookups(
            fetch=lambda _s: {"endoflife": [], "osv": [], "github_meta": []}, osv_query=osv
        ),
    )
    assert told["trust"]["attention"][0]["status"] == "CONFIRMED_MALICIOUS"
    monkeypatch.setattr("core.malicious.default_query", osv)
    head = _write(tmp_path / "requirements.txt", "django==4.2\nevil-pkg==1.0\n")
    policy = _policy(tmp_path, {"version": 1, "prohibit": ["confirmed_malicious"]})
    assert _attest("--manifest", head, "--policy", policy).exit_code == 1


def test_the_action_reads_the_gate_settings_from_the_base_branch():
    """A pull request must not weaken its own gate by editing the policy."""
    action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    run = next(s for s in action["runs"]["steps"] if s.get("id") == "run")["run"]
    assert "roles+=(policy private)" in run
    assert run.index('policy=(--policy "$base_policy")') < run.index(
        'policy=(--policy "$IN_POLICY")'
    )
    assert 'trust+=(--private-names "$base_private")' in run


# ---------------------------------------------------------------------------
# Routes the gate cannot cover (documented limits, pinned here)
# ---------------------------------------------------------------------------


def test_limit_unpinned_entries_are_skipped_not_checked(tmp_path, monkeypatch):
    osv = _osv_flags("evil-pkg")
    monkeypatch.setattr("core.malicious.default_query", osv)
    head = _write(tmp_path / "requirements.txt", "django==4.2\nevil-pkg>=1.0\n")
    policy = _policy(tmp_path, {"version": 1, "prohibit": ["confirmed_malicious"]})
    result = _attest("--manifest", head, "--policy", policy, "--trust")
    assert result.exit_code == 0
    assert "evil-pkg" not in osv.asked  # unpinned: nothing to check; pin or use a lockfile


def test_limit_a_pinned_blocklist_entry_misses_other_versions(tmp_path):
    head = _write(tmp_path / "requirements.txt", "flask==3.0.1\n")
    pinned = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:flask==3.0.0"]})
    assert _attest("--manifest", head, "--policy", pinned).exit_code == 0
    every = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:flask"]})
    assert _attest("--manifest", head, "--policy", every).exit_code == 1


def test_limit_unreachable_sources_never_block(tmp_path, monkeypatch):
    """Silence is NOT_PERFORMED, never a prohibited status (by design)."""
    monkeypatch.setattr("core.malicious.default_query", lambda _body: (0, None))
    head = _write(tmp_path / "requirements.txt", "evil-pkg==1.0\n")
    policy = _policy(tmp_path, {"version": 1, "prohibit": ["confirmed_malicious"]})
    assert _attest("--manifest", head, "--policy", policy).exit_code == 0


def test_limit_a_package_with_no_check_for_its_ecosystem_is_reported_not_checked(tmp_path):
    """Phase 16 A4: Composer and Cargo have no trust or digest check. The gate
    passes them (no exit-code change), but never counts them as checked, and
    the outcome says INSUFFICIENT_EVIDENCE (docs/INSUFFICIENT_EVIDENCE.md)."""
    lock = ROOT / "data/fixtures/lockfiles/composer.lock"
    policy = _policy(tmp_path, {"version": 1, "prohibit": ["digest_mismatch"]})
    result = CliRunner().invoke(cli, ["gate", str(lock), "--policy", policy])
    assert result.exit_code == 0, result.output
    assert "0 checked, 3 not covered by the policy's checks" in result.output
    assert "policy outcome: INSUFFICIENT_EVIDENCE" in result.output


def test_limit_a_dependency_outside_the_files_is_invisible(tmp_path):
    """`pip install evil-pkg` in a build script never reaches the gate's inputs."""
    head = _write(tmp_path / "requirements.txt", "django==4.2\n")
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    assert _attest("--manifest", head, "--policy", policy).exit_code == 0


# ---------------------------------------------------------------------------
# Pre-install routes (v0.15.0 item Z4): around the pre-commit hook and the
# CI gate before install
# ---------------------------------------------------------------------------


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _hook_files() -> str:
    hooks = yaml.safe_load((ROOT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8"))
    return next(h for h in hooks if h["id"] == "openpulse-gate")["files"]


def _gate(*args):
    return CliRunner().invoke(cli, ["gate", *args])


def _pypi_digests(**published):
    """Stub PyPI's release JSON: the wheel digest per package, 404 for the rest."""

    def fetch(url):
        name = url.split("/pypi/", 1)[1].split("/", 1)[0]
        if name not in published:
            return 404, None
        files = [
            {"filename": f"{name}-4.2-py3-none-any.whl", "digests": {"sha256": published[name]}}
        ]
        return 200, {"urls": files}

    return fetch


def test_the_gate_checks_a_hash_edited_in_place_whatever_the_policy_says(tmp_path, monkeypatch):
    """G3 (decision 14): a policy that forgot digest_mismatch still fails the edit."""
    monkeypatch.setattr("core.digest_integrity.default_fetch", _pypi_digests(django=SHA_GOOD))
    base = _write(tmp_path / "base/poetry.lock", _poetry(("django", "4.2", SHA_GOOD)))
    head = _write(tmp_path / "poetry.lock", _poetry(("django", "4.2", SHA_EVIL)))
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    result = _gate(head, "--base", base, "--policy", policy)
    assert result.exit_code == 1, result.output
    assert "PROHIBITED digest_mismatch: PyPI:django==4.2" in result.output
    assert "digest_mismatch is implied by the gate" in result.output


SRI_GOOD = "sha512-" + base64.b64encode(b"a" * 64).decode()
SRI_EVIL = "sha512-" + base64.b64encode(b"e" * 64).decode()


def _uv(sha, _sri):
    return (
        'version = 1\nrequires-python = ">=3.10"\n\n[[package]]\nname = "django"\n'
        'version = "4.2"\nsource = { registry = "https://pypi.org/simple" }\n'
        f'wheels = [{{ url = "https://files.example/d.whl", hash = "sha256:{sha}" }}]\n'
    )


def _pipfile(sha, _sri):
    source = {"name": "pypi", "url": "https://pypi.org/simple", "verify_ssl": True}
    return json.dumps(
        {
            "_meta": {"hash": {"sha256": "x"}, "pipfile-spec": 6, "sources": [source]},
            "default": {"django": {"hashes": [f"sha256:{sha}"], "version": "==4.2"}},
            "develop": {},
        }
    )


def _npm(_sha, sri):
    entry = {"version": "4.17.21", "integrity": sri}
    return json.dumps({"lockfileVersion": 3, "packages": {"node_modules/lodash": entry}})


def _pnpm(_sha, sri):
    return (
        "lockfileVersion: '9.0'\nimporters:\n  .: {}\npackages:\n"
        f"  lodash@4.17.21:\n    resolution: {{integrity: {sri}}}\n"
    )


def _pnpm_13(_sha, sri):
    return (
        '---\n{\n\t"lockfileVersion": "13.0",\n\t"projects": {".": {},},\n'
        f'\t"packages": {{"lodash@4.17.21": {{"integrity": "{sri}",}},}},\n}}\n'
    )


def _yarn(_sha, sri):
    return (
        "# yarn lockfile v1\n\n\nlodash@^4.17.21:\n"
        '  version "4.17.21"\n'
        '  resolved "https://registry.yarnpkg.com/lodash/-/lodash-4.17.21.tgz#abc"\n'
        f"  integrity {sri}\n"
    )


def _bun(_sha, sri):
    return json.dumps(
        {
            "lockfileVersion": 1,
            "workspaces": {"": {"name": "root"}},
            "packages": {"lodash": ["lodash@4.17.21", "", {}, sri]},
        }
    )


#: format -> (file name, lockfile text for a sha256 and an SRI digest)
DIGEST_LOCKS = {
    "npm": ("package-lock.json", _npm),
    "poetry": ("poetry.lock", lambda sha, _sri: _poetry(("django", "4.2", sha))),
    "uv": ("uv.lock", _uv),
    "pipfile": ("Pipfile.lock", _pipfile),
    "pnpm": ("pnpm-lock.yaml", _pnpm),
    "yarn": ("yarn.lock", _yarn),
    "bun": ("bun.lock", _bun),
}

#: The same checks, for a second layout of a format.
GATE_LOCKS = {
    **DIGEST_LOCKS,
    "pnpm-13": ("pnpm-lock.yaml", _pnpm_13),
    "npm-shrinkwrap": ("npm-shrinkwrap.json", DIGEST_LOCKS["npm"][1]),
}


def _registry(url):
    if urlsplit(url).hostname == "pypi.org":
        return 200, {"urls": [{"filename": "d.whl", "digests": {"sha256": SHA_GOOD}}]}
    return 200, {"dist": {"integrity": SRI_GOOD}}


@pytest.mark.parametrize("fmt", sorted(GATE_LOCKS))
def test_the_gate_checks_edited_hashes_in_every_npm_and_pypi_lockfile(fmt, tmp_path, monkeypatch):
    """Only package-lock.json and poetry.lock had their digests checked: a hash
    edited in a uv, Pipfile, pnpm, Yarn or Bun lockfile passed the gate."""
    monkeypatch.setattr("core.digest_integrity.default_fetch", _registry)
    name, lock = GATE_LOCKS[fmt]
    good = _write(tmp_path / "base" / name, lock(SHA_GOOD, SRI_GOOD))
    evil = _write(tmp_path / name, lock(SHA_EVIL, SRI_EVIL))
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})

    edited = _gate(evil, "--base", good, "--policy", policy)
    assert edited.exit_code == 1, edited.output
    assert "PROHIBITED digest_mismatch" in edited.output
    assert _gate(evil, "--policy", policy).exit_code == 1  # without a base too
    assert _gate(good, "--policy", policy).exit_code == 0


def _hash_removed_policy(tmp_path, **extra):
    return _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"], **extra})


@pytest.mark.parametrize("fmt", sorted(GATE_LOCKS))
@pytest.mark.parametrize("bump", [False, True], ids=["same-version", "version-bumped"])
def test_a_removed_hash_fails_the_gate(fmt, bump, tmp_path, monkeypatch):
    """No digest left to compare is not a pass when the base lockfile had one."""
    monkeypatch.setattr("core.digest_integrity.default_fetch", _registry)
    name, lock = GATE_LOCKS[fmt]
    good = _write(tmp_path / "base" / name, lock(SHA_GOOD, SRI_GOOD))
    text = lock("not-a-digest", "sha512-!")
    if bump:
        text = text.replace("4.17.21", "4.17.22").replace("4.2", "4.3")
    head = _write(tmp_path / name, text)

    result = _gate(head, "--base", good, "--policy", _hash_removed_policy(tmp_path))
    assert result.exit_code == 1, result.output
    assert "PROHIBITED unchecked digest_mismatch" in result.output
    assert "INSUFFICIENT_EVIDENCE" in result.output
    relaxed = _hash_removed_policy(tmp_path, unchecked="pass")
    passed = _gate(head, "--base", good, "--policy", relaxed)
    assert passed.exit_code == 0 and "INSUFFICIENT_EVIDENCE" in passed.output


@pytest.mark.parametrize(
    ("integrity", "exit_code"),
    [(SRI_GOOD, 0), (SRI_EVIL, 1), (None, 1)],
    ids=["same", "edited", "removed"],
)
def test_a_move_to_pnpm_lockfile_13_is_still_checked(integrity, exit_code, tmp_path, monkeypatch):
    monkeypatch.setattr("core.digest_integrity.default_fetch", _registry)
    base = _write(tmp_path / "base/pnpm-lock.yaml", _pnpm(None, SRI_GOOD))
    text = _pnpm_13(None, integrity)
    if integrity is None:
        text = text.replace('"integrity": "None",', "")
    head = _write(tmp_path / "pnpm-lock.yaml", text)
    result = _gate(head, "--base", base, "--policy", _hash_removed_policy(tmp_path))
    assert result.exit_code == exit_code, result.output


# ---------------------------------------------------------------------------
# A file that is not read is not a pass (v0.27.2)
# ---------------------------------------------------------------------------

HASHES = " \\\n    --hash=sha256:" + "a" * 64 + " \\\n    --hash=sha256:" + "b" * 64 + "\n"


@pytest.mark.parametrize(
    "text",
    [
        "django==4.2" + HASHES + "    # via app\nevil-pkg==1.0" + HASHES,
        "django==4.2\nevil-pkg==1.0" + HASHES,
        "evil-pkg==1.0 --hash=sha256:" + "a" * 64 + "\n",
        "evil-pkg==1.0 ; python_version > '3' \\\r\n\t--hash=sha256:" + "a" * 64 + "\r\n",
        "evil-pkg\\\n==1.\\\n0\n",
        "evil-pkg==1.0\t# a comment after a tab\n",
        "evil-pkg==1.0 \\",
        "\\evil-pkg==1.0\\\n",
        "evil-pkg==1.0 ; python_version > '3' or os_name == 'a;b'\n",
    ],
    ids=[
        "pip-compile",
        "one-hashed",
        "one-line",
        "marker-crlf",
        "split",
        "tab-comment",
        "eof",
        "leading-backslash",
        "semicolon-in-marker",
    ],
)
def test_a_requirement_with_hashes_is_checked(text, tmp_path):
    """The pin was listed as "not checked" and the gate passed, blocklist or not."""
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    result = _gate(_write(tmp_path / "requirements.txt", text), "--policy", policy)
    assert result.exit_code == 1, result.output
    assert "PyPI:evil-pkg==1.0" in result.output


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("pnpm-lock.yaml", "lockfileVersion: '9.1'\npackages:\n  evil-pkg@1.0.0: {}\n"),
        ("pnpm-lock.yaml", "lockfileVersion: '9.0'\npackages: [\n"),
        ("pnpm-lock.yaml", '{"lockfileVersion": "13.1", "packages": {},}\n'),
        ("pnpm-lock.yaml", "lockfileVersion: '9.1'\nimages: ['nginx:1.25']\n"),
        ("pnpm-lock.yaml", "lockfileVersion: '9.1'\nnote: |\n  django==4.2\n"),
        ("pnpm-lock.yaml", "nginx:1.25\n"),
        ("pnpm-lock.main.yaml", "lockfileVersion: '9.1'\nimages: ['nginx:1.25']\n"),
        ("yarn.lock", "django==4.2\n"),
        ("renamed.yaml", "lockfileVersion: '9.1'\npackages: {}\n"),
        ("environment.yml", "dependencies:\n  - pip\n"),
        ("docker-compose.yml", "services:\n  web:\n    image: nginx:1.25\n"),
        ("broken.yaml", "images: [\n"),
    ],
)
def test_a_file_the_gate_cannot_read_is_never_an_image_list(name, text, tmp_path):
    """It read as a list of image refs: no packages, so a pass."""
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["npm:evil-pkg"]})
    result = _gate(_write(tmp_path / name, text), "--policy", policy)
    assert result.exit_code == 2, result.output
    assert "cannot be read as a dependency file" in result.output


@pytest.mark.parametrize(
    ("name", "text", "refs"),
    [
        ("images.txt", "nginx:1.25\npostgres:16.2\n", 2),
        ("images.yaml", "- nginx:1.25\n- postgres:16.2\n", 2),
        ("values.yaml", "replicas: 2\nimages:\n  - nginx:1.25\n", 1),
        ("list.yaml", "nginx:1.25\npostgres:16.2\n", 2),
    ],
)
def test_real_image_lists_are_still_read(name, text, refs, tmp_path):
    from core.agent_tools import _read_dependency_file

    deps, _, kind = _read_dependency_file(_write(tmp_path / name, text))
    assert (kind, len(deps)) == ("images", refs)


def _npm_copies(first, second, second_version="4.17.21"):
    return json.dumps(
        {
            "lockfileVersion": 3,
            "packages": {
                "node_modules/a/node_modules/lodash": {"version": "4.17.21", **first},
                "node_modules/lodash": {"version": second_version, **second},
            },
        }
    )


@pytest.mark.parametrize("evil", [{"integrity": SRI_EVIL}, {}], ids=["edited", "removed"])
@pytest.mark.parametrize("position", [0, 1])
def test_every_copy_of_an_npm_package_is_checked(evil, position, tmp_path, monkeypatch):
    """The last copy's hash stood for all of them, so an edited first one passed."""
    monkeypatch.setattr("core.digest_integrity.default_fetch", _registry)
    ok = {"integrity": SRI_GOOD}
    copies = [ok, ok]
    copies[position] = evil
    good = _write(tmp_path / "base/package-lock.json", _npm_copies(ok, ok))
    head = _write(tmp_path / "package-lock.json", _npm_copies(*copies))
    policy = _hash_removed_policy(tmp_path)
    assert _gate(head, "--base", good, "--policy", policy).exit_code == 1


def test_an_npm_v1_lockfile_has_its_hashes_checked(tmp_path, monkeypatch):
    monkeypatch.setattr("core.digest_integrity.default_fetch", _registry)

    def lock(sri):
        nested = {"lodash": {"version": "4.17.21", "integrity": sri}}
        return json.dumps(
            {
                "lockfileVersion": 1,
                "dependencies": {"a": {"version": "1.0", "dependencies": nested}},
            }
        )

    good = _write(tmp_path / "base/package-lock.json", lock(SRI_GOOD))
    head = _write(tmp_path / "package-lock.json", lock(SRI_EVIL))
    policy = _hash_removed_policy(tmp_path)
    assert _gate(head, "--base", good, "--policy", policy).exit_code == 1
    assert _gate(good, "--base", good, "--policy", policy).exit_code == 0


@pytest.mark.parametrize(
    ("base", "head"),
    [
        (({}, {}), ({}, {})),
        (
            ({"integrity": SRI_GOOD}, {"integrity": SRI_GOOD}),
            ({"integrity": SRI_GOOD}, {"inBundle": True}, "3.0.0"),
        ),
        (
            ({"integrity": SRI_GOOD}, {"inBundle": True}),
            ({"integrity": SRI_GOOD}, {"inBundle": True}),
        ),
    ],
    ids=["never-hashed", "bundled-copy-of-another-version", "bundled-copy"],
)
def test_a_package_that_never_had_a_hash_does_not_fail(base, head, tmp_path, monkeypatch):
    monkeypatch.setattr("core.digest_integrity.default_fetch", _registry)
    good = _write(tmp_path / "base/package-lock.json", _npm_copies(*base))
    new = _write(tmp_path / "package-lock.json", _npm_copies(*head))
    result = _gate(new, "--base", good, "--policy", _hash_removed_policy(tmp_path))
    assert result.exit_code == 0, result.output


def test_limit_a_new_package_without_a_hash_is_not_reported(tmp_path, monkeypatch):
    """The base says nothing about a package it does not have."""
    monkeypatch.setattr("core.digest_integrity.default_fetch", _registry)
    good = _write(tmp_path / "base/poetry.lock", _poetry(("django", "4.2", SHA_GOOD)))
    head = _write(
        tmp_path / "poetry.lock", _poetry(("django", "4.2", SHA_GOOD), ("new", "1.0", "none"))
    )
    policy = _hash_removed_policy(tmp_path)
    assert _gate(head, "--base", good, "--policy", policy).exit_code == 0


def test_a_hash_edited_during_a_session_is_compared_again():
    lookups = Lookups(fetch_json=_registry)
    good = lookups.digest_integrity("PyPI", "django", "4.2", {"sha256": [SHA_GOOD]})
    evil = lookups.digest_integrity("PyPI", "django", "4.2", {"sha256": [SHA_EVIL]})
    assert (good["status"], evil["status"]) == ("VERIFIED_RELATIONSHIP", "VERIFIED_FAILURE")


@pytest.mark.parametrize("fmt", sorted(GATE_LOCKS))
def test_the_file_check_for_agents_covers_the_same_digests(fmt, tmp_path, monkeypatch):
    from core.agent_tools import _digest_integrity, _read_dependency_file

    monkeypatch.setattr("core.digest_integrity.default_fetch", _registry)
    name, lock = GATE_LOCKS[fmt]
    evil = _write(tmp_path / name, lock(SHA_EVIL, SRI_EVIL))
    deps, _, kind = _read_dependency_file(evil)
    assert kind == fmt.partition("-")[0] and kind in DIGEST_FORMATS
    assert _digest_integrity(evil, deps, Lookups())["VERIFIED_FAILURE"] == 1


def test_every_lockfile_format_states_whether_its_digests_are_checked():
    """A new reader must be sorted here, or the gate would skip its digests."""
    source = (ROOT / "core/lockfile_reader.py").read_text(encoding="utf-8")
    body = source.split("def _read_lockfile(")[1].split("\ndef ")[0]
    formats = set(re.findall(r'return .*"([a-z]+)"\)?$', body, re.MULTILINE))
    not_checked = {"cargo", "composer", "nuget"}  # no registry digest check (#387)
    assert formats == DIGEST_FORMATS | not_checked
    assert set(DIGEST_LOCKS) == DIGEST_FORMATS


@pytest.mark.parametrize("fmt", sorted(GATE_LOCKS))
@pytest.mark.parametrize("directory", ["", "services/api/"])
def test_the_hook_selects_every_lockfile_whose_digests_are_checked(fmt, directory):
    """The hook missed four of them, so an edited hash was not checked at commit (#456)."""
    assert re.search(_hook_files(), directory + GATE_LOCKS[fmt][0])


@pytest.mark.parametrize("created_by", ['created-by = "pip"\n', ""])
def test_a_pylock_is_refused_not_read_as_an_empty_poetry_lock(created_by, tmp_path):
    """PEP 751's `lock-version` was taken for Poetry's: no packages, so a pass."""
    lock = _write(
        tmp_path / "pylock.toml",
        f'lock-version = "1.0"\n{created_by}\n[[packages]]\nname = "evil-pkg"\nversion = "1.0"\n',
    )
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    result = _gate(lock, "--policy", policy)
    assert result.exit_code == 2, result.output
    assert "pylock.toml (PEP 751) is not supported yet" in result.output


def test_the_gate_fails_closed_when_an_implied_digest_check_cannot_run(tmp_path, monkeypatch):
    monkeypatch.setattr("core.digest_integrity.default_fetch", lambda _url: (0, None))
    base = _write(tmp_path / "base/poetry.lock", _poetry(("django", "4.2", SHA_GOOD)))
    head = _write(tmp_path / "poetry.lock", _poetry(("django", "4.2", SHA_EVIL)))
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    assert _gate(head, "--base", base, "--policy", policy).exit_code == 1
    relaxed = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"], "unchecked": "pass"})
    assert _gate(head, "--base", base, "--policy", relaxed).exit_code == 0


def test_check_and_attest_keep_digest_mismatch_as_written(tmp_path, monkeypatch):
    """Only the gate implies the rule; attest enforces the policy it is given."""
    asked = []
    monkeypatch.setattr(
        "core.digest_integrity.default_fetch", lambda url: asked.append(url) or (404, None)
    )
    base = _write(tmp_path / "base/poetry.lock", _poetry(("django", "4.2", SHA_GOOD)))
    head = _write(tmp_path / "poetry.lock", _poetry(("django", "4.2", SHA_EVIL)))
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    result = _attest("--lockfile", head, "--base-lockfile", base, "--policy", policy)
    assert result.exit_code == 0, result.output
    assert asked == []


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_a_commit_made_with_no_verify_is_caught_by_the_ci_gate(tmp_path, monkeypatch):
    """`git commit --no-verify` skips the hook; the CI gate compares with the base."""
    monkeypatch.setattr("core.malicious.default_query", _osv_flags("evil-pkg"))
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "bypass@example.invalid")
    _git(tmp_path, "config", "user.name", "bypass test")
    _git(tmp_path, "config", "commit.gpgsign", "false")
    _write(tmp_path / "requirements.txt", "django==4.2\n")
    _git(tmp_path, "add", "requirements.txt")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "branch", "base")
    _write(tmp_path / "requirements.txt", "django==4.2\nevil-pkg==1.0\n")
    _git(tmp_path, "commit", "-q", "--no-verify", "-am", "skip the hook")
    policy = _policy(tmp_path, {"version": 1, "prohibit": ["confirmed_malicious"]})
    monkeypatch.chdir(tmp_path)
    # The hook's comparison (HEAD) now sees nothing new; the CI gate's (the base) does.
    assert _gate("requirements.txt", "--base-ref", "HEAD", "--policy", policy).exit_code == 0
    result = _gate("requirements.txt", "--base-ref", "base", "--policy", policy)
    assert result.exit_code == 1
    assert "PROHIBITED confirmed_malicious: PyPI:evil-pkg==1.0" in result.output


def test_the_hook_selects_every_requirements_variant_at_the_top_of_a_directory():
    for name in ("requirements.txt", "requirements-dev.txt", "api/requirements_test.txt"):
        assert re.search(_hook_files(), name), name


def test_limit_the_hook_misses_dependency_files_with_other_names():
    """Names outside the hook's pattern are not gated at commit: widen `files:`."""
    for name in ("requirements/base.txt", "constraints.txt", "deps/prod.txt"):
        assert not re.search(_hook_files(), name), name


def test_limit_a_lockfile_regenerated_after_the_gate_is_not_the_gated_one(tmp_path, monkeypatch):
    """The gate judges the file as it is when the gate runs, nothing later."""
    monkeypatch.setattr("core.digest_integrity.default_fetch", _pypi_digests(django=SHA_GOOD))
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    lock = tmp_path / "poetry.lock"
    _write(lock, _poetry(("django", "4.2", SHA_GOOD)))
    assert _gate(str(lock), "--policy", policy).exit_code == 0
    # A later `poetry lock` / `npm install` rewrites the file the install reads.
    _write(lock, _poetry(("django", "4.2", SHA_GOOD), ("evil-pkg", "1.0", SHA_EVIL)))
    assert _gate(str(lock), "--policy", policy).exit_code == 1  # only a re-run sees it


def test_limit_an_install_from_an_ungated_file_is_invisible(tmp_path):
    """Gating requirements.txt says nothing about `pip install -r requirements-dev.txt`."""
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    gated = _write(tmp_path / "requirements.txt", "django==4.2\n")
    ungated = _write(tmp_path / "requirements-dev.txt", "evil-pkg==1.0\n")
    assert _gate(gated, "--policy", policy).exit_code == 0
    assert _gate(gated, ungated, "--policy", policy).exit_code == 1  # gate every file


def test_a_lockfile_regenerated_after_the_gate_is_refused_before_install(tmp_path, monkeypatch):
    """v0.17.0 G2/G4: the receipt names the gated bytes; the regenerated file differs."""
    monkeypatch.setattr("core.digest_integrity.default_fetch", _pypi_digests(django=SHA_GOOD))
    monkeypatch.chdir(tmp_path)
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    _write(tmp_path / "poetry.lock", _poetry(("django", "4.2", SHA_GOOD)))
    assert _gate("poetry.lock", "--policy", policy, "--receipt", "r.json").exit_code == 0
    _write(tmp_path / "poetry.lock", _poetry(("django", "4.2", SHA_GOOD), ("evil", "1", SHA_EVIL)))
    result = _gate("--verify-receipt", "r.json", "--require-receipt-for", "poetry.lock")
    assert result.exit_code == 1 and "changed since the gate" in result.output


def test_a_dependency_file_generated_after_the_gate_is_refused_before_install(
    tmp_path, monkeypatch
):
    """v0.17.0 G4: nobody named it to the install step; the pattern finds it."""
    monkeypatch.chdir(tmp_path)
    policy = _policy(tmp_path, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    _write(tmp_path / "requirements.txt", "django==4.2\n")
    assert _gate("requirements.txt", "--policy", policy, "--receipt", "r.json").exit_code == 0
    _write(tmp_path / "web" / "package-lock.json", '{"lockfileVersion": 3, "packages": {}}')
    result = _gate(
        "--verify-receipt",
        "r.json",
        "--require-receipt-for",
        "**/package-lock.json",
        "requirements.txt",
    )
    assert result.exit_code == 1 and "web/package-lock.json: not in the receipt" in result.output
