# Check your project's dependencies with OpenPulse in 10 minutes

OpenPulse compares the exact dependency versions in a lockfile with evidence about changes in upstream projects, such as a version reaching end of support. It helps you decide what to investigate or update; it is research software, not a guarantee that a project is secure.

## 1. Install the right package

You'll need Python 3.10 or newer, Git, and internet access for installation. Start in a directory where you're comfortable creating a virtual environment. The commands below use Bash.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "ikarus-openpulse @ git+https://github.com/IkarusAILabs/OpenPulse@v0.26.0"
openpulse check --help
```

The package is **`ikarus-openpulse`**, but the command is **`openpulse`**. Don't install the similarly named `openpulse` package from PyPI; it belongs to a different project. The command above pins a Git release. For the currently recommended version, see the [installation instructions](../README.md#get-started). You don't need the optional MCP extra for a terminal check.

If your shell can't find `openpulse`, confirm that the virtual environment is active and that `python -m pip show ikarus-openpulse` reports the installed package.

## 2. Run one check with the example files

A lockfile is the file your package manager writes to record the versions it resolved. Start with two small practice files that are already in this repository: the [Poetry lockfile](../data/fixtures/lockfiles/poetry.lock) is your dependency list, and the [Django end-of-support fixture](../data/fixtures/django-eol/event.json) is the recorded upstream event to check against.

```bash
git clone --depth 1 --branch v0.26.0 https://github.com/IkarusAILabs/OpenPulse.git openpulse-example
cd openpulse-example
openpulse check --lockfile data/fixtures/lockfiles/poetry.lock \
  --event data/fixtures/django-eol/event.json --replay --ledger '' --webhook ''
```

The clone downloads the examples, but the check itself reads those local files; it doesn't install anything from the lockfile. `--replay` is for this recorded example. It removes the evidence freshness bound and should not be used to clear a present-day dependency. The empty `--ledger` and `--webhook` arguments turn off detection history and webhook delivery for this one-off check.

## 3. Read the result before doing anything

In the example, the two pinned entries are checked and the unpinned one is skipped. Among the lines printed, look for these:

```text
! skipped: `requests`: no pinned version - skipped, never range-guessed
❓ celery==5.4.0: UNKNOWN — evaluated, no applicable evidence
🚨 django==4.2: AFFECTED (AFFECTS_VERSION)
1/2 dependencies affected
```

They mean:

| Entry | What the report tells you |
| --- | --- |
| `django==4.2` | **Affected.** The pinned version falls inside the scope of the recorded Django event. Confirm the source and plan a supported-version update. |
| `celery==5.4.0` | **Unknown.** This input contains no applicable evidence for Celery. The check hasn't established that this version is unaffected. |
| `requests` | **Skipped.** This fixture has no pinned version for it. OpenPulse does not guess a version from the package name or a range. |

With advisory evidence you may also see a line such as `⚠️ torch==2.13.0: PACKAGE MATCH, version not confirmed (AFFECTS_PACKAGE)`. An advisory names the package, but OpenPulse could not establish whether it covers your version. Read the advisory before acting. The result still counts as affected, in the total and for `--fail-on`.

A **related** finding tells you that an event and a dependency are connected in some way. It does not establish that your exact version is affected. Likewise, **unknown** doesn't mean safe. Check the cited evidence and the version it covers, especially before upgrading, blocking a build, or deciding that no change is needed. If nothing is reported, check what was scanned and skipped before drawing a conclusion. The [research status](../README.md#research-status) explains the limits of the evidence.

## 4. Check your own project

`check` only compares your dependencies with the evidence you give it. The example came with an event file; your project won't have one, and a bare `openpulse check --lockfile` would report every dependency as unknown. Gather evidence first with `openpulse discover`, then check against what it wrote. From your project's directory, with the virtual environment still active:

```bash
openpulse discover --lockfile poetry.lock --out openpulse-evidence

args=()
for f in openpulse-evidence/*.json; do [ -e "$f" ] && args+=(--event "$f"); done
[ -d openpulse-evidence/bundles ] && args+=(--raw-bundle-dir openpulse-evidence/bundles)
openpulse check --lockfile poetry.lock --ledger '' "${args[@]}"
```

Replace `poetry.lock` with your own lockfile, such as `package-lock.json`. `discover` needs internet access: it sends package names to the OSV advisory database and looks up the GitHub repositories and Docker images your dependencies name. Don't add `--replay` here; it is only for recorded examples. You can delete `openpulse-evidence` afterwards.

`discover` asks about at most 500 packages. If your lockfile has more, it prints the `--max-packages` value that covers them all. A package it did not ask about reads `UNKNOWN — not queried`, with the reason, never `evaluated`, and `check --strict` and `--fail-on` then exit 1.

`discover` finds security advisories and changes to those repositories and images. It does **not** look up end-of-support dates, so this check won't tell you that a release line like Django 4.2 has ended unless you also pass an event for it. For that, use the `check_dependency_file` tool in the [MCP server](MCP.md), which looks up lifecycle dates for the projects OpenPulse knows.

## 5. Choose your next step

For a recurring check, see the [GitHub Action guide](GITHUB_ACTION.md). By default the Action checks against four bundled curated events, so read its `events`, `trust` and `registry-changes` inputs to choose what it looks for. On pull requests, the guide recommends passing the checked-out lockfile path so the Action inspects the proposed changes rather than rediscovering the default branch. Start by reviewing the job summary so you can see what it covers.

If you want an AI coding tool to ask OpenPulse for evidence while you manage dependencies, see the [MCP setup guide](MCP.md). It explains the extra install and client configuration. Keep the same habit either way: look at the sources, confirm the dependency version, and treat what the tool could not establish as unresolved.
