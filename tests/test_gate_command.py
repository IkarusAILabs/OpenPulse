"""`openpulse gate`: the trust policy before install (track T, T-E2, v0.15.0 item Z1)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from cli.main import cli

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
MAL = {"vulns": [{"id": "MAL-2026-0042"}]}
SHA_GOOD, SHA_EVIL = "a" * 64, "e" * 64


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A git repository with requirements.txt committed, used as the working directory."""
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "gate@example.invalid")
    _git(tmp_path, "config", "user.name", "gate test")
    _git(tmp_path, "config", "commit.gpgsign", "false")
    (tmp_path / "requirements.txt").write_text("django==4.2\n", encoding="utf-8")
    _git(tmp_path, "add", "requirements.txt")
    _git(tmp_path, "commit", "-q", "-m", "base")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _policy(repo: Path, doc: dict) -> str:
    path = repo / "policy.yml"
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    return str(path)


def _gate(*args):
    return CliRunner().invoke(cli, ["gate", *args])


def _osv(*bad):
    asked = []

    def query(body):
        asked.append(body["package"]["name"])
        return (200, MAL) if body["package"]["name"] in bad else (200, {})

    query.asked = asked
    return query


def _poetry(*packages):
    return 'lock-version = "2.1"\n\n' + "\n".join(
        f'[[package]]\nname = "{n}"\nversion = "{v}"\n'
        f'files = [{{file = "{n}-{v}-py3-none-any.whl", hash = "sha256:{h}"}}]\n'
        for n, v, h in packages
    )


# ---------------------------------------------------------------------------
# Passing and failing
# ---------------------------------------------------------------------------


def test_without_a_policy_the_gate_passes(repo):
    result = _gate("requirements.txt")
    assert result.exit_code == 0 and "nothing is prohibited" in result.output


def test_only_added_dependencies_are_checked_against_the_ref(repo, monkeypatch):
    osv = _osv("evil-pkg")
    monkeypatch.setattr("core.malicious.default_query", osv)
    (repo / "requirements.txt").write_text("django==4.2\nevil-pkg==1.0\n", encoding="utf-8")
    policy = _policy(repo, {"version": 1, "prohibit": ["confirmed_malicious"]})
    result = _gate("requirements.txt", "--base-ref", "HEAD", "--policy", policy)
    assert result.exit_code == 1
    assert "PROHIBITED confirmed_malicious: PyPI:evil-pkg==1.0" in result.output
    assert osv.asked == ["evil-pkg"]  # django==4.2 is unchanged since HEAD


def test_a_clean_change_passes_with_a_summary(repo, monkeypatch):
    monkeypatch.setattr("core.malicious.default_query", _osv())
    (repo / "requirements.txt").write_text("django==4.2\nflask==3.0.3\n", encoding="utf-8")
    policy = _policy(repo, {"version": 1, "prohibit": ["confirmed_malicious"]})
    result = _gate("requirements.txt", "--base-ref", "HEAD", "--policy", policy)
    assert result.exit_code == 0, result.output
    assert "gate: passed (2 dependencies, 1 added or changed, no violation)" in result.output


def test_a_file_new_since_the_ref_counts_entirely_as_added(repo, monkeypatch):
    osv = _osv()
    monkeypatch.setattr("core.malicious.default_query", osv)
    (repo / "requirements-dev.txt").write_text("pytest==8.0.0\nflask==3.0.3\n", encoding="utf-8")
    policy = _policy(repo, {"version": 1, "prohibit": ["confirmed_malicious"]})
    result = _gate("requirements-dev.txt", "--base-ref", "HEAD", "--policy", policy)
    assert result.exit_code == 0, result.output
    assert sorted(osv.asked) == ["flask", "pytest"]


def test_the_blocklist_covers_unchanged_dependencies_too(repo):
    policy = _policy(repo, {"version": 1, "blocklist": ["PyPI:django"]})
    result = _gate("requirements.txt", "--base-ref", "HEAD", "--policy", policy)
    assert result.exit_code == 1 and "PROHIBITED blocklisted: PyPI:django==4.2" in result.output


def test_a_lockfile_hash_edited_in_place_is_caught(repo, monkeypatch):
    lock = repo / "poetry.lock"
    lock.write_text(_poetry(("django", "4.2", SHA_GOOD)), encoding="utf-8")
    _git(repo, "add", "poetry.lock")
    _git(repo, "commit", "-q", "-m", "lock")
    lock.write_text(_poetry(("django", "4.2", SHA_EVIL)), encoding="utf-8")
    published = {"urls": [{"filename": "x.whl", "digests": {"sha256": SHA_GOOD}}]}
    monkeypatch.setattr("core.digest_integrity.default_fetch", lambda _url: (200, published))
    policy = _policy(repo, {"version": 1, "prohibit": ["digest_mismatch"]})
    result = _gate("poetry.lock", "--base-ref", "HEAD", "--policy", policy)
    assert result.exit_code == 1, result.output
    assert "PROHIBITED digest_mismatch: PyPI:django==4.2" in result.output


def test_explicit_base_files_work_without_git(repo, monkeypatch, tmp_path_factory):
    monkeypatch.setattr("core.malicious.default_query", _osv("evil-pkg"))
    other = tmp_path_factory.mktemp("base")
    base = other / "requirements.txt"
    base.write_text("django==4.2\n", encoding="utf-8")
    (repo / "requirements.txt").write_text("django==4.2\nevil-pkg==1.0\n", encoding="utf-8")
    policy = _policy(repo, {"version": 1, "prohibit": ["confirmed_malicious"]})
    result = _gate("requirements.txt", "--base", str(base), "--policy", policy)
    assert result.exit_code == 1


@pytest.mark.parametrize("explicit", [False, True])
def test_a_private_name_list_is_used_not_crashed_on(repo, monkeypatch, explicit):
    """Regression: the gate passed the loaded names where a path was expected,
    so any run with a private-name list (the Action passes the base branch's)
    died with a TypeError instead of gating."""
    osv = _osv()
    monkeypatch.setattr("core.malicious.default_query", osv)
    names = repo / ".openpulse" / "private-packages.txt"
    names.parent.mkdir()
    names.write_text("PyPI:acme-internal\n", encoding="utf-8")
    (repo / "requirements.txt").write_text(
        "django==4.2\nacme-internal==1.0\nflask==3.0.3\n", encoding="utf-8"
    )
    policy = _policy(repo, {"version": 1, "prohibit": ["confirmed_malicious"]})
    extra = ["--private-names", str(names)] if explicit else []
    result = _gate("requirements.txt", "--base-ref", "HEAD", "--policy", policy, *extra)
    assert not isinstance(result.exception, TypeError), result.exception
    assert result.exit_code == 0, result.output
    # Known-malicious records cover private names too (a public package with a
    # private name is the confusion attack); the public-only checks do not
    # apply to it, so nothing is left unchecked.
    assert sorted(osv.asked) == ["acme-internal", "flask"]
    assert "unchecked" not in result.output


def test_a_loaded_private_name_list_is_passed_through():
    from cli.main import _private_name_list

    names = frozenset({("PyPI", "acme-internal")})
    assert _private_name_list(names) is names


# ---------------------------------------------------------------------------
# Files a hook may pass, and usage errors
# ---------------------------------------------------------------------------


def test_a_deleted_file_is_skipped(repo):
    policy = _policy(repo, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    result = _gate("gone.txt", "--base-ref", "HEAD", "--policy", policy)
    assert result.exit_code == 0, result.output
    assert "not present" in result.output


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("package-lock.json", '{"lockfileVersion": 3, "packages": {"node_modules/x": '),
        ("pyproject.toml", '[tool.poetry]\nname = "x"\n[[[broken\n'),
        ("README.md", "# hello\n"),
    ],
)
def test_a_named_file_it_cannot_read_fails_closed(repo, name, text):
    """A file the gate cannot parse is never a pass (exit 2, not 0)."""
    (repo / name).write_text(text, encoding="utf-8")
    policy = _policy(repo, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    result = _gate(name, "--policy", policy)
    assert result.exit_code == 2, result.output
    assert "cannot be read as a dependency file" in result.output
    assert "gate: passed" not in result.output


def test_violations_still_win_over_an_unreadable_file(repo, monkeypatch):
    monkeypatch.setattr("core.malicious.default_query", _osv("evil-pkg"))
    (repo / "requirements.txt").write_text("evil-pkg==1.0\n", encoding="utf-8")
    (repo / "package-lock.json").write_text("{", encoding="utf-8")
    policy = _policy(repo, {"version": 1, "prohibit": ["confirmed_malicious"]})
    result = _gate("requirements.txt", "package-lock.json", "--policy", policy)
    assert result.exit_code == 1, result.output


@pytest.mark.parametrize("text", ["evilpkg\nrequests\n", "requests==2.31.0\nevilpkg\nflask>=2\n"])
def test_entries_that_are_not_exact_pins_are_listed_not_silently_skipped(repo, monkeypatch, text):
    monkeypatch.setattr("core.malicious.default_query", _osv())
    (repo / "requirements.txt").write_text(text, encoding="utf-8")
    policy = _policy(repo, {"version": 1, "prohibit": ["confirmed_malicious"]})
    result = _gate("requirements.txt", "--policy", policy)
    assert result.exit_code == 0, result.output
    assert "not checked" in result.output and "evilpkg" in result.output


@pytest.mark.parametrize(
    "entry",
    [
        "evilpkg>=1.0",
        "evilpkg ~= 1.0",
        "evilpkg @ https://example.invalid/evilpkg-1.0-py3-none-any.whl",
        "git+https://example.invalid/evilpkg.git",
        "--extra-index-url https://example.invalid/simple",
        "-r base.txt",
    ],
)
@pytest.mark.parametrize("others", ["", "requests\n"], ids=["alone", "with-a-bare-name"])
def test_a_file_without_any_pin_lists_every_entry(repo, entry, others):
    """Without a pin the file reads as an image list, whose refused lines were dropped."""
    (repo / "requirements.txt").write_text(f"{entry}\n{others}", encoding="utf-8")
    policy = _policy(repo, {"version": 1, "blocklist": ["PyPI:evilpkg"]})
    receipt = repo / "receipt.json"
    result = _gate("requirements.txt", "--policy", policy, "--receipt", str(receipt))
    assert result.exit_code == 0, result.output  # listed only: unpinned entries never fail it
    count = 1 + others.count("\n")
    assert f"{count} entr{'y' if count == 1 else 'ies'} not checked" in result.output
    assert f"`{entry}`: not an exactly pinned package" in result.output
    assert all(f"`{name}`: not an exactly" in result.output for name in others.split())
    items = json.loads(receipt.read_text(encoding="utf-8"))["insufficient"]
    assert [item["reason"] for item in items] == ["entry_unpinned"] * count


def test_an_image_list_entry_without_a_name_keeps_its_reason(repo):
    (repo / "images.yaml").write_text("- nginx:1.25\n- 7\n", encoding="utf-8")
    policy = _policy(repo, {"version": 1, "blocklist": ["PyPI:evilpkg"]})
    result = _gate("images.yaml", "--policy", policy)
    assert "2 entries not checked" in result.output
    assert "entry #2: entry must be a string" in result.output


# ---------------------------------------------------------------------------
# A prohibited check that did not run never passes the gate
# ---------------------------------------------------------------------------


def test_an_unreachable_source_fails_the_gate(repo, monkeypatch):
    monkeypatch.setattr("core.malicious.default_query", lambda _body: (0, None))
    (repo / "requirements.txt").write_text("django==4.2\nnewpkg==1.0\n", encoding="utf-8")
    policy = _policy(repo, {"version": 1, "prohibit": ["confirmed_malicious"]})
    result = _gate("requirements.txt", "--base-ref", "HEAD", "--policy", policy)
    assert result.exit_code == 1, result.output
    assert "PROHIBITED unchecked confirmed_malicious: PyPI:newpkg==1.0" in result.output
    assert "PyPI:django" not in result.output  # unchanged since the base: not gated


def test_unchecked_pass_opts_out(repo, monkeypatch):
    monkeypatch.setattr("core.malicious.default_query", lambda _body: (0, None))
    doc = {"version": 1, "prohibit": ["confirmed_malicious"], "unchecked": "pass"}
    result = _gate("requirements.txt", "--policy", _policy(repo, doc))
    assert result.exit_code == 0, result.output


def test_a_spent_budget_fails_the_gate(repo, monkeypatch):
    monkeypatch.setattr("core.malicious.default_query", _osv())
    monkeypatch.setattr("cli.main._ATTEST_TRUST_MAX_LOOKUPS", 1)
    names = "\n".join(f"pkg{i}==1.0" for i in range(3))
    (repo / "requirements.txt").write_text(names + "\n", encoding="utf-8")
    policy = _policy(repo, {"version": 1, "prohibit": ["confirmed_malicious"]})
    result = _gate("requirements.txt", "--policy", policy)
    assert result.exit_code == 1, result.output
    assert result.output.count("PROHIBITED unchecked confirmed_malicious") == 2


def test_a_check_that_does_not_apply_is_not_unchecked(repo, monkeypatch):
    """npm has no PyPI provenance: missing_provenance on an npm name never fails."""
    monkeypatch.setattr("core.malicious.default_query", _osv())
    lock = {"lockfileVersion": 3, "packages": {"node_modules/left-pad": {"version": "1.3.0"}}}
    (repo / "package-lock.json").write_text(json.dumps(lock), encoding="utf-8")
    doc = {"version": 1, "prohibit": [{"condition": "missing_provenance", "packages": ["npm:*"]}]}
    result = _gate("package-lock.json", "--policy", _policy(repo, doc))
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--base-ref", "no-such-ref"], "not a commit"),
        (["--base-ref", "HEAD", "--base", "requirements.txt"], "not both"),
        (["--policy", "no-such-policy.yml"], "policy file not found"),
    ],
)
def test_usage_errors_exit_2(repo, args, message):
    policy = _policy(repo, {"version": 1, "blocklist": ["PyPI:evil-pkg"]})
    result = _gate("requirements.txt", "--policy", policy, *args)
    assert result.exit_code == 2 and message in result.output


def test_base_ref_outside_a_repository_is_a_usage_error(tmp_path_factory, monkeypatch):
    plain = tmp_path_factory.mktemp("plain")
    (plain / "requirements.txt").write_text("django==4.2\n", encoding="utf-8")
    (plain / "policy.yml").write_text("version: 1\nblocklist: ['PyPI:x']\n", encoding="utf-8")
    monkeypatch.chdir(plain)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(plain.parent))
    result = _gate("requirements.txt", "--base-ref", "HEAD", "--policy", "policy.yml")
    assert result.exit_code == 2 and "not inside a git repository" in result.output
