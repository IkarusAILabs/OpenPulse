"""Tests for GitHub repository dependency reader."""

import json
from fnmatch import fnmatchcase

import pytest
from click.testing import CliRunner

from cli.main import cli
from core.github_reader import (
    COVERAGE_COMPLETE,
    COVERAGE_FAILED,
    COVERAGE_PARTIAL,
    _git_blob_sha1,
    _is_dependency_file,
    _safe_repo_path,
    deduplicate_dependencies,
    get_github_token,
    inspect_github_repo,
    parse_github_repo,
    read_github_repo,
)


class TestParseGitHubRepo:
    def test_owner_repo(self):
        repo = parse_github_repo("owner/repo")
        assert repo.owner == "owner"
        assert repo.name == "repo"

    def test_https_url(self):
        repo = parse_github_repo("https://github.com/owner/repo")
        assert repo.owner == "owner"
        assert repo.name == "repo"

    def test_https_url_with_trailing_slash(self):
        repo = parse_github_repo("https://github.com/owner/repo/")
        assert repo.owner == "owner"
        assert repo.name == "repo"

    def test_git_url(self):
        repo = parse_github_repo("git@github.com:owner/repo.git")
        assert repo.owner == "owner"
        assert repo.name == "repo"

    def test_invalid_format(self):
        with pytest.raises(ValueError):
            parse_github_repo("invalid")
        with pytest.raises(ValueError):
            parse_github_repo("owner/repo/extra")
        with pytest.raises(ValueError):
            parse_github_repo("https://gitlab.com/owner/repo")


class TestRepoIdentifierValidation:
    """Regression (review L5): owner/name are interpolated into API URLs."""

    @pytest.mark.parametrize(
        "ident",
        [
            "git@github.com:a/b/../../user",
            "a/..",
            "a/.",
            "../b",
            "a/b?x=1",
            "a/b#frag",
            "https://github.com/a/b%2F..",
            "a b/c",
            "a/b:c",
            "-a/b",
            "git@github.com:a",
        ],
    )
    def test_hostile_identifiers_are_refused(self, ident):
        with pytest.raises(ValueError, match="Invalid GitHub repository identifier"):
            parse_github_repo(ident)

    @pytest.mark.parametrize(
        "ident,owner,name",
        [
            ("IkarusAILabs/OpenPulse", "IkarusAILabs", "OpenPulse"),
            ("https://github.com/owner/repo.js/tree/main", "owner", "repo.js"),
            ("https://github.com/owner/repo.git", "owner", "repo"),
            ("git@github.com:my-org/my_repo.git", "my-org", "my_repo"),
        ],
    )
    def test_real_identifiers_still_parse(self, ident, owner, name):
        repo = parse_github_repo(ident)
        assert (repo.owner, repo.name) == (owner, name)


class TestIsDependencyFile:
    def test_manifests(self):
        for fname in [
            "requirements.txt",
            "pyproject.toml",
            "pom.xml",
            "go.mod",
            "Cargo.toml",
            "composer.json",
            "build.gradle",
            "build.gradle.kts",
            "Package.swift",
            "my.csproj",
        ]:
            is_supported, ftype = _is_dependency_file(fname)
            assert is_supported is True
            assert ftype == "manifest"

    def test_lockfiles(self):
        for fname in [
            "package-lock.json",
            "poetry.lock",
            "Cargo.lock",
            "composer.lock",
            "packages.lock.json",
            "go.sum",
        ]:
            is_supported, ftype = _is_dependency_file(fname)
            assert is_supported is True
            assert ftype == "lockfile"

    def test_sboms(self):
        for fname in ["sbom.json", "cyclonedx.json", "spdx.json"]:
            is_supported, ftype = _is_dependency_file(fname)
            assert is_supported is True
            assert ftype == "sbom"

    def test_inventories(self):
        for fname in ["images.txt", "inventory.txt", "images.yaml", "inventory.yaml"]:
            is_supported, ftype = _is_dependency_file(fname)
            assert is_supported is True
            assert ftype == "inventory"

    def test_unsupported(self):
        is_supported, ftype = _is_dependency_file("random.txt")
        assert is_supported is False
        assert ftype is None


class TestDeduplicateDependencies:
    def test_deduplicate_packages(self):
        deps = [
            {"kind": "package", "package": "django", "ecosystem": "PyPI", "version": "4.2.7"},
            {"kind": "package", "package": "django", "ecosystem": "PyPI", "version": "4.2.7"},
            {"kind": "package", "package": "requests", "ecosystem": "PyPI", "version": "2.31.0"},
        ]
        result = deduplicate_dependencies(deps)
        assert len(result) == 2
        assert result[0]["package"] == "django"
        assert result[1]["package"] == "requests"

    def test_deduplicate_images(self):
        deps = [
            {"kind": "image", "ref": "docker.io/redis:7.2"},
            {"kind": "image", "ref": "docker.io/redis:7.2"},
            {"kind": "image", "ref": "docker.io/postgres:15"},
        ]
        result = deduplicate_dependencies(deps)
        assert len(result) == 2

    def test_merge_paths(self):
        deps = [
            {
                "kind": "package",
                "package": "django",
                "ecosystem": "PyPI",
                "version": "4.2.7",
                "path": "requirements.txt",
            },
            {
                "kind": "package",
                "package": "django",
                "ecosystem": "PyPI",
                "version": "4.2.7",
                "path": "pyproject.toml",
            },
        ]
        result = deduplicate_dependencies(deps)
        assert len(result) == 1
        paths = result[0].get("_source_paths", [])
        assert "requirements.txt" in paths
        assert "pyproject.toml" in paths


class TestGetGitHubToken:
    def test_cli_token_priority(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "env_token")
        assert get_github_token(cli_token="cli_token") == "cli_token"

    def test_env_token(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "env_token")
        monkeypatch.delenv("GH_TOKEN", raising=False)
        assert get_github_token(cli_token=None) == "env_token"

    def test_token_file_takes_priority_over_environment(self, monkeypatch, tmp_path):
        token_file = tmp_path / "github-token"
        token_file.write_text("file_token\n", encoding="utf-8")
        monkeypatch.setenv("GITHUB_TOKEN", "env_token")

        assert get_github_token(token_file=str(token_file)) == "file_token"

    def test_cli_token_takes_priority_over_token_file(self, tmp_path):
        token_file = tmp_path / "github-token"
        token_file.write_text("file_token\n", encoding="utf-8")

        assert get_github_token("cli_token", str(token_file)) == "cli_token"

    def test_token_file_with_utf8_bom_yields_a_clean_token(self, tmp_path):
        """Regression: Notepad's BOM survived strip() and made the
        Authorization header unencodable (every inspection FAILED)."""
        import httpx

        from core.github_reader import _headers

        token_file = tmp_path / "github-token"
        token_file.write_bytes(b"\xef\xbb\xbffile_token\r\n")

        token = get_github_token(token_file=str(token_file))

        assert token == "file_token"
        httpx.Client(headers=_headers(token)).close()

    def test_token_file_rejects_more_than_4_kib(self, tmp_path):
        token_file = tmp_path / "github-token"
        token_file.write_bytes(b"x" * 4097)

        with pytest.raises(ValueError, match="limit 4096"):
            get_github_token(token_file=str(token_file))

    def test_token_file_skips_leading_blank_lines(self, tmp_path):
        """#138: secret-manager templates may write a blank first line."""
        token_file = tmp_path / "github-token"
        token_file.write_text("\nghp_abc\n", encoding="utf-8")
        assert get_github_token(token_file=str(token_file)) == "ghp_abc"

    def test_token_file_with_two_tokens_is_refused(self, tmp_path):
        token_file = tmp_path / "github-token"
        token_file.write_text("ghp_a\nghp_b\n", encoding="utf-8")
        with pytest.raises(ValueError, match="more than one") as exc:
            get_github_token(token_file=str(token_file))
        assert "ghp_a" not in str(exc.value) and "ghp_b" not in str(exc.value)

    @pytest.mark.parametrize(
        "content",
        ["ghp_secret part\n", "ghp_sécret\n", "ghp_tab\tsecret\n", "", "\n  \n"],
        ids=["inner-space", "non-ascii", "control", "empty", "blank-lines"],
    )
    def test_malformed_token_files_never_echo_the_token(self, tmp_path, content):
        token_file = tmp_path / "github-token"
        token_file.write_text(content, encoding="utf-8")
        with pytest.raises(ValueError) as exc:
            get_github_token(token_file=str(token_file))
        assert "secret" not in str(exc.value)
        assert "GitHub token file" in str(exc.value)

    def test_token_file_read_is_bounded_by_the_shared_helper(self, tmp_path, monkeypatch):
        """#138: one bounded-read policy, core.bounded_io, not a second copy."""
        from core import github_reader

        seen = []

        def fake_read_bytes(path, limit, label):
            seen.append((limit, label))
            return b"ghp_ok\n"

        monkeypatch.setattr(github_reader, "read_bytes", fake_read_bytes)
        assert get_github_token(token_file=str(tmp_path / "t")) == "ghp_ok"
        assert seen == [(github_reader.MAX_GITHUB_TOKEN_FILE_BYTES, "GitHub token file")]

    def test_gh_token_fallback(self, monkeypatch):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.setenv("GH_TOKEN", "gh_token")
        assert get_github_token(cli_token=None) == "gh_token"

    def test_no_token(self, monkeypatch):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.delenv("GH_TOKEN", raising=False)
        assert get_github_token(cli_token=None) is None


# Integration tests would require network access - using fixtures instead
# These would be in a separate test file that requires network


class TestGitHubRepositoryIntegration:
    def _patch_common(self, monkeypatch, tree, blobs):
        from core import github_reader

        monkeypatch.setattr(
            github_reader,
            "_get_repo_revision",
            lambda repo, token, timeout: ("main", "abc123"),
        )
        monkeypatch.setattr(
            github_reader,
            "_get_repo_tree",
            lambda repo, token, revision, timeout=30.0: tree,
        )
        monkeypatch.setattr(
            github_reader,
            "_get_blob_content",
            lambda repo, blob_sha, token, timeout=30.0: blobs.get(blob_sha, (None, None)),
        )

    def test_repository_revision_and_manifest_converge(self, monkeypatch):
        """Exercise the complete adapter path without network access."""
        self._patch_common(
            monkeypatch,
            tree=[
                {"type": "blob", "path": "requirements.txt", "size": 20, "sha": "file1"},
                {
                    "type": "blob",
                    "path": "packages/app/requirements.txt",
                    "size": 20,
                    "sha": "file2",
                },
                {
                    "type": "blob",
                    "path": "node_modules/x/package-lock.json",
                    "size": 10,
                    "sha": "skip",
                },
            ],
            blobs={
                "file1": ("requests==2.32.0\n", None),
                "file2": ("requests==2.32.0\n", None),
            },
        )

        deps, skipped, errors = read_github_repo("owner/repo")

        assert not errors
        assert not skipped
        assert len(deps) == 1
        assert deps[0]["package"] == "requests"
        assert deps[0]["version"] == "2.32.0"
        assert deps[0]["repository"] == "owner/repo"
        assert deps[0]["repository_branch"] == "main"
        assert deps[0]["repository_commit"] == "abc123"
        assert deps[0]["path"] in {"requirements.txt", "packages/app/requirements.txt"}
        assert deps[0]["inspection_coverage"] == COVERAGE_COMPLETE

    def test_empty_supported_files_is_distinct_from_fetch_failure(self, monkeypatch):
        self._patch_common(monkeypatch, tree=[], blobs={})

        deps, skipped, errors = read_github_repo("owner/repo")

        assert deps == []
        assert not errors
        assert "inspected successfully" in skipped[0]

    def test_tree_limit_is_reported_as_error(self, monkeypatch):
        from core import github_reader

        self._patch_common(
            monkeypatch,
            tree=[
                {"type": "blob", "path": f"f{i}.txt", "size": 1, "sha": f"s{i}"}
                for i in range(github_reader.MAX_TREE_ENTRIES + 1)
            ],
            blobs={},
        )

        deps, skipped, errors = read_github_repo("owner/repo")

        assert deps == []
        assert skipped == []
        assert errors
        assert "tree exceeds" in errors[0]["safe_message"]

    def test_head_moving_between_tree_and_fetch_still_uses_tree_sha(self, monkeypatch):
        """F1: content is fetched by the tree's blob SHA, not a mutable ref."""
        calls = []
        from core import github_reader

        monkeypatch.setattr(
            github_reader,
            "_get_repo_revision",
            lambda repo, token, timeout: ("main", "commit-at-tree"),
        )
        monkeypatch.setattr(
            github_reader,
            "_get_repo_tree",
            lambda repo, token, revision, timeout=30.0: [
                {"type": "blob", "path": "requirements.txt", "size": 20, "sha": "blob-pinned"}
            ],
        )

        def fake_blob(repo, blob_sha, token, timeout=30.0):
            calls.append(blob_sha)
            return "requests==2.32.0\n", None

        monkeypatch.setattr(github_reader, "_get_blob_content", fake_blob)

        inspection = inspect_github_repo("owner/repo")

        assert calls == ["blob-pinned"]
        assert inspection.commit == "commit-at-tree"
        assert inspection.coverage == COVERAGE_COMPLETE
        assert inspection.dependencies[0]["repository_commit"] == "commit-at-tree"

    def test_large_lockfile_is_read_not_silently_empty(self, monkeypatch):
        """F2: a 2 MB lockfile must parse, not become 'no dependencies'."""
        import json

        packages = {
            f"node_modules/pkg{i}": {
                "version": "1.0.0",
                "resolved": "https://registry.npmjs.org/x",
                "integrity": "sha512-AAAA",
            }
            for i in range(25_000)
        }
        content = json.dumps({"name": "app", "lockfileVersion": 3, "packages": packages})
        assert len(content.encode()) > 2 * 1024 * 1024

        self._patch_common(
            monkeypatch,
            tree=[
                {
                    "type": "blob",
                    "path": "package-lock.json",
                    "size": len(content),
                    "sha": "big-lock",
                }
            ],
            blobs={"big-lock": (content, None)},
        )

        inspection = inspect_github_repo("owner/repo")

        assert inspection.coverage == COVERAGE_COMPLETE
        assert len(inspection.dependencies) == 25_000

    @pytest.mark.parametrize(
        "path,fixture",
        [
            ("sbom.json", "data/fixtures/sbom/cyclonedx.json"),
            ("spdx.json", "data/fixtures/sbom/spdx.json"),
        ],
    )
    def test_repository_sboms_are_ingested(self, monkeypatch, path, fixture):
        """Regression: SBOM blobs were handed to the path readers as a dict
        (TypeError), so every repository SBOM degraded to PARTIAL."""
        from core.sbom_reader import read_sbom, read_spdx

        with open(fixture, encoding="utf-8") as f:
            content = f.read()
        expected, _ = (read_spdx if "spdx" in path else read_sbom)(fixture)
        assert expected
        self._patch_common(
            monkeypatch,
            tree=[{"type": "blob", "path": path, "size": len(content), "sha": "bom"}],
            blobs={"bom": (content, None)},
        )

        inspection = inspect_github_repo("owner/repo")

        assert inspection.coverage == COVERAGE_COMPLETE
        deps = inspection.dependencies
        got = {(d.get("package") or d.get("ref"), d.get("version")) for d in deps}
        want = {(d.get("package") or d.get("ref"), d.get("version")) for d in expected}
        assert got == want
        assert all(d["path"] == path for d in inspection.dependencies)

    def test_oversized_repository_sbom_is_partial_not_empty(self, monkeypatch):
        from core import github_reader

        monkeypatch.setattr(github_reader, "MAX_SBOM_BYTES", 10)
        content = '{"bomFormat": "CycloneDX", "specVersion": "1.5", "components": []}'
        self._patch_common(
            monkeypatch,
            tree=[{"type": "blob", "path": "sbom.json", "size": len(content), "sha": "bom"}],
            blobs={"bom": (content, None)},
        )

        inspection = inspect_github_repo("owner/repo")

        assert inspection.coverage == COVERAGE_PARTIAL
        assert any("limit" in r for r in inspection.coverage_reasons + inspection.skipped)

    def test_truncated_tree_reports_partial(self, monkeypatch):
        self._patch_common(
            monkeypatch,
            tree=[
                {"type": "blob", "path": "requirements.txt", "size": 20, "sha": "file1"},
                {"_openpulse_tree_truncated": True},
            ],
            blobs={"file1": ("requests==2.32.0\n", None)},
        )

        inspection = inspect_github_repo("owner/repo")

        assert inspection.coverage == COVERAGE_PARTIAL
        assert any("truncated" in reason for reason in inspection.coverage_reasons)
        assert inspection.dependencies[0]["inspection_coverage"] == COVERAGE_PARTIAL

    def test_oversized_file_does_not_use_up_the_budget(self, monkeypatch):
        """#103: one lockfile just under the total budget used to leave every
        other manifest uninspected. It is now skipped on its own."""
        from core.github_reader import MAX_DISCOVERED_BYTES

        self._patch_common(
            monkeypatch,
            tree=[
                {
                    "type": "blob",
                    "path": "big/package-lock.json",
                    "size": MAX_DISCOVERED_BYTES - 1,
                    "sha": "big",
                },
                {"type": "blob", "path": "svc0/requirements.txt", "size": 20, "sha": "file1"},
                {"type": "blob", "path": "svc1/requirements.txt", "size": 20, "sha": "file2"},
            ],
            blobs={
                "file1": ("requests==2.32.0\n", None),
                "file2": ("flask==3.0.0\n", None),
            },
        )

        inspection = inspect_github_repo("owner/repo")

        assert inspection.coverage == COVERAGE_PARTIAL
        assert len(inspection.coverage_reasons) == 1
        assert "big/package-lock.json" in inspection.coverage_reasons[0]
        assert "inspection limit" in inspection.coverage_reasons[0]
        assert {d["package"] for d in inspection.dependencies} == {"requests", "flask"}

    def test_repository_budget_still_reports_its_own_reason(self, monkeypatch):
        from core.github_reader import MAX_BLOB_BYTES

        size = MAX_BLOB_BYTES  # each file is allowed; three exceed the budget
        self._patch_common(
            monkeypatch,
            tree=[
                {"type": "blob", "path": f"svc{i}/requirements.txt", "size": size, "sha": f"f{i}"}
                for i in range(3)
            ],
            blobs={f"f{i}": ("requests==2.32.0\n", None) for i in range(3)},
        )

        inspection = inspect_github_repo("owner/repo")

        assert inspection.coverage == COVERAGE_PARTIAL
        assert any(
            "svc2/requirements.txt" in r and "repository size cap" in r
            for r in inspection.coverage_reasons
        )
        assert not any("inspection limit" in r for r in inspection.coverage_reasons)

    def test_fetch_failure_is_partial_not_zero_dependencies(self, monkeypatch):
        """A failed fetch must never look like a clean, empty inspection."""
        from collectors.errors import as_error

        error = as_error("github_repo", Exception("boom"), context="get_blob")
        self._patch_common(
            monkeypatch,
            tree=[
                {"type": "blob", "path": "requirements.txt", "size": 20, "sha": "file1"},
                {"type": "blob", "path": "pyproject.toml", "size": 20, "sha": "file2"},
            ],
            blobs={"file1": (None, error), "file2": ("requests==2.32.0\n", None)},
        )

        inspection = inspect_github_repo("owner/repo")

        assert inspection.coverage == COVERAGE_PARTIAL
        assert any("requirements.txt" in reason for reason in inspection.coverage_reasons)
        assert len(inspection.dependencies) == 1
        assert inspection.dependencies[0]["inspection_coverage"] == COVERAGE_PARTIAL

    def test_no_dependencies_never_returned_on_revision_failure(self, monkeypatch):
        from collectors.errors import as_error

        error = as_error("github_repo", Exception("not found"), context="get_repo_revision")
        from core import github_reader

        monkeypatch.setattr(
            github_reader,
            "_get_repo_revision",
            lambda repo, token, timeout: [error],
        )

        inspection = inspect_github_repo("owner/repo")

        assert inspection.coverage == COVERAGE_FAILED
        assert inspection.errors


class TestUnsupportedDependencyFiles:
    """S1: a recognised file OpenPulse cannot read is never dropped silently."""

    def _inspect(self, monkeypatch, paths, blobs=None):
        from core import github_reader

        tree = [
            {"type": "blob", "path": p, "size": 20, "sha": f"sha-{i}"} for i, p in enumerate(paths)
        ]
        contents = blobs or {}
        monkeypatch.setattr(
            github_reader,
            "_get_repo_revision",
            lambda repo, token, timeout: ("main", "abc123"),
        )
        monkeypatch.setattr(
            github_reader,
            "_get_repo_tree",
            lambda repo, token, revision, timeout=30.0: tree,
        )
        by_sha = {f"sha-{i}": contents[p] for i, p in enumerate(paths) if p in contents}
        monkeypatch.setattr(
            github_reader,
            "_get_blob_content",
            lambda repo, blob_sha, token, timeout=30.0: (by_sha.get(blob_sha), None),
        )
        return inspect_github_repo("owner/repo")

    def test_reported_case_is_partial_not_complete(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch,
            ["requirements.txt", "gradle.lockfile", "bun.lockb", "requirements-dev.txt"],
            blobs={
                "requirements.txt": "requests==2.32.0\n",
                "requirements-dev.txt": "-r requirements.txt\npytest==8.0\n",
            },
        )

        assert inspection.coverage == COVERAGE_PARTIAL
        for name in ("gradle.lockfile", "bun.lockb"):
            assert any(
                r.startswith(f"{name}: dependency file not supported")
                for r in inspection.coverage_reasons
            ), name
        # S2: the requirements variant is read, not reported.
        assert not any(r.startswith("requirements-dev.txt") for r in inspection.coverage_reasons)
        assert sorted(d["package"] for d in inspection.dependencies) == ["pytest", "requests"]
        assert inspection.dependencies[0]["inspection_coverage"] == COVERAGE_PARTIAL

    @pytest.mark.parametrize("name", ["pylock.toml", "pylock.dev.toml"])
    def test_a_pylock_is_reported_not_inspected(self, monkeypatch, name):
        inspection = self._inspect(
            monkeypatch,
            ["requirements.txt", name],
            blobs={"requirements.txt": "requests==2.32.0\n"},
        )

        assert inspection.coverage == COVERAGE_PARTIAL
        assert any(
            r.startswith(f"{name}: dependency file not supported")
            for r in inspection.coverage_reasons
        )

    def test_a_repo_whose_only_lockfile_is_uv_lock_is_complete(self, monkeypatch):
        with open("data/fixtures/lockfiles/uv.lock", encoding="utf-8") as f:
            lock = f.read()
        inspection = self._inspect(monkeypatch, ["uv.lock"], blobs={"uv.lock": lock})

        assert inspection.coverage == COVERAGE_COMPLETE
        assert sorted(d["package"] for d in inspection.dependencies) == ["celery", "django"]

    @pytest.mark.parametrize("paths", [["Pipfile.lock"], ["Pipfile", "Pipfile.lock"]])
    def test_pipfile_lock_repository_is_complete(self, monkeypatch, paths):
        with open("data/fixtures/lockfiles/Pipfile.lock", encoding="utf-8") as f:
            lock = f.read()
        inspection = self._inspect(monkeypatch, paths, blobs={"Pipfile.lock": lock})

        assert inspection.coverage == COVERAGE_COMPLETE
        assert sorted(d["package"] for d in inspection.dependencies) == ["pytest", "requests"]

    def test_npm_shrinkwrap_repository_is_complete(self, monkeypatch):
        blobs = {"npm-shrinkwrap.json": self._npm_lock("4.17.20")}
        inspection = self._inspect(monkeypatch, ["package.json", *blobs], blobs=blobs)
        assert inspection.coverage == COVERAGE_COMPLETE
        assert [(d["package"], d["version"]) for d in inspection.dependencies] == [
            ("lodash", "4.17.20")
        ]

    def test_both_npm_lockfiles_are_read(self, monkeypatch):
        """npm 11 uses the shrinkwrap file, npm 12 the other: neither is left out."""
        blobs = {
            "npm-shrinkwrap.json": self._npm_lock("4.17.20"),
            "package-lock.json": self._npm_lock("4.17.21"),
        }
        inspection = self._inspect(monkeypatch, ["package.json", *blobs], blobs=blobs)
        assert inspection.coverage == COVERAGE_COMPLETE
        assert sorted((d["version"], d["path"]) for d in inspection.dependencies) == [
            ("4.17.20", "npm-shrinkwrap.json"),
            ("4.17.21", "package-lock.json"),
        ]

    def test_an_unreadable_shrinkwrap_beside_a_good_lockfile_is_partial(self, monkeypatch):
        blobs = {"npm-shrinkwrap.json": "{", "package-lock.json": self._npm_lock("4.17.21")}
        inspection = self._inspect(monkeypatch, ["package.json", *blobs], blobs=blobs)
        assert inspection.coverage == COVERAGE_PARTIAL
        assert len(inspection.dependencies) == 1

    @staticmethod
    def _npm_lock(version):
        packages = {"": {}, "node_modules/lodash": {"version": version}}
        return json.dumps({"lockfileVersion": 3, "packages": packages})

    @pytest.mark.parametrize("paths", [["pnpm-lock.yaml"], ["package.json", "pnpm-lock.yaml"]])
    def test_pnpm_lock_repository_is_complete(self, monkeypatch, paths):
        lock = (
            "lockfileVersion: '9.0'\n"
            "packages:\n"
            "  is-number@7.0.0:\n"
            "    resolution: {integrity: sha512-digest}\n"
        )
        inspection = self._inspect(monkeypatch, paths, blobs={"pnpm-lock.yaml": lock})
        assert inspection.coverage == COVERAGE_COMPLETE
        assert [(d["package"], d["version"]) for d in inspection.dependencies] == [
            ("is-number", "7.0.0"),
        ]

    @pytest.mark.parametrize(
        "path",
        [
            "Pipfile",
            "bun.lockb",
            "gradle.lockfile",
            "environment.yml",
            "setup.py",
            "setup.cfg",
            "services/api/package.json",
        ],
    )
    def test_only_unsupported_file_is_partial(self, monkeypatch, path):
        inspection = self._inspect(monkeypatch, [path])

        assert inspection.coverage == COVERAGE_PARTIAL
        assert inspection.dependencies == []
        assert inspection.coverage_reasons
        assert inspection.coverage_reasons[0].startswith(f"{path}: dependency file not supported")

    @pytest.mark.parametrize(
        "name",
        [
            "Gemfile",
            "Gemfile.lock",
            "gems.locked",
            "mix.exs",
            "mix.lock",
            "pubspec.yaml",
            "pubspec.lock",
            "App.fsproj",
            "App.vbproj",
            "packages.config",
            "Directory.Packages.props",
            "libs.versions.toml",
            "build.sbt",
            "Package.resolved",
            "Podfile.lock",
            "deno.lock",
            "pdm.lock",
            "pixi.lock",
            "conda-lock.yml",
            "requirements.in",
            "conanfile.txt",
            "vcpkg.json",
            "renv.lock",
            "Chart.yaml",
            "Chart.lock",
        ],
    )
    @pytest.mark.parametrize("directory", ["", "services/web/"])
    def test_an_unread_dependency_file_is_named(self, monkeypatch, directory, name):
        """#470: a readable file elsewhere does not make the repository COMPLETE."""
        path = f"{directory}{name}"
        inspection = self._inspect(
            monkeypatch,
            ["api/requirements.txt", path],
            blobs={"api/requirements.txt": "requests==2.32.0\n"},
        )

        assert inspection.coverage == COVERAGE_PARTIAL
        assert inspection.coverage_reasons == [
            f"{path}: dependency file not supported; its dependencies were not inspected"
        ]
        assert [d["package"] for d in inspection.dependencies] == ["requests"]
        recognised = inspection.scope["recognised_not_read"]
        assert any(fnmatchcase(name, pattern) for pattern in recognised)

    @pytest.mark.parametrize(
        ("manifest", "lockfile"),
        [
            ("Gemfile", "Gemfile.lock"),
            ("mix.exs", "mix.lock"),
            ("pubspec.yaml", "pubspec.lock"),
            ("Chart.yaml", "Chart.lock"),
        ],
    )
    def test_a_manifest_and_its_lockfile_are_one_gap(self, monkeypatch, manifest, lockfile):
        paths = [f"app/{manifest}", f"app/{lockfile}", f"other/{manifest}"]
        inspection = self._inspect(monkeypatch, paths)

        assert inspection.coverage == COVERAGE_PARTIAL
        assert [r.partition(":")[0] for r in inspection.coverage_reasons] == [
            f"app/{lockfile}",
            f"other/{manifest}",
        ]

    def test_requirements_in_is_covered_by_the_requirements_txt_beside_it(self, monkeypatch):
        blobs = {"api/requirements.txt": "requests==2.32.0\n"}
        inspection = self._inspect(monkeypatch, ["api/requirements.in", *blobs], blobs=blobs)
        assert inspection.coverage == COVERAGE_COMPLETE
        assert not inspection.coverage_reasons

        elsewhere = self._inspect(monkeypatch, ["requirements.in", *blobs], blobs=blobs)
        assert elsewhere.coverage == COVERAGE_PARTIAL

    def test_check_names_the_unread_file_and_can_fail_on_it(self, monkeypatch):
        """#470's example, through the command line."""
        self._inspect(
            monkeypatch,
            ["requirements.txt", "Gemfile", "Gemfile.lock"],
            blobs={"requirements.txt": "django==4.2\n"},
        )
        args = ["check", "--github-repo", "owner/repo", "--replay"]
        args += ["--event", "data/fixtures/django-eol/event.json"]

        out = CliRunner().invoke(cli, args)
        assert out.exit_code == 0, out.output
        assert "PARTIAL" in out.output
        assert "Gemfile.lock: dependency file not supported" in out.output

        assert CliRunner().invoke(cli, [*args, "--fail-on-partial"]).exit_code == 1

    def test_package_json_beside_package_lock_is_covered(self, monkeypatch):
        lock = (
            '{"lockfileVersion": 3, "packages": {"": {}, '
            '"node_modules/left-pad": {"version": "1.3.0"}}}'
        )
        inspection = self._inspect(
            monkeypatch,
            ["web/package.json", "web/package-lock.json"],
            blobs={"web/package-lock.json": lock},
        )

        assert inspection.coverage == COVERAGE_COMPLETE
        assert not inspection.coverage_reasons

    def test_package_json_beside_yarn_lock_is_covered(self, monkeypatch):
        with open("data/fixtures/lockfiles/yarn-berry.lock", encoding="utf-8") as f:
            lock = f.read()
        inspection = self._inspect(
            monkeypatch,
            ["web/package.json", "web/yarn.lock"],
            blobs={"web/yarn.lock": lock},
        )

        assert inspection.coverage == COVERAGE_COMPLETE
        assert sorted((d["package"], d["version"]) for d in inspection.dependencies) == [
            ("@scope/pkg", "1.2.3"),
            ("lodash", "4.17.21"),
        ]

    def test_package_lock_elsewhere_does_not_cover_package_json(self, monkeypatch):
        inspection = self._inspect(monkeypatch, ["package-lock.json", "web/package.json"])

        assert any(r.startswith("web/package.json:") for r in inspection.coverage_reasons)
        assert inspection.coverage != COVERAGE_COMPLETE

    def test_unrelated_and_vendored_files_stay_quiet(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch,
            [
                "README.md",
                "docs/notes.txt",
                "node_modules/x/yarn.lock",
                ".venv/lib/setup.py",
            ],
        )

        assert inspection.coverage == COVERAGE_COMPLETE
        assert not inspection.coverage_reasons


class TestPathSafety:
    def test_accepts_normal_paths(self):
        assert _safe_repo_path("requirements.txt")
        assert _safe_repo_path("packages/app/requirements.txt")

    def test_rejects_traversal_and_absolute(self):
        assert not _safe_repo_path("../evil/requirements.txt")
        assert not _safe_repo_path("a/../../evil")
        assert not _safe_repo_path("/etc/passwd")
        assert not _safe_repo_path("C:/Windows/requirements.txt")
        assert not _safe_repo_path("packages\\app\\requirements.txt")


class TestGitBlobSha:
    def test_matches_git_object_id(self):
        # echo -n 'hi' | git hash-object --stdin
        assert _git_blob_sha1(b"hi\n") == "45b983be36b73c0788dc9cbcb76cbb80fc7bb057"


class TestRequirementsVariants:
    """S2 (v0.18.0): requirements variants are read, and their includes are accounted for."""

    _inspect = TestUnsupportedDependencyFiles._inspect

    @pytest.mark.parametrize(
        "path",
        [
            "requirements-dev.txt",
            "requirements_test.txt",
            "constraints.txt",
            "constraints-py311.txt",
            "requirements/base.txt",
            "services/api/requirements/prod.txt",
        ],
    )
    def test_a_variant_is_read_and_complete(self, monkeypatch, path):
        inspection = self._inspect(monkeypatch, [path], blobs={path: "django==4.2\n"})

        assert inspection.coverage == COVERAGE_COMPLETE, inspection.coverage_reasons
        assert [(d["package"], d["version"], d["path"]) for d in inspection.dependencies] == [
            ("django", "4.2", path)
        ]

    def test_a_file_of_only_includes_and_ranges_is_read_not_refused(self, monkeypatch):
        """No pinned line: the format is known from the name, never guessed."""
        inspection = self._inspect(
            monkeypatch,
            ["requirements.txt", "requirements-dev.txt"],
            blobs={
                "requirements.txt": "django==4.2\n",
                "requirements-dev.txt": "-r requirements.txt\npytest>=8\n",
            },
        )

        assert inspection.coverage == COVERAGE_COMPLETE, inspection.coverage_reasons
        assert any(s.startswith("requirements-dev.txt: line 2") for s in inspection.skipped)

    def test_an_include_that_was_inspected_keeps_coverage_complete(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch,
            ["requirements/base.txt", "requirements/dev.txt", "constraints.txt"],
            blobs={
                "requirements/base.txt": "-c ../constraints.txt\ndjango==4.2\n",
                "requirements/dev.txt": "-r base.txt\n--requirement=base.txt\npytest==8.0\n",
                "constraints.txt": "django==4.2\n",
            },
        )

        assert inspection.coverage == COVERAGE_COMPLETE, inspection.coverage_reasons

    def test_an_include_that_was_not_inspected_makes_coverage_partial(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch,
            ["requirements.txt"],
            blobs={"requirements.txt": "-r deps/prod.txt\ndjango==4.2\n"},
        )

        assert inspection.coverage == COVERAGE_PARTIAL
        assert inspection.coverage_reasons == [
            "requirements.txt: includes deps/prod.txt (-r/-c), which was not inspected; "
            "its dependencies were not inspected"
        ]
        assert inspection.dependencies[0]["inspection_coverage"] == COVERAGE_PARTIAL

    @pytest.mark.parametrize(
        "line",
        ["-r https://example.com/r.txt", "-r ../../outside.txt", "-c /etc/constraints.txt"],
    )
    def test_an_include_outside_the_repository_makes_coverage_partial(self, monkeypatch, line):
        inspection = self._inspect(
            monkeypatch,
            ["requirements-dev.txt"],
            blobs={"requirements-dev.txt": f"{line}\npytest==8.0\n"},
        )

        assert inspection.coverage == COVERAGE_PARTIAL
        assert inspection.coverage_reasons == [
            "requirements-dev.txt: includes a requirements file outside the repository "
            "(-r/-c); its dependencies were not inspected"
        ]

    def test_other_text_files_are_not_dependency_files(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch,
            ["requirements.txt", "docs/notes.txt", "requirements.in"],
            blobs={"requirements.txt": "django==4.2\n"},
        )

        assert inspection.coverage == COVERAGE_COMPLETE
        assert [d["path"] for d in inspection.dependencies] == ["requirements.txt"]


class TestIssue153ContentReads:
    """The review's items 2 and 3: real names and a covered composer.json."""

    _inspect = TestUnsupportedDependencyFiles._inspect

    def test_the_real_name_reaches_the_manifest_reader(self):
        from core.github_reader import read_manifest_from_content

        # The temp copy is named `tmpab12cdbuild.gradle`; the refusal must
        # still name Gradle rather than fall through to "no markers".
        with pytest.raises(ValueError, match="Gradle build script"):
            read_manifest_from_content("plugins { id 'java' }\n", "app/build.gradle")

    def test_a_gradle_script_in_a_repository_keeps_its_specific_reason(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch, ["build.gradle"], blobs={"build.gradle": "plugins { id 'java' }\n"}
        )

        assert inspection.coverage == COVERAGE_PARTIAL
        assert any("Gradle build script" in r for r in inspection.coverage_reasons), (
            inspection.coverage_reasons
        )

    def test_a_php_repository_with_composer_lock_inspects_complete(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch,
            ["composer.json", "composer.lock"],
            blobs={
                "composer.json": '{"require": {"monolog/monolog": "^2.0"}}',
                "composer.lock": json.dumps(
                    {
                        "content-hash": "2b6dbdf3408f6dcf7f53a473f324ad72",
                        "packages": [{"name": "monolog/monolog", "version": "2.9.1"}],
                    }
                ),
            },
        )

        assert inspection.coverage == COVERAGE_COMPLETE, inspection.coverage_reasons
        assert [(d["package"], d["version"]) for d in inspection.dependencies] == [
            ("monolog/monolog", "2.9.1")
        ]


GO_SUM = (
    "github.com/pkg/errors v0.8.0 h1:WdK/asTD0HN+q6hsWO3/vpuAkAr+tw6aNJNDFFf0+qw=\n"
    "github.com/pkg/errors v0.9.1 h1:FEBLx1zS214owpjy7qsBeixbURkuhQAwrK5UwLGTwt4=\n"
    "github.com/pkg/errors v0.9.1/go.mod h1:bwawxfHBFNV+L2hUp1rHADufV3IMtnDRdf1r5NINEl0=\n"
)


class TestGoSum:
    """go.sum is a list of checksums: covered by go.mod or not, never dependencies (#454)."""

    _inspect_tree = TestUnsupportedDependencyFiles._inspect

    def _inspect(self, monkeypatch, files):
        return self._inspect_tree(monkeypatch, list(files), blobs=files)

    def _go_mod(self, go_line, more=""):
        return (
            f"module example.com/app\n\n{go_line}\n\nrequire github.com/pkg/errors v0.9.1\n{more}"
        )

    @pytest.mark.parametrize(
        "go_line",
        ["go 1.17", "go 1.21.0", "go 1.23rc1", 'go "1.22"', "go 1.22 // newest", "go 2.0"],
    )
    def test_go_mod_that_lists_every_module_covers_go_sum(self, monkeypatch, go_line):
        inspection = self._inspect(
            monkeypatch, {"svc/go.mod": self._go_mod(go_line), "svc/go.sum": GO_SUM}
        )

        assert inspection.coverage == COVERAGE_COMPLETE, inspection.coverage_reasons
        assert [(d["package"], d["version"], d["path"]) for d in inspection.dependencies] == [
            ("github.com/pkg/errors", "v0.9.1", "svc/go.mod")
        ]

    @pytest.mark.parametrize(
        "go_line, found",
        [
            ("go 1.16", "`go 1.16`"),
            ("go 1.9", "`go 1.9`"),
            ("", "no `go` line"),
            ("// go 1.22", "no `go` line"),
        ],
    )
    def test_an_older_go_mod_can_leave_modules_out(self, monkeypatch, go_line, found):
        inspection = self._inspect(monkeypatch, {"go.mod": self._go_mod(go_line), "go.sum": GO_SUM})

        assert inspection.coverage == COVERAGE_PARTIAL
        (reason,) = inspection.coverage_reasons
        assert reason.startswith("go.sum: ") and found in reason
        assert [d["version"] for d in inspection.dependencies] == ["v0.9.1"]

    @pytest.mark.parametrize(
        "replace",
        [
            "replace github.com/pkg/errors => github.com/fork/errors v1.0.0\n",
            "replace (\n\tgithub.com/pkg/errors v0.9.1 => github.com/pkg/errors v0.8.0 // old\n)\n",
        ],
    )
    def test_a_replacement_module_is_not_inspected(self, monkeypatch, replace):
        inspection = self._inspect(
            monkeypatch, {"go.mod": self._go_mod("go 1.22", replace), "go.sum": GO_SUM}
        )

        assert inspection.coverage == COVERAGE_PARTIAL
        (reason,) = inspection.coverage_reasons
        assert "replaces 1 module(s) with another module" in reason

    @pytest.mark.parametrize("target", ["./errors", "../errors", "/src/errors", '"../my errors"'])
    def test_a_replacement_folder_is_covered(self, monkeypatch, target):
        go_mod = self._go_mod("go 1.22", f"replace github.com/pkg/errors => {target}\n")
        inspection = self._inspect(monkeypatch, {"go.mod": go_mod, "go.sum": GO_SUM})

        assert inspection.coverage == COVERAGE_COMPLETE, inspection.coverage_reasons

    @pytest.mark.parametrize("other", [{}, {"api/go.mod": None}])
    def test_go_sum_without_go_mod_beside_it(self, monkeypatch, other):
        files = {path: self._go_mod("go 1.22") for path in other}
        inspection = self._inspect(monkeypatch, {**files, "go.sum": GO_SUM})

        assert inspection.coverage == COVERAGE_PARTIAL
        (reason,) = inspection.coverage_reasons
        assert reason.startswith("go.sum: no go.mod beside it was inspected")
        assert all(d["path"] == "api/go.mod" for d in inspection.dependencies)

    def test_a_go_mod_that_cannot_be_read_stays_partial(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch, {"go.mod": "module example.com/app\n\ngo 1.22\n", "go.sum": GO_SUM}
        )

        assert inspection.coverage == COVERAGE_PARTIAL
        assert inspection.coverage_reasons == ["go.mod: go.mod declares no `require` directive"]
        assert inspection.dependencies == []

    def test_every_go_sum_is_judged_by_its_own_go_mod(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch,
            {
                "new/go.mod": self._go_mod("go 1.22"),
                "new/go.sum": GO_SUM,
                "old/go.mod": self._go_mod("go 1.15"),
                "old/go.sum": GO_SUM,
            },
        )

        assert [r.partition(":")[0] for r in inspection.coverage_reasons] == ["old/go.sum"]


NUGET_CSPROJ = (
    '<Project Sdk="Microsoft.NET.Sdk">\n'
    '  <ItemGroup>\n    <PackageReference Include="Newtonsoft.Json" Version="13.0.1" />\n'
    "  </ItemGroup>\n</Project>\n"
)
NUGET_LOCK = json.dumps(
    {
        "version": 1,
        "dependencies": {
            "net8.0": {
                "Newtonsoft.Json": {
                    "type": "Direct",
                    "requested": "[13.0.1, )",
                    "resolved": "13.0.1",
                    "contentHash": "x",
                }
            }
        },
    }
)


class TestCsprojLockfile:
    """A .csproj is covered by the packages.lock.json beside it, or is PARTIAL (#472)."""

    _inspect = TestUnsupportedDependencyFiles._inspect

    def test_a_csproj_with_a_readable_lockfile_beside_it_is_complete(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch,
            ["app/app.csproj", "app/packages.lock.json"],
            blobs={"app/app.csproj": NUGET_CSPROJ, "app/packages.lock.json": NUGET_LOCK},
        )

        assert inspection.coverage == COVERAGE_COMPLETE, inspection.coverage_reasons
        assert [(d["package"], d["version"], d["path"]) for d in inspection.dependencies] == [
            ("Newtonsoft.Json", "13.0.1", "app/packages.lock.json")
        ]

    def test_a_csproj_without_a_lockfile_beside_it_says_what_to_do(self, monkeypatch):
        inspection = self._inspect(monkeypatch, ["app.csproj"], blobs={"app.csproj": NUGET_CSPROJ})

        assert inspection.coverage == COVERAGE_PARTIAL
        (reason,) = inspection.coverage_reasons
        assert reason.startswith("app.csproj: no packages.lock.json beside it")
        assert "RestorePackagesWithLockFile" in reason

    def test_a_lockfile_in_another_folder_does_not_cover_a_csproj(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch,
            ["app/app.csproj", "other/packages.lock.json"],
            blobs={"app/app.csproj": NUGET_CSPROJ, "other/packages.lock.json": NUGET_LOCK},
        )

        assert inspection.coverage == COVERAGE_PARTIAL
        assert [r.partition(":")[0] for r in inspection.coverage_reasons] == ["app/app.csproj"]

    def test_a_broken_lockfile_does_not_cover_a_csproj(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch,
            ["app/app.csproj", "app/packages.lock.json"],
            blobs={"app/app.csproj": NUGET_CSPROJ, "app/packages.lock.json": "{not json"},
        )

        assert inspection.coverage == COVERAGE_PARTIAL
        assert any(
            r.startswith("app/app.csproj: the packages.lock.json beside it was not read")
            for r in inspection.coverage_reasons
        ), inspection.coverage_reasons

    def test_two_csproj_files_in_one_folder_stay_partial(self, monkeypatch):
        inspection = self._inspect(
            monkeypatch,
            ["app/a.csproj", "app/b.csproj", "app/packages.lock.json"],
            blobs={
                "app/a.csproj": NUGET_CSPROJ,
                "app/b.csproj": NUGET_CSPROJ,
                "app/packages.lock.json": NUGET_LOCK,
            },
        )

        assert inspection.coverage == COVERAGE_PARTIAL
        assert [r.partition(":")[0] for r in inspection.coverage_reasons] == [
            "app/a.csproj",
            "app/b.csproj",
        ]

    def test_a_lockfile_over_the_size_limit_is_not_called_missing(self, monkeypatch):
        from core import github_reader

        monkeypatch.setattr(github_reader, "MAX_BLOB_BYTES", 10)
        inspection = self._inspect(monkeypatch, ["app.csproj", "packages.lock.json"])

        assert inspection.coverage == COVERAGE_PARTIAL
        assert any(
            r.startswith("app.csproj: the packages.lock.json beside it was not read")
            for r in inspection.coverage_reasons
        ), inspection.coverage_reasons

    def test_two_csproj_files_without_a_lockfile_are_told_to_create_one(self, monkeypatch):
        inspection = self._inspect(monkeypatch, ["a.csproj", "b.csproj"])

        assert inspection.coverage == COVERAGE_PARTIAL
        assert len(inspection.coverage_reasons) == 2
        assert all("no packages.lock.json beside it" in r for r in inspection.coverage_reasons)
