"""Lockfile readers - pinned entries become checkable dependencies.

Supported lockfiles, including package-lock.json, pnpm-lock.yaml, yarn.lock, bun.lock,
poetry.lock, uv.lock, Pipfile.lock, and Cargo.lock, normalize into the same dependency shapes
the watchlist and SBOM paths use (`{kind: package, package,
ecosystem, version}`) and feed `core.risk.check.check_dependency`
without touching matching semantics. A pinned version is REQUIRED:
entries without a resolved version, or whose identity would be a
guess (workspace links, path/git-sourced cargo crates), are skipped
and recorded - never range-guessed, never name-guessed.

Size cap and malformed-input refusal reuse the SBOM reader's policy:
multi-MB inputs are legitimate, unbounded reads are not. Format
detection is structural (npm's integer `lockfileVersion`, poetry's
`lock-version` marker, Cargo's root `version`), and anything the
markers cannot name is refused rather than guessed. No new
dependencies; no network. TOML parsing uses the stdlib `tomllib`
(Python 3.11+, matching CI); on 3.10 the TOML formats refuse with a
clean error instead of pulling a parser in.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import yaml

from core import sbom_reader
from core.bounded_io import loads_json, read_bytes

#: Lockfiles share the SBOM reader's size cap - the same bounded-read
#: policy (real package-lock.json and poetry.lock files routinely run
#: multi-MB), not a second unbounded channel.
MAX_LOCKFILE_BYTES = sbom_reader.MAX_SBOM_BYTES


def _pinned_dep(package: str, ecosystem: str, version: str) -> dict[str, Any]:
    """One pinned entry -> the exact shape watchlist/SBOM deps use."""
    return {"kind": "package", "package": package, "ecosystem": ecosystem, "version": version}


def _name_from_lock_path(key: str) -> str:
    """`.../node_modules/<name>` -> `<name>` (scoped names included).

    The dependency's npm name is the segment after the LAST
    `node_modules/`: nested installs (`a/node_modules/b`) repeat the
    marker per level, so rsplit, not split.
    """
    return key.rsplit("node_modules/", 1)[1]


def _npm_package_name(path: str, entry: dict[str, Any]) -> str:
    """Aliases use an install-path name different from their registry identity."""
    name = entry.get("name")
    return name if isinstance(name, str) and name else _name_from_lock_path(path)


def load_package_lock_doc(doc: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate a parsed package-lock.json into pinned dep entries.

    Returns (dependencies, skipped) - same contract as
    `sbom_reader.load_sbom_doc`. v2/v3 read `packages` (path-keyed);
    v1 reads `dependencies` (name-keyed, nested). A v2 lock carries
    BOTH - only the richer `packages` view is read, so no entry is
    counted twice. Root (`""`), workspace members (paths without a
    `node_modules/` segment), and workspace links are not
    third-party pins: each is skipped with its reason, keeping the
    accounting complete.
    """
    if not isinstance(doc, dict):
        raise ValueError("package-lock must be a mapping")
    if not isinstance(doc.get("lockfileVersion"), int):
        raise ValueError("package-lock needs an integer `lockfileVersion`")
    deps: list[dict[str, Any]] = []
    skipped: list[str] = []
    packages = doc.get("packages")
    if isinstance(packages, dict):
        for key, entry in packages.items():
            label = str(key) if key else "root"
            if not isinstance(entry, dict):
                skipped.append(f"`{label}`: not a mapping")
                continue
            if "node_modules/" not in key:
                if key == "":
                    skipped.append('root project entry (`packages[""]`): not a dependency')
                else:
                    skipped.append(f"`{label}`: workspace member, not an installed dependency")
                continue
            name = _name_from_lock_path(str(key))
            if not name or name.startswith("."):
                # npm-internal metadata keys (e.g. `.package-lock.json`)
                # are bookkeeping, never a package identity.
                skipped.append(f"`{label}`: npm-internal metadata key, not a package")
                continue
            if entry.get("link"):
                skipped.append(f"`{name}`: workspace link - no pinned registry version")
                continue
            name = _npm_package_name(str(key), entry)
            version = entry.get("version")
            if not isinstance(version, str) or not version:
                skipped.append(f"`{name}`: no resolved version - skipped, never range-guessed")
                continue
            deps.append(_pinned_dep(name, "npm", version))
        return deps, skipped
    v1 = doc.get("dependencies")
    if isinstance(v1, dict):
        _walk_v1_dependencies(v1, deps, skipped)
        return deps, skipped
    raise ValueError(
        "package-lock needs a `packages` mapping (lockfileVersion 2/3) "
        "or a `dependencies` mapping (lockfileVersion 1)"
    )


def _walk_v1_dependencies(
    node: dict[str, Any], deps: list[dict[str, Any]], skipped: list[str]
) -> None:
    """v1 lockfiles nest installed deps inside `dependencies` - walk all levels.

    Iterative (explicit stack, same depth-first order as the old
    recursion), so hostile nesting cannot exhaust the interpreter stack.
    """
    stack = [iter(node.items())]
    while stack:
        item = next(stack[-1], None)
        if item is None:
            stack.pop()
            continue
        name, entry = item
        if not isinstance(entry, dict):
            skipped.append(f"`{name}`: not a mapping")
            continue
        version = entry.get("version")
        if not isinstance(version, str) or not version:
            skipped.append(f"`{name}`: no resolved version - skipped, never range-guessed")
            continue
        deps.append(_pinned_dep(str(name), "npm", version))
        nested = entry.get("dependencies")
        if isinstance(nested, dict):
            stack.append(iter(nested.items()))


def _has_poetry_lock_version(doc: dict[str, Any]) -> bool:
    """Poetry stores its marker in metadata; retain root-marker compatibility."""
    metadata = doc.get("metadata")
    return "lock-version" in doc or (isinstance(metadata, dict) and "lock-version" in metadata)


def is_pylock_doc(doc: dict[str, Any]) -> bool:
    """True for a pylock.toml (PEP 751).

    Its root ``lock-version`` is also Poetry's old root marker, but its
    packages are ``[[packages]]`` where Poetry writes ``[[package]]``, and it
    requires ``created-by``. Read as Poetry it is a lock with no packages: an
    empty result that every gate passes.
    """
    return "lock-version" in doc and ("packages" in doc or "created-by" in doc)


def load_poetry_lock_doc(doc: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate a parsed poetry.lock into pinned dep entries.

    Same contract as `load_package_lock_doc`. The `lock-version`
    marker is what names the format (unambiguous against Cargo.lock);
    a lockfile without it predates Poetry 1.1 and is refused rather
    than guessed at. A lock with zero packages is valid state (the
    project has no deps) - it yields zero deps, not an error.
    """
    if not isinstance(doc, dict):
        raise ValueError("poetry.lock must be a mapping")
    if not _has_poetry_lock_version(doc):
        raise ValueError(
            "poetry.lock needs a `lock-version` marker (Poetry 1.1+); "
            "older formats are refused rather than guessed at"
        )
    packages = doc.get("package", [])
    if not isinstance(packages, list):
        raise ValueError("poetry.lock `package` must be a list of tables")
    deps: list[dict[str, Any]] = []
    skipped: list[str] = []
    for i, entry in enumerate(packages):
        if not isinstance(entry, dict):
            skipped.append(f"package #{i}: not a mapping")
            continue
        name = entry.get("name")
        label = str(name) if name is not None else f"package #{i}"
        if not name:
            skipped.append(f"package #{i}: no name")
            continue
        version = entry.get("version")
        if not isinstance(version, str) or not version:
            skipped.append(f"`{label}`: no pinned version - skipped, never range-guessed")
            continue
        deps.append(_pinned_dep(str(name), "PyPI", version))
    return deps, skipped


def load_cargo_lock_doc(doc: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate a parsed Cargo.lock into pinned dep entries.

    Same contract as `load_package_lock_doc`. Only registry-sourced
    crates are checkable: a `registry+` source ties the name+version
    to the crates.io identity OSV/NVD records describe. Path and git
    sources are real dependencies but their registry identity would
    be a guess (a local crate may share a name with a published one),
    so they are skipped and recorded instead.
    """
    if not isinstance(doc, dict):
        raise ValueError("Cargo.lock must be a mapping")
    if not isinstance(doc.get("version"), int):
        raise ValueError("Cargo.lock needs an integer root `version`")
    packages = doc.get("package", [])
    if not isinstance(packages, list):
        raise ValueError("Cargo.lock `package` must be a list of tables")
    deps: list[dict[str, Any]] = []
    skipped: list[str] = []
    for i, entry in enumerate(packages):
        if not isinstance(entry, dict):
            skipped.append(f"package #{i}: not a mapping")
            continue
        name = entry.get("name")
        label = str(name) if name is not None else f"package #{i}"
        if not name:
            skipped.append(f"package #{i}: no name")
            continue
        version = entry.get("version")
        if not isinstance(version, str) or not version:
            skipped.append(f"`{label}`: no pinned version - skipped, never range-guessed")
            continue
        source = entry.get("source")
        if not (isinstance(source, str) and source.startswith("registry+")):
            skipped.append(
                f"`{label}`: source `{source}` is not a registry pin "
                "(path/git/workspace) - identity would be a guess"
            )
            continue
        deps.append(_pinned_dep(str(name), "crates.io", version))
    return deps, skipped


def is_composer_branch_version(version: str) -> bool:
    """True for composer branch aliases: `dev-main`, `dev-master`, `1.0.x-dev`.

    Those are moving branches, not releases: there is no version to check, so
    they are skipped with a reason instead of being passed on as a version.
    """
    lowered = version.strip().lower()
    return lowered.startswith("dev-") or lowered.endswith("-dev")


def is_composer_lock_doc(doc: dict[str, Any]) -> bool:
    """True for a composer.lock: Composer's own hash beside a package list.

    A `packages` list alone is not a marker: an SPDX JSON document has one
    too, and read as a composer.lock it would yield no dependency and no
    error. Composer writes `content-hash` (`hash` before Composer 1.3) in
    every lock.
    """
    hashed = any(isinstance(doc.get(k), str) and doc.get(k) for k in ("content-hash", "hash"))
    return hashed and any(
        isinstance(doc.get(section), list) for section in ("packages", "packages-dev")
    )


def load_composer_lock_doc(doc: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate a parsed composer.lock into pinned Packagist dep entries.

    Returns (dependencies, skipped). Reads `packages` (runtime) and
    `packages-dev` (development). Each entry requires a name and a resolved
    version. A lock with zero packages is valid state (project has no deps).
    """
    if not isinstance(doc, dict):
        raise ValueError("composer.lock must be a mapping")
    if "packages" not in doc and "packages-dev" not in doc:
        raise ValueError("composer.lock needs a `packages` list")
    deps: list[dict[str, Any]] = []
    skipped: list[str] = []
    seen: set[tuple[str, str]] = set()
    for section in ("packages", "packages-dev"):
        pkgs = doc.get(section)
        if not pkgs:
            continue
        if not isinstance(pkgs, list):
            skipped.append(f"`{section}` is not a list")
            continue
        for i, entry in enumerate(pkgs):
            if not isinstance(entry, dict):
                skipped.append(f"{section} #{i}: not a mapping")
                continue
            name = entry.get("name")
            label = str(name) if name is not None else f"{section} #{i}"
            if not name or not isinstance(name, str):
                skipped.append(f"{section} #{i}: no name")
                continue
            dist = entry.get("dist")
            if isinstance(dist, dict) and dist.get("type") == "path":
                # A directory on the machine that wrote the lock, not a
                # Packagist release: its name proves nothing about Packagist.
                skipped.append(f"`{label}`: local path package, not a Packagist release")
                continue
            version = entry.get("version")
            if not isinstance(version, str) or not version:
                skipped.append(f"`{label}`: no pinned version - skipped, never range-guessed")
                continue
            if is_composer_branch_version(version):
                skipped.append(
                    f"`{label}`: branch version `{version}` - skipped, never range-guessed"
                )
                continue
            clean_ver = (
                version[1:]
                if version.startswith("v") and len(version) > 1 and version[1].isdigit()
                else version
            )
            key = (name.lower(), clean_ver)
            if key in seen:
                continue
            seen.add(key)
            deps.append(_pinned_dep(str(name), "Packagist", clean_ver))
    return deps, skipped


def load_nuget_lock_doc(doc: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate a parsed packages.lock.json (NuGet) into pinned dep entries.

    Structure: dependencies.<tfm>.<package_name>.resolved.
    Returns (dependencies, skipped).
    """
    if not isinstance(doc, dict):
        raise ValueError("packages.lock.json must be a mapping")
    if not isinstance(doc.get("version"), int):
        raise ValueError("packages.lock.json needs an integer `version`")
    deps_section = doc.get("dependencies")
    if not isinstance(deps_section, dict):
        raise ValueError("packages.lock.json needs a `dependencies` mapping")
    deps: list[dict[str, Any]] = []
    skipped: list[str] = []
    seen: set[tuple[str, str]] = set()
    for tfm, packages in deps_section.items():
        if not isinstance(packages, dict):
            skipped.append(f"framework `{tfm}`: not a mapping")
            continue
        for name, entry in packages.items():
            if not isinstance(entry, dict):
                skipped.append(f"`{name}` ({tfm}): not a mapping")
                continue
            if entry.get("type") == "Project":
                skipped.append(f"`{name}` ({tfm}): project reference, not a package")
                continue
            resolved = entry.get("resolved")
            if not isinstance(resolved, str) or not resolved:
                skipped.append(
                    f"`{name}` ({tfm}): no resolved version - skipped, never range-guessed"
                )
                continue
            key = (str(name).lower(), resolved)
            if key in seen:
                continue
            seen.add(key)
            deps.append(_pinned_dep(str(name), "NuGet", resolved))
    return deps, skipped


def is_uv_lock_doc(doc: dict[str, Any]) -> bool:
    """True for a uv.lock: an integer root `version` and uv's own markers.

    Cargo.lock also has an integer root `version` and `[[package]]` tables, so
    `version` alone would name the wrong format. uv writes the project's
    `requires-python` at the root, and each package's `source` as a table
    (`{ registry = ... }`); Cargo writes neither (its `source` is a string).
    Either marker is enough, so a lock without `requires-python` is still
    read as uv rather than as a Cargo.lock with every package skipped.
    """
    if not isinstance(doc.get("version"), int):
        return False
    if isinstance(doc.get("requires-python"), str):
        return True
    packages = doc.get("package")
    return isinstance(packages, list) and any(
        isinstance(p, dict) and isinstance(p.get("source"), dict) for p in packages
    )


#: Official PyPI simple index URLs. A package from any other index (a company
#: index, a mirror) is skipped: its name on pypi.org may be another project.
_PYPI_INDEXES = frozenset(
    {
        "https://pypi.org/simple",
        "https://pypi.python.org/simple",
    }
)


def _is_pypi_index(url: Any) -> bool:
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return False
    normalized = f"{parts.scheme.lower()}://{parts.netloc.lower()}{parts.path.rstrip('/')}"
    return normalized in _PYPI_INDEXES and not parts.query and not parts.fragment


def _uv_registry_is_pypi(source: Any) -> bool:
    url = source.get("registry") if isinstance(source, dict) else None
    return _is_pypi_index(url)


def _uv_source_kind(source: Any) -> str | None:
    """The single source key of a uv package (`registry`, `git`, `editable`...)."""
    if not isinstance(source, dict) or len(source) != 1:
        return None
    return next(iter(source))


def load_uv_lock_doc(doc: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate a parsed uv.lock into pinned PyPI dep entries.

    Same contract as `load_cargo_lock_doc`. Only `registry` sources are
    checkable: the project itself (`editable`/`virtual`), local `path` and
    `directory` packages, `git` checkouts and direct `url` archives are real
    dependencies, but their registry identity would be a guess, so they are
    skipped and recorded instead. So is a package from an index other than
    PyPI: the same name on pypi.org may belong to another project.
    """
    if not isinstance(doc, dict):
        raise ValueError("uv.lock must be a mapping")
    if not is_uv_lock_doc(doc):
        raise ValueError(
            "uv.lock needs an integer root `version` and `requires-python` or table sources"
        )
    packages = doc.get("package", [])
    if not isinstance(packages, list):
        raise ValueError("uv.lock `package` must be a list of tables")
    deps: list[dict[str, Any]] = []
    skipped: list[str] = []
    seen: set[tuple[str, str]] = set()
    for i, entry in enumerate(packages):
        if not isinstance(entry, dict):
            skipped.append(f"package #{i}: not a mapping")
            continue
        name = entry.get("name")
        label = str(name) if name is not None else f"package #{i}"
        if not name or not isinstance(name, str):
            skipped.append(f"package #{i}: no name")
            continue
        version = entry.get("version")
        if not isinstance(version, str) or not version:
            skipped.append(f"`{label}`: no pinned version - skipped, never range-guessed")
            continue
        source = entry.get("source")
        kind = _uv_source_kind(source)
        if kind is None:
            skipped.append(
                f"`{label}`: no usable source - not a registry pin, identity would be a guess"
            )
            continue
        if kind != "registry":
            skipped.append(
                f"`{label}`: source `{kind}` is not a registry pin "
                "(editable/virtual/path/directory/git/url) - identity would be a guess"
            )
            continue
        if not _uv_registry_is_pypi(source):
            skipped.append(
                f"`{label}`: registry `{source.get('registry')}` is not PyPI "
                "- identity would be a guess"
            )
            continue
        key = (name.lower(), version)
        if key in seen:
            continue
        seen.add(key)
        deps.append(_pinned_dep(name, "PyPI", version))
    return deps, skipped


def _uv_sha256(entry: dict[str, Any]) -> list[str]:
    """The sha256 hex digests of a uv package's sdist and wheels."""
    files = [entry.get("sdist"), *(entry.get("wheels") or [])]
    return [
        str(f["hash"]).split(":", 1)[1]
        for f in files
        if isinstance(f, dict) and str(f.get("hash", "")).startswith("sha256:")
    ]


_PIPFILE_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")
_PIPFILE_PIN = re.compile(r"==([0-9][0-9A-Za-z!+._-]*)")
_PIPFILE_SHA256 = re.compile(r"sha256:([0-9A-Fa-f]{64})")
_PIPFILE_DIRECT_SOURCES = ("git", "hg", "svn", "bzr", "path", "file", "url", "editable")


def is_pipfile_lock_doc(doc: dict[str, Any]) -> bool:
    meta = doc.get("_meta")
    return isinstance(meta, dict) and type(meta.get("pipfile-spec")) is int


def _read_pipfile_pins(
    doc: dict[str, Any],
) -> tuple[LockedDigests, list[str]]:
    """Return supported pins and their hashes together so both readers agree."""
    if not is_pipfile_lock_doc(doc):
        raise ValueError("Pipfile.lock needs an integer `_meta.pipfile-spec`")
    for group in ("default", "develop"):
        if not isinstance(doc.get(group), dict):
            raise ValueError(f"Pipfile.lock `{group}` must be a mapping")
    sources = doc["_meta"].get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("Pipfile.lock needs a non-empty `_meta.sources` list")
    indexes: dict[str, str] = {}
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("Pipfile.lock source must be a mapping")
        name, url = source.get("name"), source.get("url")
        if not isinstance(name, str) or not name or not isinstance(url, str) or name in indexes:
            raise ValueError("Pipfile.lock sources need distinct names and a URL")
        indexes[name] = url.rstrip("/")

    pins: LockedDigests = {}
    skipped: list[str] = []
    default_index = next(iter(indexes))
    for group, entries in doc.items():
        if group == "_meta":
            continue
        if not isinstance(entries, dict):
            raise ValueError(f"Pipfile.lock `{group}` must be a mapping")
        for name, entry in entries.items():
            label = f"`{group}.{name}`"
            if not isinstance(entry, dict):
                skipped.append(f"{label}: not a mapping")
                continue
            if not _PIPFILE_NAME.fullmatch(name):
                skipped.append(f"{label}: invalid package name")
                continue
            direct = next((key for key in _PIPFILE_DIRECT_SOURCES if entry.get(key)), None)
            if direct:
                skipped.append(f"{label}: {direct} source is not a registry pin")
                continue
            version = entry.get("version")
            pin = _PIPFILE_PIN.fullmatch(version) if isinstance(version, str) else None
            if pin is None:
                skipped.append(f"{label}: no exact pinned version - skipped, never range-guessed")
                continue
            index = entry.get("index", default_index)
            if not isinstance(index, str) or not _is_pypi_index(indexes.get(index)):
                skipped.append(f"{label}: index is not established as PyPI")
                continue
            package = re.sub(r"[-_.]+", "-", name).lower()
            algorithms = pins.setdefault(("PyPI", package, pin[1]), {"sha256": []})
            hashes = entry.get("hashes")
            if isinstance(hashes, list):
                for candidate in hashes:
                    if not isinstance(candidate, str):
                        continue
                    digest = _PIPFILE_SHA256.fullmatch(candidate)
                    if digest:
                        algorithms["sha256"].append(digest[1].lower())
    return pins, skipped


def load_pipfile_lock_doc(doc: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    pins, skipped = _read_pipfile_pins(doc)
    deps = [_pinned_dep(package, ecosystem, version) for ecosystem, package, version in pins]
    return deps, skipped


def _toml_module() -> Any:
    """stdlib tomllib (3.11+); on 3.10 refuse instead of adding a dependency."""
    try:
        import tomllib
    except ImportError:  # pragma: no cover - exercised only on Python 3.10
        raise ValueError(
            "TOML lockfiles (poetry.lock/Cargo.lock) need Python 3.11+ "
            "(stdlib tomllib); no new dependency was added for 3.10"
        ) from None
    return tomllib


_PNPM_MARKER = re.compile(r"(?m)^lockfileVersion\s*:")
_PNPM_JSON_MARKER = re.compile(r'"lockfileVersion"\s*:\s*"')
_PNPM_DOCUMENT_START = re.compile(r"(?m)^---[ \t]*\r?$")
_PNPM_VERSIONS = frozenset({"6.0", "9.0", "13.0"})
_PNPM_PACKAGE = re.compile(
    r"(?P<name>(?:@[A-Za-z0-9._~-]+/)?[A-Za-z0-9._~-]+)"
    r"@(?P<version>[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.+-]+)?)"
)
_PNPM_GROUPS = ("dependencies", "devDependencies", "optionalDependencies")
_PNPM_LOCAL_REF = ("link:", "workspace:")

_YARN_V1_MARKER = re.compile(r"(?m)^#\s*yarn lockfile v1\b")
_YARN_BERRY_MARKER = re.compile(r"(?m)^__metadata:\s*$")
_NPM_NAME_RE = re.compile(r"(?:@[A-Za-z0-9._~-]+/)?[A-Za-z0-9._~-]+")
_SEMVER_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.+-]+)?")
_YARN_DESCRIPTOR = re.compile(r"(?P<name>(?:@[^@/\s]+/)?[^@/\s]+)(?:@(?P<range>.*))?")
_YARN_PUBLIC_HOSTS = frozenset({"registry.yarnpkg.com", "registry.npmjs.org"})


def _yarn_v1_name(header: str) -> tuple[str | None, str]:
    """The registry name a v1 header stands for, or (None, why there is none).

    An npm alias (`alias@npm:real@^1`) is its target. A range with another
    protocol, a URL or a `user/repo` shorthand has no npm identity.
    """
    first = header.split(",", 1)[0].strip().strip("\"'")
    match = _YARN_DESCRIPTOR.fullmatch(first)
    if match and (match["range"] or "").startswith("npm:"):
        match = _YARN_DESCRIPTOR.fullmatch(match["range"].removeprefix("npm:"))
    if match is None or not _NPM_NAME_RE.fullmatch(match["name"]):
        return None, "no npm package name"
    if re.search(r"[:/]", match["range"] or ""):
        return None, "not a registry range (file, link, git or URL) - identity would be a guess"
    return match["name"], ""


def _yarn_public_path(url: str) -> str | None:
    """The decoded path of an https URL on the public npm or Yarn registry."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme != "https" or parsed.netloc.lower() not in _YARN_PUBLIC_HOSTS:
        return None
    return unquote(parsed.path)


def _parse_yarn_v1_pins(text: str) -> tuple[LockedDigests, list[str]]:
    pins: LockedDigests = {}
    skipped: list[str] = []
    current_header: str | None = None
    fields: dict[str, str] = {}

    def flush() -> None:
        if current_header is None:
            return
        name, why = _yarn_v1_name(current_header)
        version = fields.get("version", "").strip("\"'")
        integrity = fields.get("integrity", "").strip("\"'")
        if name is None:
            skipped.append(f"`{current_header}`: {why}")
            return
        if not _SEMVER_RE.fullmatch(version):
            skipped.append(f"`{name}`: no pinned version - skipped, never range-guessed")
            return
        # A local `file:` package has no `resolved`; a private registry has its
        # own host; a tarball under another name is another package.
        path = _yarn_public_path(fields.get("resolved", "").strip("\"'"))
        if path is None:
            skipped.append(f"`{name}@{version}`: not resolved from the public npm or Yarn registry")
            return
        prefix = f"/{name}/-/"
        if not path.startswith(prefix) or "/" in path[len(prefix) :]:
            skipped.append(f"`{name}@{version}`: resolved to another package's tarball")
            return
        record = pins.setdefault(("npm", name, version), {"integrity": []})
        if integrity:
            record["integrity"].extend(integrity.split())

    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        if not raw_line[0].isspace() and raw_line.rstrip().endswith(":"):
            flush()
            current_header = raw_line.rstrip()[:-1].strip()
            fields = {}
            continue
        # Two spaces are the entry's own fields; deeper lines are its dependencies.
        if re.match(r"  \S", raw_line):
            stripped = raw_line.strip()
            for key in ("version", "resolved", "integrity"):
                if stripped.startswith(f"{key} "):
                    fields[key] = stripped[len(key) + 1 :].strip()
                    break
    flush()
    if not pins and not skipped:
        raise ValueError("yarn.lock v1 contains no dependency blocks")
    return pins, skipped


def _parse_yarn_berry_pins(text: str, members: list[str]) -> tuple[LockedDigests, list[str]]:
    try:
        doc = yaml.safe_load(text)
    except (yaml.YAMLError, RecursionError) as error:
        raise ValueError(f"invalid yarn.lock YAML: {error}") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("__metadata"), dict):
        raise ValueError("yarn.lock Berry format requires a `__metadata` mapping")
    pins: LockedDigests = {}
    skipped: list[str] = []
    for key, entry in doc.items():
        if key == "__metadata":
            continue
        if not isinstance(key, str) or not isinstance(entry, dict):
            skipped.append(f"`{key}`: entry requires a string key and mapping")
            continue
        version = entry.get("version")
        resolution = entry.get("resolution")
        if not isinstance(version, str) or not _SEMVER_RE.fullmatch(version):
            skipped.append(f"`{key}`: missing pinned semver version")
            continue
        if not isinstance(resolution, str) or "@npm:" not in resolution:
            skipped.append(f"`{key}`: resolution is not an npm registry package")
            continue
        name, reference = resolution.rsplit("@npm:", 1)
        if not _NPM_NAME_RE.fullmatch(name):
            skipped.append(f"`{key}`: invalid npm package name `{name}`")
            continue
        # Berry binds the tarball URL when the registry serves it from an
        # unusual place, which is how a private registry shows up here.
        reference, bound, binding = reference.partition("::")
        if bound:
            archive = parse_qs(binding).get("__archiveUrl", [""])[0]
            if _yarn_public_path(archive) is None:
                skipped.append(f"`{key}`: archive is not from the public npm or Yarn registry")
                continue
        if reference != version:
            skipped.append(f"`{key}`: resolution `{reference}` is not version `{version}`")
            continue
        # `checksum` hashes Yarn's own cache archive, not the registry tarball,
        # so it is never returned as a digest.
        pins.setdefault(("npm", name, version), {"integrity": []})
    if not pins and not skipped:
        raise ValueError("yarn.lock Berry format contains no dependency entries")
    members += _yarn_members(doc)
    return pins, skipped


def _yarn_pins(
    text: str, members: list[str] | None = None
) -> tuple[LockedDigests, list[str]] | None:
    if _YARN_V1_MARKER.search(text):
        return _parse_yarn_v1_pins(text)
    if _YARN_BERRY_MARKER.search(text):
        return _parse_yarn_berry_pins(text, [] if members is None else members)
    return None


#: A string, or a comma directly before a closing bracket. Strings are matched
#: whole (an unterminated one to the end), so commas inside them are kept.
_STRING_OR_TRAILING_COMMA = re.compile(r'"(?:[^"\\]|\\.)*"?|,(?=\s*[}\]])', re.DOTALL)


def _drop_trailing_commas(text: str) -> str:
    """Plain JSON from the JSON that Bun and pnpm write, with trailing commas."""
    return _STRING_OR_TRAILING_COMMA.sub(lambda m: "" if m[0] == "," else m[0], text)


def _is_pnpm_json(doc: Any) -> bool:
    """npm and Bun write an integer ``lockfileVersion``; pnpm writes a string."""
    return isinstance(doc, dict) and isinstance(doc.get("lockfileVersion"), str)


def _parse_pnpm(text: str) -> list[dict[str, Any]] | None:
    """The documents of a pnpm lockfile, or None for another format.

    A project that pins pnpm itself has two: pnpm's own packages, then the
    project's. Both are installed. One unsupported document refuses the file,
    so that no package is left out silently. Version 13.0 is written as JSON
    with trailing commas, also after a first document that is YAML.
    """
    parts = _PNPM_DOCUMENT_START.split(text.removeprefix("\ufeff"))
    if not any(
        (_PNPM_JSON_MARKER if part.lstrip().startswith("{") else _PNPM_MARKER).search(part)
        for part in parts
    ):
        return None
    docs = [doc for part in parts for doc in _load_pnpm_part(part) if doc is not None]
    for doc in docs or [None]:
        _check_pnpm_doc(doc)
    return docs


def _load_pnpm_part(part: str) -> list[Any]:
    if part.lstrip().startswith("{"):
        try:
            return [json.loads(_drop_trailing_commas(part), object_pairs_hook=_unique_keys)]
        except (json.JSONDecodeError, RecursionError) as error:
            raise ValueError(f"invalid pnpm lockfile JSON: {error}") from None
    try:
        return list(yaml.safe_load_all(part))
    except (yaml.YAMLError, RecursionError) as error:
        raise ValueError(f"invalid pnpm lockfile YAML: {error}") from None


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """A repeated key is refused: pnpm might install the entry that was not read."""
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("pnpm lockfile repeats a key in one mapping")
    return found


def _check_pnpm_doc(doc: Any) -> None:
    if not isinstance(doc, dict) or str(doc.get("lockfileVersion")) not in _PNPM_VERSIONS:
        raise ValueError(
            "pnpm lockfile must declare a supported lockfileVersion (6.0, 9.0 or 13.0)"
        )
    projects = _pnpm_projects_key(doc)
    if not any(key in doc for key in ("packages", projects, "settings", *_PNPM_GROUPS)):
        raise ValueError("pnpm lockfile is missing its dependency or settings mappings")


def _pnpm_projects_key(doc: dict[str, Any]) -> str:
    return "projects" if str(doc["lockfileVersion"]) == "13.0" else "importers"


def _pnpm_workspace_skips(doc: dict[str, Any]) -> list[str]:
    section = _pnpm_projects_key(doc)
    importers = doc.get(section, {".": doc})
    if not isinstance(importers, dict):
        raise ValueError(f"pnpm lockfile `{section}` must be a mapping")
    skipped = []
    for importer, entry in importers.items():
        if not isinstance(entry, dict):
            raise ValueError(f"pnpm lockfile importer `{importer}` must be a mapping")
        for group in _PNPM_GROUPS:
            requirements = entry.get(group, {})
            if not isinstance(requirements, dict):
                raise ValueError(f"pnpm lockfile importer `{importer}` `{group}` needs a mapping")
            for package, reference in requirements.items():
                if isinstance(reference, dict):
                    # 13.0 leaves out a version that follows from the specifier.
                    reference = reference.get("version", reference.get("specifier"))
                if isinstance(reference, str) and reference.startswith(_PNPM_LOCAL_REF):
                    skipped.append(f"`{importer}:{package}`: workspace link has no npm identity")
    return skipped


def _pnpm_resolution(key: str, entry: dict[str, Any], version: str) -> Any:
    """A package's ``resolution`` with its ``integrity``, whatever the version.

    13.0 writes the integrity on the package, and a ``resolution`` only when it
    does not follow from the key.
    """
    if version != "13.0":
        return entry.get("resolution")
    resolution = entry.get("resolution", {})
    if not isinstance(resolution, dict) or "integrity" not in entry:
        return resolution
    if resolution.get("integrity", entry["integrity"]) != entry["integrity"]:
        raise ValueError(f"pnpm lockfile package `{key}` has two different integrity values")
    return {**resolution, "integrity": entry["integrity"]}


def _pnpm_pins(docs: list[dict[str, Any]]) -> tuple[LockedDigests, list[str]]:
    pins: LockedDigests = {}
    skipped: list[str] = []
    for doc in docs:
        skipped += _read_pnpm_doc(doc, pins)
    return pins, skipped


def _read_pnpm_doc(doc: dict[str, Any], pins: LockedDigests) -> list[str]:
    """Add one document's packages to ``pins``; return what was skipped."""
    lock_version = str(doc["lockfileVersion"])
    packages = doc.get("packages", {})
    if not isinstance(packages, dict):
        raise ValueError("pnpm lockfile `packages` must be a mapping")
    skipped = _pnpm_workspace_skips(doc)
    for key, entry in packages.items():
        if not isinstance(key, str) or not isinstance(entry, dict):
            skipped.append(f"`{key}`: package entry requires a string key and a mapping")
            continue
        # Version 6 prefixes registry keys with "/" and appends peer bindings in parentheses.
        package_key = key.removeprefix("/") if lock_version == "6.0" else key
        match = _PNPM_PACKAGE.fullmatch(package_key.split("(", 1)[0])
        if match is None:
            skipped.append(f"`{key}`: no pinned npm package identity (link, file, git or URL)")
            continue
        resolution = _pnpm_resolution(key, entry, lock_version)
        if not isinstance(resolution, dict):
            skipped.append(f"`{key}`: missing or invalid resolution")
            continue
        tarball = resolution.get("tarball")
        if (
            any(k in resolution for k in ("type", "repo", "commit", "directory"))
            or tarball is not None
            and (
                not isinstance(tarball, str)
                or not tarball.startswith("https://registry.npmjs.org/")
            )
        ):
            skipped.append(f"`{key}`: resolution is not from the public npm registry")
            continue
        record = pins.setdefault(("npm", match["name"], match["version"]), {"integrity": []})
        integrity = resolution.get("integrity")
        if isinstance(integrity, str):
            record["integrity"].extend(integrity.split())
    return skipped


_BUN_NPM_REGISTRY = "https://registry.npmjs.org/"


def _is_bun_doc(doc: Any) -> bool:
    """npm also has an integer ``lockfileVersion``; only Bun has ``workspaces`` beside it."""
    return (
        isinstance(doc, dict)
        and isinstance(doc.get("lockfileVersion"), int)
        and isinstance(doc.get("workspaces"), dict)
    )


def _parse_bun(text: str) -> dict[str, Any] | None:
    """``bun.lock`` is JSON with trailing commas. None when the text is something else."""
    if not text.lstrip().startswith("{"):
        return None
    try:
        doc = loads_json(_drop_trailing_commas(text), "lockfile")
    except json.JSONDecodeError:
        return None
    return doc if _is_bun_doc(doc) else None


def _bun_pins(doc: dict[str, Any]) -> tuple[LockedDigests, list[str]]:
    """Registry packages of a ``bun.lock``; everything else is skipped with a reason.

    A registry entry is ``[name@version, registry, info, integrity]``, where an
    empty registry means the public npm registry. The key is the install path,
    so an alias is read under its real name.
    """
    if doc["lockfileVersion"] not in (0, 1):
        raise ValueError("bun lockfile must declare a supported lockfileVersion (0 or 1)")
    packages = doc.get("packages", {})
    if not isinstance(packages, dict):
        raise ValueError("bun lockfile `packages` must be a mapping")
    pins: LockedDigests = {}
    skipped: list[str] = []
    for key, entry in packages.items():
        if not isinstance(entry, list) or not entry or not isinstance(entry[0], str):
            skipped.append(f"`{key}`: package entry is not a list that starts with name@version")
            continue
        name, _, version = entry[0].rpartition("@")
        if not _NPM_NAME_RE.fullmatch(name) or not _SEMVER_RE.fullmatch(version):
            skipped.append(
                f"`{key}`: no pinned npm package identity (workspace, link, file, git or URL)"
            )
            continue
        registry = entry[1] if len(entry) > 1 else None
        if not isinstance(registry, str) or (
            registry and not registry.startswith(_BUN_NPM_REGISTRY)
        ):
            skipped.append(f"`{key}`: resolution is not from the public npm registry")
            continue
        record = pins.setdefault(("npm", name, version), {"integrity": []})
        integrity = entry[3] if len(entry) > 3 else None
        if isinstance(integrity, str):
            record["integrity"].extend(integrity.split())
    return pins, skipped


def _npm_members(doc: dict[str, Any]) -> list[str]:
    """``packages`` keys of a package-lock.json outside ``node_modules``."""
    packages = doc.get("packages")
    if not isinstance(packages, dict):
        return []
    return [
        str(key)
        for key in packages
        if key and "node_modules/" not in str(key) and not str(key).startswith("node_modules")
    ]


def _pnpm_members(docs: list[dict[str, Any]]) -> list[str]:
    return [str(key) for doc in docs for key in doc.get(_pnpm_projects_key(doc)) or {}]


def _yarn_members(doc: dict[str, Any]) -> list[str]:
    """Directories of a Berry lockfile's ``name@workspace:directory`` resolutions.

    Yarn v1 records no members.
    """
    resolutions = (entry.get("resolution") for entry in doc.values() if isinstance(entry, dict))
    return [
        text.partition("@workspace:")[2]
        for text in resolutions
        if isinstance(text, str) and "@workspace:" in text
    ]


def read_lockfile_members(path: str) -> tuple[list[dict[str, Any]], list[str], str, list[str]]:
    """``read_lockfile`` plus the workspace directories the lockfile names itself.

    They are relative to the lockfile, as npm, pnpm, Yarn Berry and Bun record
    them. A glob is never expanded, and a file that is refused names none.
    """
    members: list[str] = []
    deps, skipped, fmt = _read_lockfile(path, members)
    return deps, skipped, fmt, members


def read_lockfile(path: str) -> tuple[list[dict[str, Any]], list[str], str]:
    """One lockfile from disk -> (dependencies, skipped, format).

    Format is detected from unambiguous structural markers, never
    from the filename: JSON with an integer `lockfileVersion` is npm;
    TOML with `metadata.lock-version` is poetry; TOML with an integer root
    `version` is Cargo. YAML with pnpm's lock version and package or importer
    structure is pnpm, and so is JSON with a string `lockfileVersion`.
    JSON with both an integer `lockfileVersion` and
    `workspaces`, with or without trailing commas, is Bun. All formats share the SBOM-sized cap.
    """
    return _read_lockfile(path, [])


def _read_lockfile(path: str, members: list[str]) -> tuple[list[dict[str, Any]], list[str], str]:
    """``read_lockfile``, adding the workspace directories it names to ``members``."""
    data = read_bytes(path, MAX_LOCKFILE_BYTES, "lockfile")
    try:
        doc = loads_json(data, "lockfile")
    except (json.JSONDecodeError, UnicodeDecodeError):
        doc = None
    if isinstance(doc, dict) and not _is_bun_doc(doc) and not _is_pnpm_json(doc):
        if isinstance(doc.get("lockfileVersion"), int):
            members += _npm_members(doc)
            return (*load_package_lock_doc(doc), "npm")
        if is_composer_lock_doc(doc):
            return (*load_composer_lock_doc(doc), "composer")
        if is_pipfile_lock_doc(doc):
            return (*load_pipfile_lock_doc(doc), "pipfile")
        if isinstance(doc.get("version"), int) and isinstance(doc.get("dependencies"), dict):
            return (*load_nuget_lock_doc(doc), "nuget")
        raise ValueError(
            "valid JSON but no integer `lockfileVersion`, composer `content-hash` with a "
            "`packages` list, Pipfile `_meta.pipfile-spec`, or NuGet `dependencies` mapping"
            " - not a recognised lockfile"
        )
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValueError(f"lockfile is not UTF-8 text: {e}") from None
    if _GO_SUM_LINE.match(text.lstrip("\ufeff\r\n\t ")) or os.path.basename(path) == "go.sum":
        raise ValueError(
            "go.sum lists checksums, not the versions a build uses: it can name versions the "
            "project never selected; read the go.mod beside it instead (`--manifest go.mod`)"
        )
    bun_doc = _parse_bun(text)
    if bun_doc is not None:
        pins, skipped = _bun_pins(bun_doc)
        members += [str(key) for key in bun_doc["workspaces"]]
        deps = [_pinned_dep(package, ecosystem, version) for ecosystem, package, version in pins]
        return deps, skipped, "bun"
    pnpm_docs = _parse_pnpm(text)
    if pnpm_docs is not None:
        pins, skipped = _pnpm_pins(pnpm_docs)
        members += _pnpm_members(pnpm_docs)
        deps = [_pinned_dep(package, ecosystem, version) for ecosystem, package, version in pins]
        return deps, skipped, "pnpm"
    yarn_result = _yarn_pins(text, members)
    if yarn_result is not None:
        pins, skipped = yarn_result
        deps = [_pinned_dep(package, ecosystem, version) for ecosystem, package, version in pins]
        return deps, skipped, "yarn"
    tomllib = _toml_module()
    try:
        toml_doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"lockfile is neither npm JSON nor valid TOML: {e}") from None
    if is_pylock_doc(toml_doc):
        raise ValueError(
            "pylock.toml (PEP 751) is not supported yet: none of its packages were read; "
            "use the lockfile or requirements file it was exported from"
        )
    if _has_poetry_lock_version(toml_doc):
        return (*load_poetry_lock_doc(toml_doc), "poetry")
    if is_uv_lock_doc(toml_doc):
        return (*load_uv_lock_doc(toml_doc), "uv")
    if isinstance(toml_doc.get("version"), int):
        return (*load_cargo_lock_doc(toml_doc), "cargo")
    raise ValueError(
        "TOML input with neither a poetry `lock-version` marker nor a Cargo "
        "root `version` - refusing to guess the lockfile format"
    )


#: ``example.com/mod v1.2.3 h1:<hash>=`` or ``example.com/mod v1.2.3/go.mod h1:<hash>=``.
_GO_SUM_LINE = re.compile(r"\S+ v\S+ h1:\S+[ \t]*(\r?\n|$)")

#: (ecosystem, name, version) -> {"sha256": [...]} (PyPI) or {"integrity": [...]} (npm)
LockedDigests = dict[tuple[str, str, str], dict[str, list[str]]]

#: Formats, as ``read_lockfile`` names them, whose digests ``lockfile_digests``
#: returns. Callers that check digests ask this set, so a new npm or PyPI
#: reader cannot be read by the gate with its digests left unchecked
#: (tests/test_gate_bypass.py sorts every format into this set or out of it).
DIGEST_FORMATS = frozenset({"npm", "poetry", "uv", "pipfile", "pnpm", "yarn", "bun"})


def _npm_v1_entries(node: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every (name, entry) of a v1 lock's nested ``dependencies``, iteratively."""
    stack = [node]
    while stack:
        for name, entry in stack.pop().items():
            if isinstance(entry, dict):
                yield str(name), entry
                if isinstance(entry.get("dependencies"), dict):
                    stack.append(entry["dependencies"])


def _npm_digests(doc: dict[str, Any]) -> LockedDigests:
    """The ``integrity`` values of a package-lock.json, v1 to v3.

    npm installs one package version at several paths, each with its own
    ``integrity``: they are joined, so no copy hides another's. A copy without
    one, beside copies that have one, adds an empty string: no usable digest,
    but a difference from a base where every copy was hashed. Copies inside
    another package's tarball (``inBundle``, v1 ``bundled``) never have one.
    """
    entries: list[tuple[str, dict[str, Any]]] = []
    packages = doc.get("packages")
    if isinstance(packages, dict):
        entries = [
            (_npm_package_name(str(key), entry), entry)
            for key, entry in packages.items()
            if "node_modules/" in str(key) and isinstance(entry, dict) and not entry.get("link")
        ]
    elif isinstance(doc.get("dependencies"), dict):
        entries = list(_npm_v1_entries(doc["dependencies"]))
    found: dict[tuple[str, str, str], set[str]] = {}
    for name, entry in entries:
        version, integrity = entry.get("version"), entry.get("integrity")
        # A v1 version can be a git URL or an `npm:` alias: not a registry pin.
        if not isinstance(version, str) or ":" in version:
            continue
        values = integrity.split() if isinstance(integrity, str) else []
        if values or not (entry.get("inBundle") or entry.get("bundled")):
            found.setdefault(("npm", name, version), set()).update(values or [""])
    return {key: {"integrity": sorted(v)} for key, v in found.items() if v != {""}}


def lockfile_digests(path: str) -> LockedDigests:
    """The digests an npm or PyPI lockfile pins, per package (T-B4).

    Kept apart from ``read_lockfile`` on purpose: the dependency entries the
    verdict engine, contracts and ledger consume stay exactly as they were.
    Values are returned as written; ``core.digest_integrity`` validates them
    before any use. Only the ecosystems ``digest_integrity`` can check have a
    branch here: npm and PyPI. Composer and NuGet lockfiles are read for
    dependencies, but their digests are not verified yet, so returning them
    would make every PHP/.NET package change fail the gate as unchecked.
    """
    data = read_bytes(path, MAX_LOCKFILE_BYTES, "lockfile")
    try:
        doc = loads_json(data, "lockfile")
    except (json.JSONDecodeError, UnicodeDecodeError):
        doc = None
    out: LockedDigests = {}
    if (
        isinstance(doc, dict)
        and isinstance(doc.get("lockfileVersion"), int)
        and not _is_bun_doc(doc)
    ):
        return _npm_digests(doc)
    if isinstance(doc, dict) and is_pipfile_lock_doc(doc) and not _is_pnpm_json(doc):
        pins, _ = _read_pipfile_pins(doc)
        return {
            key: {"sha256": sorted(set(digests["sha256"]))}
            for key, digests in pins.items()
            if digests["sha256"]
        }
    try:
        lock_text = data.decode("utf-8")
        bun_doc = _parse_bun(lock_text)
        if bun_doc is not None:
            pins, _ = _bun_pins(bun_doc)
            return {
                key: {"integrity": sorted(set(value["integrity"]))}
                for key, value in pins.items()
                if value["integrity"]
            }
        pnpm_docs = _parse_pnpm(lock_text)
        if pnpm_docs is not None:
            pins, _ = _pnpm_pins(pnpm_docs)
            return {
                key: {"integrity": sorted(set(value["integrity"]))}
                for key, value in pins.items()
                if value["integrity"]
            }
        yarn_result = _yarn_pins(lock_text)
        if yarn_result is not None:
            pins, _ = yarn_result
            return {
                key: {"integrity": sorted(set(value["integrity"]))}
                for key, value in pins.items()
                if value["integrity"]
            }
        toml_doc = _toml_module().loads(lock_text)
    except Exception:  # not TOML, not UTF-8, or no tomllib (3.10): no digests
        return out
    if is_uv_lock_doc(toml_doc):
        for entry in toml_doc.get("package") or []:
            if not isinstance(entry, dict):
                continue
            name, version = entry.get("name"), entry.get("version")
            if not _uv_registry_is_pypi(entry.get("source")):
                continue
            hashes = _uv_sha256(entry)
            if isinstance(name, str) and isinstance(version, str) and hashes:
                known = out.get(("PyPI", name, version), {}).get("sha256", [])
                out[("PyPI", name, version)] = {"sha256": sorted({*known, *hashes})}
        return out
    if not _has_poetry_lock_version(toml_doc):
        return out
    for entry in toml_doc.get("package") or []:
        if not isinstance(entry, dict):
            continue
        name, version = entry.get("name"), entry.get("version")
        hashes = [
            str(f.get("hash"))
            for f in entry.get("files") or []
            if isinstance(f, dict) and str(f.get("hash", "")).startswith("sha256:")
        ]
        if isinstance(name, str) and isinstance(version, str) and hashes:
            known = out.get(("PyPI", name, version), {}).get("sha256", [])
            digests = {h.split(":", 1)[1] for h in hashes}
            out[("PyPI", name, version)] = {"sha256": sorted({*known, *digests})}
    return out
