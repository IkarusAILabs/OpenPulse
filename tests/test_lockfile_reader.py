"""Lockfile reader tests: pinned-entry discipline, parity, CLI wiring (npm/poetry/cargo)."""

import json

import pytest

from core.lockfile_reader import (
    MAX_LOCKFILE_BYTES,
    load_cargo_lock_doc,
    load_composer_lock_doc,
    load_nuget_lock_doc,
    load_package_lock_doc,
    load_poetry_lock_doc,
    load_uv_lock_doc,
    lockfile_digests,
    read_lockfile,
)
from core.risk.check import check_dependency
from core.schema.models import OSSEvent

NPM_FIXTURE = "data/fixtures/lockfiles/package-lock.json"
POETRY_FIXTURE = "data/fixtures/lockfiles/poetry.lock"
CARGO_FIXTURE = "data/fixtures/lockfiles/Cargo.lock"
COMPOSER_FIXTURE = "data/fixtures/lockfiles/composer.lock"
NUGET_FIXTURE = "data/fixtures/lockfiles/packages.lock.json"
UV_FIXTURE = "data/fixtures/lockfiles/uv.lock"
PIPFILE_FIXTURE = "data/fixtures/lockfiles/Pipfile.lock"
MALFORMED_FIXTURE = "data/fixtures/lockfiles/malformed.txt"


class TestPipfileReader:
    def test_fixture_groups_and_hashes(self):
        deps, skipped, fmt = read_lockfile(PIPFILE_FIXTURE)
        assert fmt == "pipfile"
        assert [(d["ecosystem"], d["package"], d["version"]) for d in deps] == [
            ("PyPI", "requests", "2.32.0"),
            ("PyPI", "pytest", "8.0.0"),
        ]
        assert not skipped
        assert lockfile_digests(PIPFILE_FIXTURE) == {
            ("PyPI", "requests", "2.32.0"): {"sha256": ["a" * 64, "b" * 64]},
        }

    def test_uncheckable_entries_and_custom_category(self, tmp_path):
        path = tmp_path / "renamed.json"
        path.write_text(json.dumps({
            "_meta": {"pipfile-spec": 6, "sources": [
                {"name": "public", "url": "https://pypi.org/simple"},
                {"name": "private", "url": "https://packages.example.invalid/simple"},
            ]},
            "default": {
                "invalid": "==1.0",
                "bad name": {"version": "==1.0"},
                "local": {"path": "./src", "version": "==1.0"},
                "vcs": {"git": "https://example.invalid/example.git", "version": "==1.0"},
                "archive": {"file": "https://example.invalid/example.whl", "version": "==1.0"},
                "range": {"version": ">=1.0"},
                "wildcard": {"version": "==1.*"},
                "missing": {},
                "internal": {
                    "version": "==1.0", "index": "private", "hashes": ["sha256:" + "a" * 64],
                },
                "unknown": {"version": "==1.0", "index": "missing"},
            },
            "develop": {},
            "test": {"Some_Package": {"version": "==1!2.0rc1+local", "hashes": ["sha256:bad", 7]}},
        }), encoding="utf-8")
        deps, skipped, fmt = read_lockfile(str(path))
        assert fmt == "pipfile"
        assert [(d["package"], d["version"]) for d in deps] == [("some-package", "1!2.0rc1+local")]
        assert len(skipped) == 10
        assert any("`default.local`: path source" in reason for reason in skipped)
        assert any("`default.vcs`: git source" in reason for reason in skipped)
        assert any("`default.archive`: file source" in reason for reason in skipped)
        assert any("`default.invalid`: not a mapping" in reason for reason in skipped)
        assert any("`default.bad name`: invalid package name" in reason for reason in skipped)
        for name in ("range", "wildcard", "missing"):
            assert any(f"`default.{name}`: no exact pinned version" in reason for reason in skipped)
        for name in ("internal", "unknown"):
            reason_prefix = f"`default.{name}`: index is not established"
            assert any(reason.startswith(reason_prefix) for reason in skipped)
        assert lockfile_digests(str(path)) == {}

    @pytest.mark.parametrize("source_url", [
        "https://pypi.python.org/simple",
        "https://pypi.python.org/simple/",
        "https://pypi.org/simple",
    ])
    def test_accepts_legacy_and_canonical_pypi_index_urls(self, tmp_path, source_url):
        path = tmp_path / "Pipfile.lock"
        path.write_text(json.dumps({
            "_meta": {
                "pipfile-spec": 6,
                "sources": [{"name": "pypi", "url": source_url, "verify_ssl": True}],
            },
            "default": {"requests": {"version": "==2.31.0", "index": "pypi"}},
            "develop": {},
        }), encoding="utf-8")
        deps, skipped, fmt = read_lockfile(str(path))
        assert fmt == "pipfile"
        assert skipped == []
        assert [(d["package"], d["version"]) for d in deps] == [("requests", "2.31.0")]

    @pytest.mark.parametrize("payload, error", [
        ('{"_meta": {"pipfile-spec": 6}, "default": {}, "develop": []}', "develop"),
        ('{"_meta": {"pipfile-spec": 6}, "default": {}, "develop": {}}', "sources"),
        ('{"_meta": {"pipfile-spec": 6}', "not valid TOML|nor valid TOML"),
        ('{"default": {}, "develop": {}}', "not a recognised lockfile"),
    ])
    def test_bad_structure_and_truncation(self, tmp_path, payload, error):
        path = tmp_path / "Pipfile.lock"
        path.write_text(payload, encoding="utf-8")
        with pytest.raises(ValueError, match=error):
            read_lockfile(str(path))


PNPM_FIXTURES = [f"data/fixtures/lockfiles/pnpm-v{version}.yaml" for version in (6, 9)]
MALFORMED_FIXTURE = "data/fixtures/lockfiles/malformed.txt"


class TestPnpmReader:
    @pytest.mark.parametrize("path", PNPM_FIXTURES)
    def test_generated_lockfiles_use_registry_name_and_preserve_integrity(self, path):
        deps, skipped, fmt = read_lockfile(path)
        assert fmt == "pnpm"
        assert {dep["ecosystem"] for dep in deps} == {"npm"}
        assert {dep["package"]: dep["version"] for dep in deps} == {
            "@babel/runtime": "7.26.9",
            "is-number": "7.0.0",
            "js-tokens": "4.0.0",
            "loose-envify": "1.4.0",
            "object-assign": "4.1.1",
            "prop-types": "15.8.1",
            "react-is": "16.13.1",
            "regenerator-runtime": "0.14.1",
        }
        assert len(skipped) == 1
        assert "local-lib" in skipped[0]
        digests = lockfile_digests(path)
        assert len(digests) == len(deps)
        assert digests["npm", "is-number", "7.0.0"] == {
            "integrity": ["sha512-41Cifkg6e8TylSpdtTpeLVMqvSBEVzTttHvERD741+"
                          "pnZ8ANv0004MRL43QKPDlK9cGvNp6NZWZUBlbGXYxxng=="],
        }

    def test_peer_variants_and_uncheckable_sources(self, tmp_path):
        path = tmp_path / "renamed.txt"
        path.write_text(
            """
lockfileVersion: '6.0'
importers:
  .:
    dependencies:
      sibling:
        specifier: workspace:*
        version: link:../sibling
packages:
  /lib@1.2.3(peer@2.0.0):
    resolution: {integrity: sha512-first}
  /lib@1.2.3(peer@3.0.0):
    resolution: {integrity: sha512-second}
  /private@2.1.0:
    resolution: {tarball: 'https://packages.example.invalid/private/-/private-2.1.0.tgz'}
  /repo@git+https://example.invalid/repo.git:
    resolution: {type: git}
  /invalid@^1.0.0:
    resolution: {}
  /missing@1.0.0: {}
  /malformed@1.0.0: null
""",
            encoding="utf-8",
        )
        deps, skipped, fmt = read_lockfile(str(path))
        assert fmt == "pnpm"
        assert [(d["package"], d["version"]) for d in deps] == [("lib", "1.2.3")]
        assert len(skipped) == 6
        for fragment in (
            "workspace link",
            "not from the public npm registry",
            "/repo@git+",
            "/invalid@^",
            "missing or invalid resolution",
            "requires a string key and a mapping",
        ):
            assert any(fragment in reason for reason in skipped)
        assert lockfile_digests(str(path)) == {
            ("npm", "lib", "1.2.3"): {"integrity": ["sha512-first", "sha512-second"]},
        }

    @pytest.mark.parametrize("lock_text", [
        (
            "lockfileVersion: '6.0'\npackages:\n"
            "  /JSONStream@1.3.5:\n    resolution: {integrity: sha512-abc}\n"
        ),
        (
            "lockfileVersion: '9.0'\npackages:\n"
            "  JSONStream@1.3.5:\n    resolution: {integrity: sha512-abc}\n"
        ),
    ])
    def test_accepts_mixed_case_npm_package_names(self, tmp_path, lock_text):
        path = tmp_path / "pnpm-lock.yaml"
        path.write_text(lock_text, encoding="utf-8")
        deps, skipped, fmt = read_lockfile(str(path))
        assert fmt == "pnpm"
        assert skipped == []
        assert [(d["package"], d["version"]) for d in deps] == [("JSONStream", "1.3.5")]

    @pytest.mark.parametrize("source, error", [
        ("lockfileVersion: '6.0'\npackages: [", "invalid pnpm lockfile YAML"),
        ("lockfileVersion: '9.0'\npackages: []", "packages.*mapping"),
        ("lockfileVersion: '9.0'", "missing its dependency or settings mappings"),
        ("lockfileVersion: '5.4'\npackages: {}", "supported lockfileVersion"),
    ])
    def test_bad_structure(self, tmp_path, source, error):
        path = tmp_path / "pnpm-lock.yaml"
        path.write_text(source, encoding="utf-8")
        with pytest.raises(ValueError, match=error):
            read_lockfile(str(path))

    def test_empty_lockfile(self, tmp_path):
        path = tmp_path / "pnpm-lock.yaml"
        path.write_text("lockfileVersion: '9.0'\nsettings: {}", encoding="utf-8")
        assert read_lockfile(str(path)) == ([], [], "pnpm")


class TestNpmReader:
    def test_fixture_pins_three_packages_and_records_four_skips(self):
        deps, skipped, fmt = read_lockfile(NPM_FIXTURE)
        assert fmt == "npm"
        assert deps == [
            {"kind": "package", "package": "lodash", "ecosystem": "npm", "version": "4.17.21"},
            {"kind": "package", "package": "@scope/util", "ecosystem": "npm", "version": "2.0.0"},
            {"kind": "package", "package": "redis", "ecosystem": "npm", "version": "4.7.0"},
        ]
        assert len(skipped) == 4
        assert any("root project entry" in line for line in skipped)
        assert any("`worker`: workspace link" in line for line in skipped)
        assert any("workspace member" in line for line in skipped)
        assert any("`missing-resolved`: no resolved version" in line for line in skipped)

    def test_v3_lock_with_only_root_is_refused_not_empty(self):
        doc = {"lockfileVersion": 3, "packages": {"": {"name": "root"}}}
        deps, skipped = load_package_lock_doc(doc)
        assert deps == []
        assert skipped == ['root project entry (`packages[""]`): not a dependency']

    def test_v1_lockfile_walks_nested_dependencies(self):
        doc = {
            "lockfileVersion": 1,
            "dependencies": {
                "a": {"version": "1.0.0", "dependencies": {"b": {"version": "2.0.0"}}},
            },
        }
        deps, skipped = load_package_lock_doc(doc)
        assert [d["package"] for d in deps] == ["a", "b"]
        assert not skipped

    def test_v1_entry_without_version_is_skipped_not_guessed(self):
        doc = {"lockfileVersion": 1, "dependencies": {"bare": {"resolved": "https://example.com"}}}
        deps, skipped = load_package_lock_doc(doc)
        assert deps == []
        assert "no resolved version" in skipped[0]

    def test_v2_lock_reads_packages_not_the_v1_view(self):
        """v2 carries both views; the richer path-keyed `packages`
        is the single source, so no dep is counted twice."""
        doc = {
            "lockfileVersion": 2,
            "packages": {"node_modules/left": {"version": "1.0.0"}},
            "dependencies": {"left": {"version": "1.0.0"}},
        }
        deps, _ = load_package_lock_doc(doc)
        assert len(deps) == 1

    def test_scoped_and_nested_names_resolve_from_paths(self):
        doc = {
            "lockfileVersion": 3,
            "packages": {
                "node_modules/@scope/util": {"version": "2.0.0"},
                "node_modules/a/node_modules/b": {"version": "1.0.0"},
            },
        }
        deps, _ = load_package_lock_doc(doc)
        assert {d["package"] for d in deps} == {"@scope/util", "b"}

    def test_npm_internal_metadata_keys_are_not_packages(self):
        doc = {"lockfileVersion": 3, "packages": {"node_modules/.package-lock.json": {"a": 1}}}
        deps, skipped = load_package_lock_doc(doc)
        assert deps == []
        assert "npm-internal metadata key" in skipped[0]

    def test_non_integer_lockfile_version_is_refused(self):
        with pytest.raises(ValueError, match="integer `lockfileVersion`"):
            load_package_lock_doc({"lockfileVersion": "3", "packages": {}})

    def test_empty_packages_and_dependencies_is_refused(self):
        with pytest.raises(ValueError, match="`packages` mapping"):
            load_package_lock_doc({"lockfileVersion": 3})


class TestPoetryReader:
    def test_fixture_pins_two_and_skips_the_unpinned_entry(self):
        deps, skipped, fmt = read_lockfile(POETRY_FIXTURE)
        assert fmt == "poetry"
        assert deps == [
            {"kind": "package", "package": "celery", "ecosystem": "PyPI", "version": "5.4.0"},
            {"kind": "package", "package": "django", "ecosystem": "PyPI", "version": "4.2"},
        ]
        assert skipped == ["`requests`: no pinned version - skipped, never range-guessed"]

    def test_entry_without_version_is_skipped_not_guessed(self):
        doc = {"lock-version": "2.1", "package": [{"name": "bare"}]}
        deps, skipped = load_poetry_lock_doc(doc)
        assert deps == []
        assert "no pinned version" in skipped[0]

    def test_entry_without_name_is_skipped(self):
        doc = {"lock-version": "2.1", "package": [{"version": "1.0"}]}
        deps, skipped = load_poetry_lock_doc(doc)
        assert deps == []
        assert "no name" in skipped[0]

    def test_missing_lock_version_marker_is_refused(self):
        with pytest.raises(ValueError, match="`lock-version` marker"):
            load_poetry_lock_doc({"package": [{"name": "x", "version": "1"}]})

    def test_zero_package_lock_is_valid_not_an_error(self):
        deps, skipped = load_poetry_lock_doc({"lock-version": "2.1", "package": []})
        assert deps == [] and skipped == []


class TestCargoReader:
    def test_fixture_pins_two_registry_crates_and_skips_the_rest(self):
        deps, skipped, fmt = read_lockfile(CARGO_FIXTURE)
        assert fmt == "cargo"
        assert deps == [
            {
                "kind": "package",
                "package": "serde",
                "ecosystem": "crates.io",
                "version": "1.0.210",
            },
            {
                "kind": "package",
                "package": "serde_derive",
                "ecosystem": "crates.io",
                "version": "1.0.210",
            },
        ]
        assert len(skipped) == 2
        assert any(
            "`local-crate`" in line and "identity would be a guess" in line for line in skipped
        )
        assert any("`git-sourced-crate`" in line for line in skipped)

    def test_non_registry_source_is_a_guess_so_skipped(self):
        doc = {
            "version": 4,
            "package": [
                {"name": "local", "version": "0.1.0"},
                {"name": "gitdep", "version": "0.2.0", "source": "git+https://example.com/x"},
            ],
        }
        deps, skipped = load_cargo_lock_doc(doc)
        assert deps == []
        assert len(skipped) == 2
        assert all("identity would be a guess" in line for line in skipped)

    def test_missing_version_is_skipped_not_guessed(self):
        doc = {"version": 4, "package": [{"name": "bare", "source": "registry+https://x"}]}
        deps, skipped = load_cargo_lock_doc(doc)
        assert deps == []
        assert "no pinned version" in skipped[0]

    def test_non_integer_root_version_is_refused(self):
        with pytest.raises(ValueError, match="integer root `version`"):
            load_cargo_lock_doc({"version": "4", "package": []})

    def test_registry_prefix_is_required_not_substring(self):
        doc = {
            "version": 4,
            "package": [
                # "sparse+registry" style is real in Cargo.lock v4; only
                # the `registry+` source is a crates.io pin.
                {"name": "v4-sparse", "version": "1.0", "source": "sparse+https://x"},
                {"name": "real", "version": "1.0", "source": "registry+https://x"},
            ],
        }
        deps, skipped = load_cargo_lock_doc(doc)
        assert [d["package"] for d in deps] == ["real"]
        assert len(skipped) == 1


class TestComposerReader:
    def test_fixture_pins_three_packages_and_skips_unpinned(self):
        deps, skipped, fmt = read_lockfile(COMPOSER_FIXTURE)
        assert fmt == "composer"
        assert deps == [
            {
                "kind": "package",
                "package": "monolog/monolog",
                "ecosystem": "Packagist",
                "version": "2.9.1",
            },
            {"kind": "package", "package": "psr/log", "ecosystem": "Packagist", "version": "1.1.4"},
            {
                "kind": "package",
                "package": "phpunit/phpunit",
                "ecosystem": "Packagist",
                "version": "9.5.20",
            },
        ]
        assert len(skipped) == 1
        assert "`unpinned/pkg`: no pinned version" in skipped[0]

    def test_zero_package_composer_lock_is_valid(self):
        deps, skipped = load_composer_lock_doc({"packages": []})
        assert deps == [] and skipped == []

    def test_invalid_composer_doc_raises_error(self):
        with pytest.raises(ValueError, match="needs a `packages` list"):
            load_composer_lock_doc({"invalid": True})


class TestNuGetReader:
    def test_fixture_pins_two_packages_and_skips_unresolved(self):
        deps, skipped, fmt = read_lockfile(NUGET_FIXTURE)
        assert fmt == "nuget"
        assert deps == [
            {
                "kind": "package",
                "package": "Newtonsoft.Json",
                "ecosystem": "NuGet",
                "version": "13.0.3",
            },
            {"kind": "package", "package": "Serilog", "ecosystem": "NuGet", "version": "3.1.1"},
        ]
        assert len(skipped) == 1
        assert "`UnresolvedPackage` (net8.0): no resolved version" in skipped[0]

    def test_zero_dependency_nuget_lock_is_valid(self):
        deps, skipped = load_nuget_lock_doc({"version": 1, "dependencies": {}})
        assert deps == [] and skipped == []

    def test_invalid_nuget_doc_raises_error(self):
        with pytest.raises(ValueError, match="needs an integer `version`"):
            load_nuget_lock_doc({"dependencies": {}})


class TestFormatDetection:
    def test_npm_detected_from_structure_even_with_toml_name(self, tmp_path):
        p = tmp_path / "poetry.lock"  # wrong name on purpose
        p.write_text(
            json.dumps({"lockfileVersion": 3, "packages": {"node_modules/x": {"version": "1"}}})
        )
        deps, _, fmt = read_lockfile(str(p))
        assert fmt == "npm"
        assert deps[0]["package"] == "x"

    def test_json_without_lockfile_version_is_refused(self, tmp_path):
        p = tmp_path / "package-lock.json"
        p.write_text(json.dumps({"name": "not-a-lock"}))
        with pytest.raises(ValueError, match="lockfileVersion"):
            read_lockfile(str(p))

    def test_malformed_fixture_refused_with_clean_error(self):
        with pytest.raises(ValueError, match="neither npm JSON nor valid TOML"):
            read_lockfile(MALFORMED_FIXTURE)

    def test_unknown_toml_is_refused_not_guessed(self, tmp_path):
        p = tmp_path / "Cargo.lock"
        p.write_text('[section]\nkey = "value"\n')
        with pytest.raises(ValueError, match="refusing to guess"):
            read_lockfile(str(p))

    def test_size_cap_rejects_huge_files(self, tmp_path, monkeypatch):
        from core import lockfile_reader

        p = tmp_path / "package-lock.json"
        p.write_text(json.dumps({"lockfileVersion": 3, "packages": {}}))
        monkeypatch.setattr(lockfile_reader, "MAX_LOCKFILE_BYTES", 10)
        with pytest.raises(ValueError) as excinfo:
            read_lockfile(str(p))
        assert "limit 10" in str(excinfo.value)

    def test_cap_matches_sbom_policy_not_event_limit(self):
        """One bounded-read policy: the lockfile cap reuses the SBOM
        cap (multi-MB inputs are legitimate), not the 1MB event cap."""
        from cli.main import MAX_INPUT_BYTES
        from core import sbom_reader

        assert MAX_LOCKFILE_BYTES == sbom_reader.MAX_SBOM_BYTES
        assert MAX_LOCKFILE_BYTES > MAX_INPUT_BYTES


class TestParityWithWatchlist:
    """Acceptance: pinned entries produce identical verdict shapes to
    equivalent watchlist entries — one identity/applicability engine,
    not a second matcher."""

    def _event(self, path):
        return OSSEvent(**json.load(open(path)))

    def test_poetry_django_matches_watchlist_django_verdict_for_verdict(self):
        event = self._event("data/fixtures/django-eol/event.json")
        poetry_deps, _, _ = read_lockfile(POETRY_FIXTURE)
        poetry_django = next(d for d in poetry_deps if d["package"] == "django")
        watchlist_django = {
            "kind": "package",
            "package": "django",
            "ecosystem": "PyPI",
            "version": "4.2",
        }
        assert poetry_django == watchlist_django
        from_watchlist = check_dependency(watchlist_django, [event])
        from_lockfile = check_dependency(poetry_django, [event])
        assert from_watchlist.affected is True
        assert from_lockfile.affected is True
        assert from_watchlist.relationship == from_lockfile.relationship == "AFFECTS_VERSION"
        assert from_watchlist.model_dump() == from_lockfile.model_dump()

    def test_npm_redis_package_parities_the_watchlist_shape(self):
        """The npm `redis` package (a library, not the image) must
        evaluate as a package dep exactly like a watchlist entry."""
        event = self._event("data/fixtures/bitnami/event.json")
        npm_deps, _, _ = read_lockfile(NPM_FIXTURE)
        npm_redis = next(d for d in npm_deps if d["package"] == "redis")
        watchlist_shape = {
            "kind": "package",
            "package": "redis",
            "ecosystem": "npm",
            "version": "4.7.0",
        }
        assert npm_redis == watchlist_shape
        from_watchlist = check_dependency(watchlist_shape, [event])
        from_lockfile = check_dependency(npm_redis, [event])
        assert from_watchlist.model_dump() == from_lockfile.model_dump()
        # redis the npm library is not docker.io/bitnami/redis:7.2 —
        # the artifact scope cannot claim it.
        assert from_lockfile.affected is False

    def test_cargo_serde_evaluates_through_the_same_engine(self):
        event = self._event("data/fixtures/django-eol/event.json")
        cargo_deps, _, _ = read_lockfile(CARGO_FIXTURE)
        serde = next(d for d in cargo_deps if d["package"] == "serde")
        from_lockfile = check_dependency(serde, [event])
        from_watchlist = check_dependency(dict(serde), [event])
        assert from_lockfile.model_dump() == from_watchlist.model_dump()
        assert from_lockfile.relationship == "UNKNOWN"


class TestCheckCliLockfile:
    def _run(self, *args):
        from click.testing import CliRunner

        from cli.main import cli

        return CliRunner().invoke(cli, ["check", *args])

    def test_poetry_lock_only_run_produces_watchlist_verdicts(self):
        out = self._run(
            "--lockfile", POETRY_FIXTURE, "--event", "data/fixtures/django-eol/event.json"
        )
        assert out.exit_code == 0, out.output
        assert "lockfile (poetry.lock): 2 pinned package(s), 1 skipped" in out.output
        assert "! skipped: `requests`" in out.output
        assert "django==4.2: AFFECTED (AFFECTS_VERSION)" in out.output
        assert "celery==5.4.0: UNKNOWN" in out.output
        assert "1/2 dependencies affected" in out.output

    def test_npm_lock_only_run_reports_zero_affected(self):
        out = self._run("--lockfile", NPM_FIXTURE, "--event", "data/fixtures/django-eol/event.json")
        assert out.exit_code == 0, out.output
        assert "lockfile (package-lock): 3 pinned package(s), 4 skipped" in out.output
        assert "redis==4.7.0: UNKNOWN" in out.output
        assert "0/3 dependencies affected" in out.output

    def test_pipfile_lock_packages_reach_check(self):
        out = self._run(
            "--lockfile", PIPFILE_FIXTURE, "--event", "data/fixtures/django-eol/event.json"
        )
        assert out.exit_code == 0, out.output
        assert "lockfile (Pipfile.lock): 2 pinned package(s), 0 skipped" in out.output
        assert "requests==2.32.0: UNKNOWN" in out.output
        assert "pytest==8.0.0: UNKNOWN" in out.output

    def test_lockfile_composes_with_watchlist(self):
        out = self._run(
            "--lockfile",
            POETRY_FIXTURE,
            "--watchlist",
            "data/fixtures/watchlist_sample.yaml",
            "--event",
            "data/fixtures/bitnami/event.json",
        )
        assert out.exit_code == 0, out.output
        # 2 poetry pins + 3 watchlist deps = 5 checkable; the watchlist
        # bitnami/redis:7.2 image matches the event artifact scope.
        assert "lockfile (poetry.lock): 2 pinned package(s), 1 skipped" in out.output
        assert "1/5 dependencies affected" in out.output

    def test_pnpm_pins_reach_check(self):
        out = self._run(
            "--lockfile", PNPM_FIXTURES[1], "--event", "data/fixtures/django-eol/event.json"
        )
        assert out.exit_code == 0, out.output
        assert "lockfile (pnpm-lock.yaml): 8 pinned package(s), 1 skipped" in out.output
        assert "is-number==7.0.0:" in out.output

    def test_lockfile_composes_with_sbom(self):
        out = self._run(
            "--lockfile",
            NPM_FIXTURE,
            "--sbom",
            "data/fixtures/sbom/cyclonedx.json",
            "--event",
            "data/fixtures/bitnami/event.json",
        )
        assert out.exit_code == 0, out.output
        assert "sbom: 3 mapped component(s), 1 skipped" in out.output
        assert "lockfile (package-lock): 3 pinned package(s), 4 skipped" in out.output
        # 3 npm pins + 3 sbom components = 6; the sbom bitnami/redis:7.2
        # image is the one affected entry.
        assert "1/6 dependencies affected" in out.output

    def test_malformed_lockfile_exits_with_named_error(self):
        out = self._run(
            "--lockfile", MALFORMED_FIXTURE, "--event", "data/fixtures/django-eol/event.json"
        )
        assert out.exit_code != 0
        assert "is neither npm JSON nor valid TOML" in out.output

    def test_strict_fires_when_lockfile_dep_is_affected(self):
        out = self._run(
            "--lockfile",
            POETRY_FIXTURE,
            "--event",
            "data/fixtures/django-eol/event.json",
            "--strict",
        )
        assert out.exit_code == 1

    def test_all_skip_lockfile_echoes_reasons_then_reports_nothing_checkable(self, tmp_path):
        doc = {"lockfileVersion": 3, "packages": {"": {"name": "only-root"}}}
        p = tmp_path / "package-lock.json"
        p.write_text(json.dumps(doc))
        out = self._run("--lockfile", str(p), "--event", "data/fixtures/django-eol/event.json")
        assert out.exit_code != 0
        output = out.output
        reasons_pos = output.find("! skipped:")
        guard_pos = output.find("no checkable dependencies")
        assert reasons_pos != -1 and guard_pos != -1
        assert reasons_pos < guard_pos, output
        assert "root project entry" in output

    def test_digest_output_includes_lockfile_summary(self):
        out = self._run("--lockfile", POETRY_FIXTURE, "--digest")
        assert out.exit_code == 0, out.output
        assert "lockfile (poetry.lock): 2 pinned package(s), 1 skipped" in out.output


class TestIssue153ReviewFollowUps:
    """What the review of #343 asked for: no unverifiable digests, honest skips."""

    def test_composer_and_nuget_lockfiles_yield_no_digests(self):
        from core.lockfile_reader import lockfile_digests

        # digest_integrity cannot check these ecosystems yet, so returning
        # digests would turn every PHP/.NET package change into an unchecked
        # gate failure. They are read for dependencies only.
        assert lockfile_digests(COMPOSER_FIXTURE) == {}
        assert lockfile_digests(NUGET_FIXTURE) == {}

    def test_a_composer_branch_alias_is_skipped_with_its_reason(self):
        deps, skipped = load_composer_lock_doc(
            {
                "packages": [
                    {"name": "acme/lib", "version": "dev-main"},
                    {"name": "acme/other", "version": "1.0.x-dev"},
                    {"name": "acme/ok", "version": "1.2.3"},
                ]
            }
        )

        assert [(d["package"], d["version"]) for d in deps] == [("acme/ok", "1.2.3")]
        assert sum("branch version" in s for s in skipped) == 2

    def test_a_nuget_project_reference_is_not_a_missing_version(self):
        deps, skipped = load_nuget_lock_doc(
            {
                "version": 1,
                "dependencies": {
                    "net8.0": {
                        "My.Project": {"type": "Project"},
                        "Serilog": {"type": "Direct", "resolved": "3.1.1"},
                    }
                },
            }
        )

        assert [(d["package"], d["version"]) for d in deps] == [("Serilog", "3.1.1")]
        assert any("project reference, not a package" in s for s in skipped)

    def test_a_composer_lock_with_only_packages_dev_is_detected(self, tmp_path):
        lock = tmp_path / "composer.lock"
        lock.write_text(
            json.dumps(
                {
                    "content-hash": "2b6dbdf3408f6dcf7f53a473f324ad72",
                    "packages-dev": [{"name": "phpunit/phpunit", "version": "9.5.20"}],
                }
            )
        )

        deps, skipped, fmt = read_lockfile(str(lock))

        assert fmt == "composer"
        assert [(d["package"], d["version"]) for d in deps] == [("phpunit/phpunit", "9.5.20")]


class TestIssue153Cli(TestCheckCliLockfile):
    def test_check_reads_a_composer_lock_end_to_end(self):
        out = self._run(
            "--lockfile", COMPOSER_FIXTURE, "--event", "data/fixtures/django-eol/event.json"
        )

        assert out.exit_code == 0, out.output
        assert "lockfile (composer.lock): 3 pinned package(s), 1 skipped" in out.output


class TestComposerDetection:
    """A `packages` list alone is not a composer.lock."""

    def test_an_spdx_document_is_not_read_as_a_composer_lock(self, tmp_path):
        spdx = tmp_path / "sbom.spdx.json"
        spdx.write_text(
            json.dumps(
                {
                    "spdxVersion": "SPDX-2.3",
                    "packages": [{"name": "monolog/monolog", "versionInfo": "2.9.1"}],
                }
            )
        )

        with pytest.raises(ValueError, match="not a recognised lockfile"):
            read_lockfile(str(spdx))

    def test_a_composer_lock_is_detected_under_another_name(self, tmp_path):
        lock = tmp_path / "deps.json"  # wrong name on purpose
        lock.write_text(
            json.dumps({"hash": "abc123", "packages": [{"name": "psr/log", "version": "1.1.4"}]})
        )

        deps, skipped, fmt = read_lockfile(str(lock))

        assert fmt == "composer"
        assert [(d["package"], d["version"]) for d in deps] == [("psr/log", "1.1.4")]

    def test_a_nuget_lock_is_detected_under_another_name(self, tmp_path):
        lock = tmp_path / "deps.json"  # wrong name on purpose
        lock.write_text(
            json.dumps(
                {"version": 1, "dependencies": {"net8.0": {"Serilog": {"resolved": "3.1.1"}}}}
            )
        )

        deps, skipped, fmt = read_lockfile(str(lock))

        assert fmt == "nuget"
        assert [(d["package"], d["version"]) for d in deps] == [("Serilog", "3.1.1")]

    def test_a_local_path_package_is_not_a_packagist_release(self):
        deps, skipped = load_composer_lock_doc(
            {
                "packages": [
                    {"name": "acme/local", "version": "1.0.0", "dist": {"type": "path"}},
                    {"name": "acme/ok", "version": "1.2.3", "dist": {"type": "zip"}},
                ]
            }
        )

        assert [(d["package"], d["version"]) for d in deps] == [("acme/ok", "1.2.3")]
        assert skipped == ["`acme/local`: local path package, not a Packagist release"]


class TestUvReader:
    def test_fixture_pins_two_registry_packages_and_skips_the_rest(self):
        deps, skipped, fmt = read_lockfile(UV_FIXTURE)
        assert fmt == "uv"
        assert [(d["package"], d["version"]) for d in deps] == [
            ("celery", "5.4.0"),
            ("django", "4.2"),
        ]
        assert all(d["ecosystem"] == "PyPI" and d["kind"] == "package" for d in deps)
        assert len(skipped) == 4
        for label in ("example-app", "forked-lib", "local-helper"):
            assert any(f"`{label}`" in s and "not a registry pin" in s for s in skipped), label
        assert any("`requests`" in s and "no pinned version" in s for s in skipped)

    @pytest.mark.parametrize(
        "source",
        [
            {"editable": "."},
            {"virtual": "."},
            {"path": "dist/pkg-1.0.whl"},
            {"directory": "../pkg"},
            {"git": "https://example.com/pkg.git"},
            {"url": "https://example.com/pkg-1.0.tar.gz"},
            None,
            "registry",
        ],
    )
    def test_non_registry_source_is_a_guess_so_skipped(self, source):
        entry = {"name": "pkg", "version": "1.0"}
        if source is not None:
            entry["source"] = source
        doc = {"version": 1, "requires-python": ">=3.11", "package": [entry]}
        deps, skipped = load_uv_lock_doc(doc)
        assert deps == []
        assert len(skipped) == 1 and "not a registry pin" in skipped[0]

    def test_entry_without_name_is_skipped(self):
        doc = {
            "version": 1,
            "requires-python": ">=3.11",
            "package": [{"version": "1.0", "source": {"registry": "https://pypi.org/simple"}}, "x"],
        }
        deps, skipped = load_uv_lock_doc(doc)
        assert deps == []
        assert skipped == ["package #0: no name", "package #1: not a mapping"]

    def test_zero_package_lock_is_valid_not_an_error(self):
        assert load_uv_lock_doc({"version": 1, "requires-python": ">=3.11"}) == ([], [])

    def test_missing_requires_python_is_refused(self):
        with pytest.raises(ValueError, match="requires-python"):
            load_uv_lock_doc({"version": 1, "package": []})

    def test_package_must_be_a_list(self):
        with pytest.raises(ValueError, match="list of tables"):
            load_uv_lock_doc({"version": 1, "requires-python": ">=3.11", "package": {}})

    def test_cargo_lock_is_still_read_as_cargo(self):
        _, _, fmt = read_lockfile(CARGO_FIXTURE)
        assert fmt == "cargo"

    def test_truncated_uv_lock_is_refused_with_clean_error(self, tmp_path):
        text = open(UV_FIXTURE, encoding="utf-8").read()
        cut = tmp_path / "uv.lock"
        cut.write_text(text[: text.index("hash =") + 12], encoding="utf-8")
        with pytest.raises(ValueError, match="neither npm JSON nor valid TOML"):
            read_lockfile(str(cut))

    def test_digests_are_lowercase_sha256_for_registry_packages_only(self):
        digests = lockfile_digests(UV_FIXTURE)
        assert set(digests) == {("PyPI", "celery", "5.4.0"), ("PyPI", "django", "4.2")}
        assert len(digests[("PyPI", "celery", "5.4.0")]["sha256"]) == 2
        assert digests[("PyPI", "django", "4.2")] == {"sha256": ["0" * 64]}

    @pytest.mark.parametrize(
        "index", ["https://pypi.internal.example/simple", "https://mirror.example/pypi/simple"]
    )
    def test_a_package_from_another_index_is_skipped_with_no_digests(self, index, tmp_path):
        """Its name on pypi.org may be another project: no lookup, no digest compare."""
        lock = tmp_path / "uv.lock"
        lock.write_text(
            'version = 1\nrequires-python = ">=3.11"\n\n'
            '[[package]]\nname = "acme-utils"\nversion = "1.0.0"\n'
            f'source = {{ registry = "{index}" }}\n'
            'sdist = { url = "https://x/acme-utils-1.0.0.tar.gz", hash = "sha256:'
            + "a" * 64
            + '" }\n',
            encoding="utf-8",
        )
        deps, skipped, fmt = read_lockfile(str(lock))
        assert fmt == "uv" and deps == []
        assert skipped == [
            f"`acme-utils`: registry `{index}` is not PyPI - identity would be a guess"
        ]
        assert lockfile_digests(str(lock)) == {}

    def test_the_pypi_index_with_a_trailing_slash_is_pypi(self):
        doc = {
            "version": 1,
            "requires-python": ">=3.11",
            "package": [
                {
                    "name": "pkg",
                    "version": "1.0",
                    "source": {"registry": "https://pypi.org/simple/"},
                }
            ],
        }
        deps, skipped = load_uv_lock_doc(doc)
        assert [(d["package"], d["version"]) for d in deps] == [("pkg", "1.0")] and skipped == []

    def test_a_uv_lock_without_requires_python_is_still_uv_not_cargo(self, tmp_path):
        lock = tmp_path / "uv.lock"
        lock.write_text(
            'version = 1\n\n[[package]]\nname = "requests"\nversion = "2.32.0"\n'
            'source = { registry = "https://pypi.org/simple" }\n',
            encoding="utf-8",
        )
        deps, skipped, fmt = read_lockfile(str(lock))
        assert fmt == "uv"
        assert [(d["package"], d["ecosystem"]) for d in deps] == [("requests", "PyPI")]


class TestYarnLock:
    def test_reads_yarn_v1_fixture_and_digests(self):
        deps, skipped, fmt = read_lockfile("data/fixtures/lockfiles/yarn-v1.lock")

        assert fmt == "yarn"
        assert [(d["package"], d["ecosystem"], d["version"]) for d in deps] == [
            ("@babel/core", "npm", "7.24.7"),
            ("lodash", "npm", "4.17.21"),
        ]
        assert len(skipped) == 1
        assert "private-pkg@1.0.0" in skipped[0]
        assert lockfile_digests("data/fixtures/lockfiles/yarn-v1.lock") == {
            ("npm", "@babel/core", "7.24.7"): {"integrity": ["sha512-abc=="]},
            ("npm", "lodash", "4.17.21"): {"integrity": ["sha512-def=="]},
        }

    def test_reads_yarn_berry_fixture_and_skips_workspace(self):
        deps, skipped, fmt = read_lockfile("data/fixtures/lockfiles/yarn-berry.lock")

        assert fmt == "yarn"
        assert [(d["package"], d["ecosystem"], d["version"]) for d in deps] == [
            ("@scope/pkg", "npm", "1.2.3"),
            ("lodash", "npm", "4.17.21"),
        ]
        assert len(skipped) == 1
        assert "my-app@workspace:." in skipped[0]

    def test_empty_yarn_v1_raises_value_error(self, tmp_path):
        lock = tmp_path / "yarn.lock"
        lock.write_text("# yarn lockfile v1\n", encoding="utf-8")
        with pytest.raises(ValueError, match="no dependency blocks"):
            read_lockfile(str(lock))

    @staticmethod
    def _v1(tmp_path, *blocks):
        lock = tmp_path / "yarn.lock"
        lock.write_text("# yarn lockfile v1\n\n\n" + "\n".join(blocks), encoding="utf-8")
        deps, skipped, fmt = read_lockfile(str(lock))
        assert fmt == "yarn"
        return [(d["package"], d["version"]) for d in deps], skipped

    @pytest.mark.parametrize(
        "header",
        [
            '"local-utils@file:./packages/utils"',
            '"local-utils@link:./packages/utils"',
            '"local-utils@./packages/utils"',
            '"local-utils@git+ssh://git@github.com/acme/local-utils.git"',
            "local-utils@acme/local-utils",
            '"local-utils@https://example.com/local-utils.tgz"',
            "local-utils@^1.0.0",
        ],
    )
    def test_v1_entry_without_a_registry_tarball_is_skipped(self, tmp_path, header):
        """A local package must never be checked as the public npm name."""
        pins, skipped = self._v1(tmp_path, f'{header}:\n  version "1.0.0"\n')
        assert pins == []
        assert len(skipped) == 1
        assert "local-utils" in skipped[0]

    @pytest.mark.parametrize(
        "resolved",
        [
            "https://registry.yarnpkg.com/other/-/other-1.0.0.tgz",
            "https://registry.yarnpkg.com/pkg/-/../../other/-/other-1.0.0.tgz",
            "https://registry.yarnpkg.com.evil.example/pkg/-/pkg-1.0.0.tgz",
            "https://registry.yarnpkg.com@evil.example/pkg/-/pkg-1.0.0.tgz",
            "https://npm.pkg.github.com/pkg/-/pkg-1.0.0.tgz",
            "https://[broken/pkg/-/pkg-1.0.0.tgz",
        ],
    )
    def test_v1_tarball_of_another_package_or_host_is_skipped(self, tmp_path, resolved):
        pins, skipped = self._v1(
            tmp_path, f'pkg@^1.0.0:\n  version "1.0.0"\n  resolved "{resolved}"\n'
        )
        assert pins == []
        assert len(skipped) == 1

    def test_v1_alias_is_read_under_its_registry_name(self, tmp_path):
        base = "https://registry.yarnpkg.com"
        pins, skipped = self._v1(
            tmp_path,
            '"string-width-cjs@npm:string-width@^4.2.0":\n  version "4.2.3"\n'
            f'  resolved "{base}/string-width/-/string-width-4.2.3.tgz#269c"\n',
            '"core@npm:@babel/core@^7.0.0":\n  version "7.24.7"\n'
            f'  resolved "{base}/@babel%2fcore/-/core-7.24.7.tgz"\n',
        )
        assert pins == [("string-width", "4.2.3"), ("@babel/core", "7.24.7")]
        assert skipped == []

    def test_v1_dependency_named_version_is_not_the_entry_version(self, tmp_path):
        pins, _ = self._v1(
            tmp_path,
            'pkg@^1.0.0:\n  version "1.0.0"\n'
            '  resolved "https://registry.yarnpkg.com/pkg/-/pkg-1.0.0.tgz"\n'
            '  dependencies:\n    version "^9.9.9"\n',
        )
        assert pins == [("pkg", "1.0.0")]

    @pytest.mark.parametrize(
        ("resolution", "kept"),
        [
            ("pkg@npm:1.0.0", True),
            (
                "pkg@npm:1.0.0::__archiveUrl="
                "https%3A%2F%2Fregistry.npmjs.org%2Fpkg%2F-%2Fpkg-1.0.0.tgz",
                True,
            ),
            (
                "pkg@npm:1.0.0::__archiveUrl="
                "https%3A%2F%2Fnpm.pkg.github.com%2Fdownload%2Fpkg%2F1.0.0%2Fabc",
                False,
            ),
            ("pkg@npm:2.0.0", False),
            ("pkg@patch:pkg@npm%3A1.0.0#~/.yarn/patches/pkg.patch", False),
        ],
    )
    def test_berry_reads_only_public_registry_resolutions(self, tmp_path, resolution, kept):
        lock = tmp_path / "yarn.lock"
        lock.write_text(
            "__metadata:\n  version: 8\n\n"
            f'"alias@npm:pkg@^1.0.0":\n  version: 1.0.0\n  resolution: "{resolution}"\n'
            "  checksum: 10c0/abcd\n",
            encoding="utf-8",
        )
        deps, skipped, fmt = read_lockfile(str(lock))
        assert fmt == "yarn"
        assert [(d["package"], d["version"]) for d in deps] == ([("pkg", "1.0.0")] if kept else [])
        assert len(skipped) == (0 if kept else 1)
        assert lockfile_digests(str(lock)) == {}


@pytest.mark.parametrize(
    "name, text",
    [
        ("go.sum", "github.com/pkg/errors v0.9.1 h1:FEBLx1zS214owpjy7qsBeixbURkuhQAwrK5Uw=\n"),
        ("copy.txt", "github.com/pkg/errors v0.9.1/go.mod h1:bwawxfHBFNV+L2hUp1rHA=\r\n"),
        ("go.sum", ""),
    ],
)
def test_go_sum_is_refused_and_points_to_go_mod(tmp_path, name, text):
    """#454: go.sum can name versions the build never uses."""
    from click.testing import CliRunner

    from cli.main import cli

    path = tmp_path / name
    path.write_bytes(text.encode())

    out = CliRunner().invoke(cli, ["check", "--lockfile", str(path)])

    assert out.exit_code != 0
    assert "--manifest go.mod" in out.output and "TOML" not in out.output
