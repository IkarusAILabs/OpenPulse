# OpenPulse — Evidence for Dependency Decisions

[![ci](https://github.com/IkarusAILabs/OpenPulse/actions/workflows/ci.yml/badge.svg)](https://github.com/IkarusAILabs/OpenPulse/actions/workflows/ci.yml)
[![latest release](https://img.shields.io/github/v/release/IkarusAILabs/OpenPulse?label=release)](https://github.com/IkarusAILabs/OpenPulse/releases/latest)
[![license](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](https://github.com/IkarusAILabs/OpenPulse/blob/main/LICENSE)
![python](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg)

> **Know why you trust your dependencies, and know when they change underneath you.**
>
> OpenPulse produces cited, machine-readable evidence for the two moments a dependency decision is made: **before** a package comes in (is it what it claims to be?), and **after** it is in (did something change upstream that affects us?). It answers where those decisions happen: in AI coding agents, in pre-commit and CI gates, and in the tools security teams already use.

**On this page:** [Before and after installation](#two-moments-two-sets-of-questions) · [AI coding agents](#how-openpulse-helps-ai-coding-agents) · [Get started](#get-started) · [Enforce a policy](#enforce-it-a-policy-and-a-gate) · [Released or experimental](#released-and-experimental) · [Research](#research-and-evaluation) · [Known limits](#known-limits) · [Commands](#command-reference) · [Docs](#docs)

## Two moments, two sets of questions

**Before installation: is this dependency what it claims to be?** These checks cover PyPI and npm.

| Question | Where the answer comes from |
|---|---|
| Is the package genuine? | Its repository link, its publisher and how its name compares with popular ones. These give evidence to review, never a "genuine" label |
| Does this version exist? | The package registry. A name that an AI agent invented is not there |
| Does the artifact match its digest? | The hash in your lockfile, compared with what the registry publishes |
| Is its provenance established? | Signed build attestations of PyPI releases (needs the `provenance` extra, see [docs/MCP.md](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/MCP.md)) |
| Is it known to be malicious, or could it be confused with a private package? | OSV malicious-package records, and your list of private names |
| Should it be installed? | Your [trust policy](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/TRUST_POLICY.md), applied by `openpulse gate` |

**After installation: did something change upstream, and does it affect us?**

| Question | Where the answer comes from |
|---|---|
| Has the project reached end of life, or lost support? | Lifecycle dates and curated events, compared with your version |
| Has its ownership changed? | Observations of its repository over time (experimental) |
| Has its distribution or licence changed? | Registry records and curated events |
| Does a vulnerability affect our exact version? | OSV advisories, matched to the version you pinned |
| Do we need to act? | A verdict with its sources. *Unknown* is reported as unknown, never as not affected |

OpenPulse is the **Software Ecosystem Evidence Plane** of the [Ikarus AI Labs research programme](https://ikaruslabs.net/research) on Evidence-Based Assurance for AI-Mediated Software Change.

## Research status

OpenPulse is **academic research software**. It is developed by [Ikarus AI Labs](https://ikaruslabs.net), a non-profit research initiative based in Cambridge, UK. It is one of three research instruments in the programme [Evidence-Based Assurance for AI-Mediated Software Change](https://ikaruslabs.net/research), alongside [SafeAI](https://github.com/IkarusAILabs/SafeAI) and [HaltAI](https://github.com/IkarusAILabs/HaltAI). See the [OpenPulse project page](https://ikaruslabs.net/openpulse), and [how the projects relate](#openpulse-within-ikarus-ai-labs).

- **What it is.** A working implementation built to study one question: what evidence should exist before a dependency is reported as affected, as not affected, or as trustworthy enough to add? The technical report [TR-2026-01](https://github.com/IkarusAILabs/OpenPulse/blob/main/papers/tr-2026-01/OpenPulse-TR-2026-01.pdf) describes its decision model and an audit of release v0.8.0.
- **What it is not.** The current releases are not a commercial product, and OpenPulse is not a certified security control.
  - Evidence and coverage remain bounded. The report and [Known limits](#known-limits) list them.
  - Nothing beyond the Apache-2.0 licence is offered today: no warranty and no service level.
  - Ikarus AI Labs plans separate commercial releases later. Published releases keep their Apache-2.0 licence.
  - Review a verdict before acting on it. *Related* does not mean affected, *unknown* does not mean not affected, and no finding does not mean safe.
- **How to read its claims.** The programme separates what is *established* (backed by published or reproducible evidence) from what is *observed* in the current implementation and what is still a *hypothesis*. The report's retrospective study is exploratory. Its prospective, independently labelled evaluation has not yet been run.
- **Collaboration.** We welcome independent replication, annotation and evaluation. The evaluation protocol is open ([`evaluation/REGISTRATION.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/evaluation/REGISTRATION.md)). Contact us through [ikaruslabs.net](https://ikaruslabs.net).

<img width="1024" height="1024" alt="OpenPulse" src="https://github.com/user-attachments/assets/f7e4b9c9-6f7c-49fa-8950-a5d1594829b7" />

## What OpenPulse offers

AI coding agents add and upgrade dependencies faster than anyone reviews them, and most of what can go wrong with a dependency never becomes a CVE: a name an agent invented and an attacker registered, a lockfile hash swapped for another artifact, a release published by someone new, an image catalog moved behind a subscription, a release line that reached end of life. OpenPulse turns those into evidence a person, a pipeline or an agent can act on.

| Your question | What OpenPulse gives you | Where |
|---|---|---|
| *Is this package what it claims to be?* | Trust evidence for PyPI and npm packages: published malicious-package records, registry existence, lockfile digests, build provenance, repository linkage, dependency confusion, lookalike names, and reputation indicators | AI agents ([MCP](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/MCP.md)), `openpulse trust` |
| *Should this change be allowed in?* | A deterministic trust policy that fails pre-commit, CI and `check`/`attest` runs on the conditions you prohibit, and fails closed when it cannot check | `openpulse gate`, pre-commit hook, [GitHub Action](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/GITHUB_ACTION.md), [policy](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/TRUST_POLICY.md) |
| *Something changed upstream. Does it affect us?* | Applicability verdicts for your exact versions and images against curated, evidence-gated upstream events: end of life and support, distribution, licence, ownership and breaking changes, plus OSV advisories | `openpulse check`, `attest`, `digest`, `warnings`, the Action |
| *What is happening in the projects we depend on?* | Monthly intelligence and lifecycle reports over a 107-project catalog, with registry observation and discovery, published each month at [openpulse.ikaruslabs.net](https://openpulse.ikaruslabs.net/) | `openpulse report`, `lifecycle-report`, `observe`, `sweep`, `discover` |
| *How do we prove what we checked?* | Evidence contracts (JSON Schema, content-hashed) and SARIF, DefectDojo and Dependency-Track exports built from them | [`docs/EVIDENCE_CONTRACT.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/EVIDENCE_CONTRACT.md), [`docs/INTEGRATIONS.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/INTEGRATIONS.md) |

What makes the evidence usable:

- **Evidence, not scores.** Every result cites its sources and states one status from a closed vocabulary. There is no risk score and no SAFE status. Indicators are reported one by one and never summed.
- **Unknown stays unknown.** A source that did not answer, a spent lookup budget, or an unreadable file is reported as not established, never as clean. The pre-install gate fails closed on it.
- **Measured false positives.** How often an indicator fires on real, legitimate packages is measured and published ([`docs/research/TRACK_T_MEASUREMENTS.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/research/TRACK_T_MEASUREMENTS.md)). One without a measured rate is labelled experimental. A policy can prohibit an indicator only for packages you name.
- **Honest verdicts.** `RELATED ≠ AFFECTED`, `AFFECTS_PROJECT ≠ AFFECTS_VERSION`, `UNKNOWN ≠ NOT_AFFECTED`. A NOT_AFFECTED needs a complete scope, a resolved identity and evidence fetched within 90 days.
- **No model in the decision path.** Verdicts, trust statuses and policy decisions are deterministic code. Upstream text is never passed to an agent as instructions.

## How OpenPulse helps AI coding agents

A coding agent picks a package and a version in seconds, often from memory. The name may not exist, the version may be out of support, and nobody may look before it is installed. OpenPulse gives the agent evidence to ask for, and gives you a check that does not depend on the agent.

1. **Ask.** Before it changes a dependency, the agent calls OpenPulse through [MCP](https://modelcontextprotocol.io): does this version exist, is it supported, which advisories apply to it, what do the trust checks say?
2. **Decide.** The answer lists the sources and everything that could not be established, so the agent can choose another version or ask you.
3. **Enforce.** An agent can skip the question or ignore the answer. A [policy and a gate](#enforce-it-a-policy-and-a-gate) in CI hold every change to the same rules, whoever made it.

| Tool | Answers |
|---|---|
| `dependency_status` | For one package version or image: end of life or support, curated upstream changes, OSV advisories for *this* version, and a `trust` block with every trust check |
| `check_dependency_file` | The same verdicts for every pinned entry of a manifest, lockfile, SBOM or image list, with trust checks for the dependencies a change adds (`base_path`) or for all of them |
| `project_lifecycle` | Which release lines of a project are still supported, so the agent can pick one |

Every tool is read-only, and file checks are confined to the project root. Whether this evidence changes what agents choose is an [open research question](#research-and-evaluation).

## Get started

**New to OpenPulse?** [Check your project's dependencies in 10 minutes](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/GETTING_STARTED.md) walks through one example check and how to read it. The steps below show the trust checks, the gate and the agent connection.

**1. Install.** You need Git and Python 3.11 or newer (3.10 works without the `[mcp]` extra). Use a virtual environment:

```bash
pip install "ikarus-openpulse[mcp] @ git+https://github.com/IkarusAILabs/OpenPulse@v0.27.2"
```

> **Install name:** OpenPulse is distributed as **`ikarus-openpulse`**. The name `openpulse` on PyPI belongs to an unrelated project (OpenQASM's pulse AST), so never `pip install openpulse`. Until `ikarus-openpulse` is published on PyPI, install from the pinned release tag as shown. The command you run is still `openpulse`.

**2. Look at the trust evidence for a file.** This only reports, and it needs internet access. Try it on your own file, or on two lines where the second version does not exist:

```text
flask==3.1.0
requests==99.0.0
```

```bash
openpulse trust requirements.txt
```

Among the results:

```text
! requests 99.0.0 (PyPI) registry_existence VERIFIED_FAILURE: version not found in registry pypi.org at …; an identity fact, not evidence of malice
```

**3. Connect your coding agent.** For Claude Code:

```bash
claude mcp add openpulse -- openpulse mcp
```

Cursor, VS Code with Copilot and other clients: [docs/MCP.md](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/MCP.md).

### Enforce it: a policy and a gate

Write `.openpulse/policy.yml`:

```yaml
version: 1
prohibit:
  - confirmed_malicious              # an OSV MAL- record, cited
  - not_found_in_registry            # a name nobody published (or an agent invented)
  - digest_mismatch                  # a locked artifact the registry does not serve
  - condition: lookalike_name        # indicators must name the packages they apply to
    packages: ["npm:@acme/*"]
blocklist:
  - "npm:event-stream"
```

Run the gate before anything is installed. With the two-line file above, it refuses the second entry and exits with `1`:

```bash
openpulse gate requirements.txt
```

```text
policy: PROHIBITED not_found_in_registry: PyPI:requests==99.0.0 - version not found in registry pypi.org at …; an identity fact, not evidence of malice
policy: 1 violation(s): gate failed
policy outcome: VIOLATION
```

In CI, check only what a change adds:

```bash
openpulse gate requirements.txt poetry.lock --base-ref origin/main   # before pip install
```

- **What is checked:** with `--base-ref`, only dependencies added or changed since the ref; the blocklist covers everything.
- **Exit codes:** 0 passes, 1 is a violation, 2 is a usage error or a file it cannot read.
- **When a check could not run:** a prohibited check that could not run fails the gate, unless the policy says `unchecked: pass`.
- **Gate the lockfile.** Entries without an exact version, such as `flask>=3`, are not checked and do not fail the gate. Read the number of checked dependencies in the output.
- **Where it runs:** in CI, as a pre-commit hook (add the `openpulse-gate` hook from this repository to your `.pre-commit-config.yaml`), and as the GitHub Action's `gate` input. The Action reads the policy from the base branch, so a pull request cannot weaken its own gate.
- **Make it binding:** a local hook can be skipped. Make the CI job a required check.

Conditions, labels and bypass routes: [docs/TRUST_POLICY.md](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/TRUST_POLICY.md).

### In GitHub Actions

Run OpenPulse on every pull request that touches a dependency file, and on a schedule to catch upstream changes no pull request triggered ([a scheduled watch](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/GITHUB_ACTION.md#example-a-scheduled-watch-catches-upstream-changes-with-no-pr) tells you once about each). You get a job summary, SARIF for Code Scanning and evidence contracts. Pin the action to a full commit SHA:

```yaml
permissions:
  contents: read
steps:
  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
    with: {persist-credentials: false}
  - uses: IkarusAILabs/OpenPulse@<full-commit-sha> # v0.27.2
    with:
      manifest: requirements.txt
      fail-on: action        # fail only on ACTION/CRITICAL upstream findings
      trust: pull-request    # trust-check what the pull request adds or changes
```

Inputs, permissions, SARIF levels and full workflows: [docs/GITHUB_ACTION.md](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/GITHUB_ACTION.md).

### Upstream change checks from the command line

The reference case and the sample events are files in this repository, so these commands need a clone:

```bash
git clone https://github.com/IkarusAILabs/OpenPulse.git && cd OpenPulse
pip install -e ".[dev]"
openpulse demo-bitnami                     # the reference case, offline
openpulse check --lockfile data/fixtures/lockfiles/poetry.lock --event data/fixtures/django-eol/event.json --replay
```

To check your own lockfile, gather evidence first with `openpulse discover`: see [step 4 of the guide](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/GETTING_STARTED.md#4-check-your-own-project). More commands are in the [Command reference](#command-reference).

## Trust evidence: before a dependency comes in

Track T of the [roadmap](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/ROADMAP.md), *AI Dependency Trust Assurance*. Each check is evidence to review and never part of an upstream-change verdict. They run for PyPI and npm packages.

| Check | Question | Strongest result | Measured on legitimate packages |
|---|---|---|---|
| `malicious` | Does OSV publish a malicious-package (`MAL-`) record for it? | CONFIRMED_MALICIOUS, with the record cited | cited record |
| `registry_existence` | Do the package and version exist in their registry? (A name an agent invented does not.) | VERIFIED_FAILURE | failed check |
| `digest_integrity` | Is each hash a lockfile pins one the registry publishes? | VERIFIED_FAILURE | failed check |
| `provenance` | Do the PyPI release's PEP 740 attestations verify (Sigstore), and from which repository? | VERIFIED_FAILURE | failed check |
| `repository_linkage` | Is the package from the GitHub repository its metadata claims (starjacking)? | VERIFIED_FAILURE, or an indicator | failed check; indicator experimental |
| `dependency_confusion` | Does a public package carry one of your private names? | indicator | experimental |
| `lookalike` | Does the name resemble a popular one (separator, edit distance, confusable, scope)? | indicator | 18.8% of popular npm names |
| `publisher_change` | Was this release published by an account or provenance publisher the earlier releases did not use? | indicator | 4.6% of npm releases, 0.7% of PyPI releases |
| `repository_moved` | Does the claimed repository now answer under another name? | indicator | 4.1% of repositories |
| `young_popular_repository` | Is the repository younger than 180 days with at least 1000 stars? | indicator | experimental |

An indicator (SUSPICIOUS_INCONCLUSIVE) is never a verdict: legitimate projects change maintainers, move to organisations and launch to many stars. `publisher_change`, `repository_moved` and `young_popular_repository` shipped in v0.16.0. Rates and method: [`docs/research/TRACK_T_MEASUREMENTS.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/research/TRACK_T_MEASUREMENTS.md).

Where the evidence goes:

- **Agents:** the `trust` block in `dependency_status` and `check_dependency_file`, with what needs attention listed first.
- **People:** `openpulse trust FILE [--base EARLIER]` (report-only) and `openpulse confusion` for your private names.
- **Gates:** the trust policy in `openpulse gate`, `check --policy`, `attest --policy` and the Action.
- **Records:** `attest --trust` writes each dependency's checks into the evidence contract's `trust_assurance` (contract 2.4.0), covered by its content hash, and into SARIF and DefectDojo.

## Upstream change intelligence: after it is in

<img width="1024" height="1024" alt="The problem we solve" src="https://github.com/user-attachments/assets/be884e68-0482-4954-aba1-907286d258c6" />

In July 2025, Bitnami announced that from **28 August 2025** its public `docker.io/bitnami` catalog would stop publishing versioned images: existing tags moved to an unmaintained `bitnamilegacy` archive, and production use needed a subscription. Pipelines, Helm releases and production pulls broke, and no CVE was ever filed, so no scanner fired.

| Signal | Example | Covered by traditional SCA? |
|---|---|---|
| CVE | Critical vulnerability | ✅ |
| End of life or support | A release line stops receiving fixes | ⚠️ partial |
| Licence change | Open source to restrictive or commercial | ⚠️ partial |
| Distribution change | Registry or image deleted, tags moved | ❌ |
| Support model change | Community to paid subscription | ❌ |
| Ownership or maintainer change | Project transferred, maintainer leaves | ❌ |
| Breaking change | Major incompatible release | ⚠️ partial |

How OpenPulse answers *"does it affect us?"*:

- **Evidence-gated events.** Every event carries source URLs, announcement and effective dates, and a confidence level (`CONFIRMED`, `CORROBORATED`, `EMERGING`, `UNVERIFIED`). A source counts as official only when its host is on the project's allowlist, and sources sharing a registrable domain count once. `UNVERIFIED` can never produce an `ACTION`.
- **Identity before impact.** `docker.io/bitnami/redis` and `docker.io/redis` are different projects, so a Bitnami distribution event alerts Bitnami users without false-alarming upstream Redis users. Untrusted identity mappings cap the verdict.
- **Your exact versions.** Watchlists, CycloneDX and SPDX SBOMs, image lists, lockfiles (`package-lock.json`, `npm-shrinkwrap.json`, `poetry.lock`, `uv.lock`, `Cargo.lock`, `Pipfile.lock`, `pnpm-lock.yaml`, `yarn.lock`, `bun.lock`, `composer.lock`, or `packages.lock.json`), `requirements.txt` and its variants (`requirements-dev.txt`, `requirements/*.txt`, `constraints.txt`, in repositories), `pyproject.toml`, `pom.xml`, `go.mod`, `Cargo.toml`, and whole GitHub repositories (commit- and blob-pinned, with stated inspection coverage) all go through one verdict engine.
- **Early warning.** `digest` and `warnings` list upcoming deadlines; scheduled `check --webhook` posts each new alert once, with retries and signed posts ([`docs/SCHEDULED_CHECKS.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/SCHEDULED_CHECKS.md)). A detection ledger records when OpenPulse first saw each change, so lead time can be measured. With a history key the ledger is tamper-evident ([`docs/KEYED_INTEGRITY.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/KEYED_INTEGRITY.md)).
- **Discovery.** `openpulse discover` probes the repositories and images your files name, and `observe` and `sweep` diff registry observations, turning moves, archives and removed tags into events.

**The metric that matters: Early Warning Lead Time**, the time between OpenPulse first detecting a material upstream change and that change affecting a user. "Detecting" means first trustworthy detection, never the latest re-observation. Verified cases are in [`docs/LEAD_TIME_CASES.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/LEAD_TIME_CASES.md), each with its dates and how to reproduce it. No average is published: a forward detection lead has not yet been independently measured, and the Bitnami case is recorded as an announcement lead, not a detection.

## What OpenPulse is not

| Existing category | Asks | OpenPulse instead |
|---|---|---|
| Malicious-code scanners | Does this package's code behave maliciously? | Does not analyse code. It cites published malicious-package records and checks identity, integrity, provenance and reputation evidence, each with its status |
| Vulnerability databases (OSV, NVD) | Is this package vulnerable? | Uses them as sources, and says whether the match is identity-strong or keyword-only |
| Lifecycle databases (endoflife.date) | When does software reach end of life? | Uses it as one source; asks what changed upstream and whether it affects your exact versions |
| SCA scanners and dependency updaters | What risks exist in my code? Should I upgrade? | Asks what changed upstream since you last looked, what breaks if you don't act, and by when |
| Repository scorecards | How healthy is this project? | Reports individual, cited indicators with measured false-positive rates; never a score |

## Who it's for

- **Teams using AI coding agents:** agents check a dependency before adding it, and a policy gate holds whatever the agent decided to the same rules.
- **AppSec and supply-chain security:** trust evidence and gates before install, evidence beyond CVEs after, delivered into SARIF, DefectDojo and Dependency-Track.
- **Platform and DevOps engineers:** early warning before registry deletions, tag removals and support changes hit pipelines. The Bitnami case is the reference implementation.
- **Researchers:** an inspectable decision model, an executable oracle, frozen study data, published measurements and an open evaluation protocol to replicate, criticise or extend ([TR-2026-01](https://github.com/IkarusAILabs/OpenPulse/blob/main/papers/tr-2026-01/OpenPulse-TR-2026-01.pdf), [`evaluation/`](https://github.com/IkarusAILabs/OpenPulse/tree/main/evaluation/)).
- **Contributors:** a typed Python codebase where every collector, check and analyst is a pure, tested function. See [Contributing](#contributing).

## Released and experimental

| State | What it covers | How to use it |
|---|---|---|
| **Released** | Malicious-package records, registry existence, lockfile digests, PyPI provenance and repository mismatch; the policy and gate; verdicts on upstream events and advisories; the MCP server, pre-commit hook, GitHub Action, evidence contracts and exports | A policy may prohibit these conditions for any package |
| **Released, indicator only** | Lookalike names, publisher change, moved repository. Each fires on some legitimate packages, at a [measured rate](#trust-evidence-before-a-dependency-comes-in) | Evidence to review. A policy may prohibit them for packages you name |
| **Experimental** | Dependency confusion, unconfirmed repository link and young popular repository, which have no measured rate; repository history; the [SafeAI attribution files](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/AGENT_ATTRIBUTION_INTERFACE.md); Community Watch | Try them, and expect changes |
| **Research, no result yet** | Whether this evidence leads agents and people to better decisions; an independent evaluation of the verdicts | See below |

OpenPulse is at version 0.x: a minor version may change behaviour, and the [changelog](https://github.com/IkarusAILabs/OpenPulse/blob/main/CHANGELOG.md) says when.

## Research and evaluation

OpenPulse is part of the Ikarus AI Labs research on evidence-based assurance for AI-mediated software change. Each item says what it can and cannot support. Being in this repository does not mean that a text was peer reviewed.

| Work | What it is | State |
|---|---|---|
| [TR-2026-01](https://github.com/IkarusAILabs/OpenPulse/blob/main/papers/tr-2026-01/OpenPulse-TR-2026-01.pdf) | Technical report: the decision model, and an audit of v0.8.0 | Complete. Its retrospective study is exploratory and uses labels made by the developer |
| [Trust-check measurements](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/research/TRACK_T_MEASUREMENTS.md) | How often each check fires on legitimate packages | Published with method and data. They measure false alarms, not how many attacks are caught |
| [Research package](https://github.com/IkarusAILabs/OpenPulse/blob/main/research/README.md) | Regenerates every reported result, table and figure offline | CI fails on any difference |
| [Discovery ledger](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/DISCOVERIES.md) and [lead-time cases](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/LEAD_TIME_CASES.md) | Real upstream changes that can be replayed | Individual cases. No average is claimed |
| [Prevalence study](https://github.com/IkarusAILabs/OpenPulse/blob/main/papers/prevalence/README.md) | How often widely used packages have an archived, moved or unreachable repository. It uses no OpenPulse code | Data collected. Human ratings are still to do, and the manuscript is a draft |
| [Trust-indicator study](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/research/TRACK_T_STUDY_PROTOCOL.md) | Do the indicators separate harmful from ordinary projects? | Draft protocol, not registered |
| [Independent evaluation](https://github.com/IkarusAILabs/OpenPulse/blob/main/evaluation/REGISTRATION.md) | Do these rules lead to better decisions than simpler ones? | Open protocol, not run. It needs an independent team |

Method: [docs/METHODOLOGY.md](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/METHODOLOGY.md). To replicate or criticise any of this, contact us through [ikaruslabs.net](https://ikaruslabs.net/).

## Known limits

- **Ecosystems.** Trust checks cover PyPI and npm. Upstream-change verdicts cover the formats listed above; Maven, Go and Cargo entries get verdicts but no trust checks.
- **Exact pins only.** Unpinned entries (`flask>=2`) are never range-guessed: they are listed as not checked. Gate the lockfile.
- **Curated events.** Upstream-change verdicts are as good as the events supplied: six curated reference events ship in `data/fixtures/`, plus what `discover` and `sweep` find. The catalog covers 107 projects.
- **Live sources.** Checks depend on OSV, the registries and the GitHub API. Without `GITHUB_TOKEN`, GitHub allows 60 requests an hour, so GitHub-backed checks may be not performed on large runs; the gate then fails unless the policy says `unchecked: pass`.
- **Advice versus enforcement.** MCP answers are advice an agent can ignore; only a policy in a gate or CI enforces. A pre-commit hook can be skipped locally, so run the gate in CI as a required check.
- **Distribution.** Not yet on PyPI: install from a pinned release tag. Releases are built and attested in CI (`gh attestation verify <file> --repo IkarusAILabs/OpenPulse`).

The full list, including what an attacker with write access to local history can do: [`SECURITY.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/SECURITY.md).

## Status — working today

- **Trust checks:** the ten checks above, a trust policy, `openpulse gate`, a pre-commit hook and the Action's `gate` and `trust` inputs, with bypass routes tested and documented.
- **Verdict engine:** identity resolution over a 107-project catalog with PURL builders and identity trust (VERIFIED, REVIEW_REQUIRED, UNVERIFIED), release-line-aware matching, bounded evidence age and stated meaning for every verdict.
- **Collectors:** GitHub, OSV, NVD, MITRE CVE, CISA KEV, endoflife.date and Docker Hub, plus PyPI, npm and the GitHub API for trust checks. Errors become data, never crashes; every response is size-capped while it streams.
- **Analysts:** Change, Security, Evidence and Report, behind an evidence gate with veto power.
- **History:** hash-chained registry observations and a detection ledger, MACed with a history key, with anchors kept outside the store. History committed to the repository is refused.
- **Outputs:** evidence contract 2.4.0 (older versions still validate), SARIF 2.1.0, Markdown summaries, DefectDojo, Dependency-Track, signed webhooks, and monthly and lifecycle reports.
- **Quality:** more than 3,300 offline tests, `ruff` clean, CI on Linux and Windows with CodeQL, pip-audit, a lock-drift check, a deterministic SBOM and a secret tripwire. Every install is hash-checked against complete locks.

## What's new

**v0.27.2:** a security release for `openpulse gate`. Upgrade if you gate requirements files with hashes, or `pnpm-lock.yaml`.

- **Pins with hashes are checked.** A requirements file written by `pip-compile --generate-hashes` passed with its packages unread, even blocklisted ones.
- **A lockfile that cannot be read is refused.** A broken or unsupported `pnpm-lock.yaml` passed as a file without packages.
- **More is read:** `pnpm-lock.yaml` version 13.0, and pnpm, Bun and Yarn Berry workspace members through the root lockfile.
- **The pre-commit hook runs on every npm and PyPI lockfile the gate reads.**

**v0.27.1 (never published, included in v0.27.2):** security fixes for `openpulse gate`. Upgrade to v0.27.2 if you gate lockfiles.

- **Changed hashes that passed now fail:** in `uv.lock`, `Pipfile.lock`, `pnpm-lock.yaml` and `yarn.lock`, in npm v1 lockfiles, and in every copy of an npm package installed at several paths.
- **Removed hashes fail too,** when there is a base to compare with.
- **`pylock.toml` is refused.** It was read as a lockfile with no packages, so it passed.
- **`bun.lock` is read.**

**v0.27.0 "Asked and Answered":** a package that was never asked about no longer reads as evaluated.

- **Gates can fail where they passed:** `check --strict`, `check --fail-on` and `attest --fail-on` exit 1 when `discover` got no answer for a package OSV covers. Run `discover` again; it prints the `--max-packages` value that covers every package.
- **Every listed version counts:** only the first 50 versions of an advisory entry were kept, so a later one could read as not affected. Bundles written by 0.26.0 or earlier are already cut; run `discover` again.
- **Clearer text:** when no advisory could be matched to the pinned version, `check` prints `PACKAGE MATCH, version not confirmed` instead of `AFFECTED`. The verdict and exit code are the same.
- **More is read:** `pnpm-lock.yaml` files with two documents, and packages such as npm `mongodb` that share a name with a catalogued project.
- **Removed:** a bundled sample event that wrongly said `leftpad` was removed from PyPI.

**v0.26.0 "Version Ranges Decide":** fewer dependencies reported as affected by advisories that were already fixed.

- **Verdict change:** when an advisory lists the same fix as commits and as versions, the version range decides. `websockets==15.0.1` is no longer reported affected by CVE-2021-33880, fixed in 9.1. A `--fail-on` gate that failed on such a result can now pass.
- **Measured:** on four public Python lockfiles (1,037 pinned dependencies), results reported as affected fell from 106 to 20. All 18 that OSV's version query confirms are kept.
- **Unchanged:** an advisory that lists only commits stays undetermined.
- **Bundled events refreshed:** the Bitnami, Django 4.2 and iText events had passed the 90-day freshness limit and can clear a dependency again. The Django 4.2 end-of-support date is corrected to 7 April 2026.

<details>
<summary><strong>Earlier releases: v0.15.0 to v0.25.0</strong></summary>

**v0.25.0 "More Lockfiles":** four more lockfile formats, and a lifecycle misreading fixed.

- **New readers:** `uv.lock`, `Pipfile.lock`, `pnpm-lock.yaml` (versions 6 and 9) and `yarn.lock` (v1 and Berry). Local, git and private-registry entries are skipped with a reason where the lockfile shows them, never checked as a public package of the same name.
- **Active support read correctly:** endoflife.date's `support: true` means support is ongoing. Current lines such as React 19 are no longer reported as support ended.
- **Community Watch pilot:** `openpulse community-watch` assesses a curated list of repositories, read-only, into a private report. Not yet run on a real list.
- **New guide:** [a first check in 10 minutes](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/GETTING_STARTED.md).

**v0.24.1:** in the change evidence, a file SafeAI lists that `attest` did not read (such as `package.json` beside its lockfile) is `not_compared`, no longer `only_safeai`; the first end-to-end run with SafeAI is recorded as a test.

**v0.24.0 "Attributed Changes":** what an agent's pull request changed in your dependencies, as evidence SafeAI can read (experimental).

- **One document per pull request:** `attest --change-evidence` lists each added or changed dependency with its verdicts, trust summary, contract hashes and the policy outcome.
- **Attribution with SafeAI:** given SafeAI's routes document, it names the agents whose dependency routes cover a changed file. That document never changes what is checked, and a stale or foreign one is refused.
- **In the Action:** `change-evidence: on`, `agent-routes`, and the output `change-evidence-file`.
- **Versioned schemas:** `schemas/agent-interface/v0.1/`, the same in SafeAI.

**v0.23.0 "Not Established":** a policy run says when it could not tell.

- **A third outcome:** `gate`, `check --policy` and `attest --policy` end with `policy outcome: PASS`, `VIOLATION` or `INSUFFICIENT_EVIDENCE`, and name each thing not established by reason (a source that did not answer, a spent budget, an ecosystem the checks do not cover, an unreadable file).
- **No overstated pass:** the gate no longer counts a Composer, NuGet or Cargo package as checked when no trust or digest check exists for it.
- **Opt-in exit code:** `--exit-insufficient 3` lets CI tell "could not establish" from a violation. Without it, no exit code changes.
- **Everywhere it is reported:** SARIF notes, the job summary, gate receipt 1.1 and the Action's `policy-outcome` output.

**v0.22.0 "Kept Associations":** an association is kept until a verified mapping says otherwise.

- **Verdict change:** a heuristic or unreviewed identity mapping no longer clears an association. `docker.io/bitnami/postgresql:16` against a project-wide PostgreSQL event is now RELATED (undetermined), not UNKNOWN. A curated, VERIFIED mapping still clears it.
- **Agents get the reason:** `dependency_status` and `check_dependency_file` list the cause and its evidence behind every verdict, including a cause from another project when it is what the verdict rests on.
- **Research package:** `research/` regenerates every result, table and figure, and CI fails on any difference.

**v0.21.0 "Your Dependencies, Watched":** the change checks for your own dependencies, on a schedule, told once.

- **Your own dependencies:** `--registry-changes` on `check` and `attest` (and the Action's `registry-changes: all`) reports a deprecated or yanked release, an Inactive project and a license change for each npm and PyPI dependency in your files.
- **Their repositories:** `--observe-repositories` records the GitHub repository each dependency names and reports a license change, an archive or a move to a new owner between two runs.
- **History between runs:** the Action's `history: on` keeps the keyed history in the Actions cache and audits it before use (`openpulse history-audit`); a broken, rolled-back or foreign history is refused.
- **Only what is new:** a run says which detections it had not seen (`check --new-only`, the job summary, the `new-findings` outputs). A first run is the starting point.
- **Delivery:** `openpulse deliver-new`, `notify-webhook` and `notify-issue` send the new findings to a signed webhook or one issue, once.
- **More lockfiles:** `composer.lock` and NuGet `packages.lock.json` are read.

**v0.20.0 "Change Evidence Beyond Lifecycle":** changes that are not end-of-life dates, each with the evidence it rests on.

- **Repository history:** `openpulse observe-github` keeps a hash-chained, keyed history of a GitHub repository; a license change, an archive or a move to a new owner between two observations is a finding for review (experimental until a real change is observed twice).
- **License changes between releases:** `openpulse release-license` compares the license npm or PyPI records for each release, in version order (React's BSD-3-Clause to MIT in 15.6.2).
- **Deprecated and withdrawn packages:** `openpulse deprecation` reads npm's `deprecated`, PyPI yanks and the Inactive classifier, for the package or your version.
- **Evidence rules:** each finding states its confidence and basis: an observed difference is EMERGING, the publisher's own flag CONFIRMED, and GitHub's license id is CORROBORATED only when the registry agrees. Lead time is claimed for lifecycle events only.
- **Verified cases:** `docs/DISCOVERIES.md` Cases 11-16 replay recorded registry responses, each confirmed by a source the check did not use.

**v0.19.0 "Evidence Consumer and Portability":** an evidence contract means the same thing outside OpenPulse.

- **Standalone consumer:** `conformance/consumer/` (`openpulse-evidence-consumer`, Python 3.11+, one dependency: `jsonschema`, hash-locked) imports nothing from OpenPulse. `openpulse-consumer check` validates each document against exactly the schema its version names and recomputes its content hash, 1.0 to 2.4.
- **Outcomes kept apart:** `openpulse-consumer summary` counts relationship, inspection coverage and trust separately, lists what each document leaves open, and has no pass.
- **Tested on every released version:** `conformance/contracts/` holds documents written by each version's own release, and one-rule negatives; CI runs the consumer, OpenPulse's validator and `verify.mjs` over them.
- **Fixed:** OpenPulse now verifies genuine 1.0 contracts (it hashed them with the 1.1 field list).

**v0.18.0 "Inspection Coverage Assurance":** repository coverage that never overstates itself.

- **More is read:** requirements variants (`requirements-dev.txt`, `requirements/*.txt`, `constraints.txt`), monorepo members under `packages/` (skipped before, a fix), npm workspace members through their lockfile, and Cargo workspace roots. A `-r`/`-c` include that was not inspected makes coverage PARTIAL.
- **What was searched is stated:** ref and commit, file patterns, skipped directories with counts, the limits that applied, files found and read; in `check` and `attest`, and as `inspection_coverage.scope` in evidence contract 2.4.0.
- **No all-clear over PARTIAL:** every summary that could read as clear names what was not inspected, by category and count.

**v0.17.0 "Gate-to-Install Integrity":** what `openpulse gate` passed is what gets installed, or the install is refused.

- **Receipts:** `openpulse gate --receipt PATH` records the SHA-256 of every file it judged, the policy, the decision and every violation.
- **Verify before install:** `openpulse gate --verify-receipt PATH FILE...` refuses (exit 1) any file that changed since the gate, was not gated, or comes from a gate that did not pass. `--require-receipt-for PATTERN` catches dependency files a build step generated after the gate. The Action's `gate` input writes receipts and names them in a `receipts` output.
- **Lockfile digests always checked by the gate:** once a policy exists, a hash edited in place fails the gate even if the policy never mentions `digest_mismatch`.
- **Tested end to end:** gate, verify and a real `pip install --require-hashes`, offline, on Linux and Windows.

**v0.16.1:** `openpulse gate` no longer crashes when a private-name list is in use (the Action passes one whenever the base branch has it).

**v0.16.0 "Reputation Evidence":**

- **Reputation indicators:** `publisher_change`, `repository_moved` and `young_popular_repository`, each measured on a recorded set of legitimate packages first, in the trust block, the policy, SARIF and DefectDojo.
- **Evidence contract 2.3.0:** `trust_assurance` may name the three new checks; 2.2 is published unchanged beside it.
- **The gate fails closed:** a file it cannot read exits 2, and a prohibited check that could not run fails the gate (`unchecked: pass` opts out). Entries it does not check are listed.
- **Local history must be local:** a store, ledger or delivery state that git tracks is refused.

**v0.15.0 "Pre-Install Gates":** `openpulse gate`, the pre-commit hook and the Action's `gate` input apply the trust policy before anything is installed.

</details>

Every release, with upgrade notes: [`CHANGELOG.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/CHANGELOG.md).

## Command reference

```bash
pip install -e ".[dev]"

# Trust evidence and gates (PyPI and npm)
openpulse trust requirements.txt --base base-requirements.txt      # report-only
openpulse confusion .openpulse/private-packages.txt                # your private names, publicly?
openpulse gate requirements.txt poetry.lock --base-ref origin/main # the policy, before install

# Upstream change verdicts for your dependencies
openpulse validate --event data/fixtures/bitnami/event.json --strict
openpulse demo-bitnami                                             # offline reference case
openpulse check --watchlist data/fixtures/watchlist_sample.yaml --event data/fixtures/bitnami/event.json
openpulse check --sbom data/fixtures/sbom/cyclonedx.json --event data/fixtures/bitnami/event.json
openpulse check --spdx data/fixtures/sbom/spdx.json --event data/fixtures/bitnami/event.json
openpulse check --images data/fixtures/images/inventory_sample.txt --event data/fixtures/bitnami/event.json
openpulse check --lockfile data/fixtures/lockfiles/poetry.lock --event data/fixtures/django-eol/event.json
openpulse check --manifest data/fixtures/manifests/requirements.txt --event data/fixtures/django-eol/event.json
openpulse check --github-repo owner/repo --event data/fixtures/bitnami/event.json   # GITHUB_TOKEN for private repos
openpulse check --lockfile data/fixtures/lockfiles/poetry.lock --event data/fixtures/django-eol/event.json --replay

# Evidence contracts and exports
openpulse attest --manifest data/fixtures/manifests/requirements.txt --event data/fixtures/django-eol/event.json \
  --output contracts.jsonl --sarif openpulse.sarif --summary summary.md --trust
openpulse attest --lockfile poetry.lock --event data/fixtures/django-eol/event.json --defectdojo dojo.json
openpulse dependency-track --contracts contracts.jsonl --dry-run

# Early warning
openpulse warnings --watchlist data/fixtures/watchlist_sample.yaml --event data/fixtures/django-eol/event.json
openpulse digest   --watchlist data/fixtures/watchlist_sample.yaml --event data/fixtures/django-eol/event.json
OPENPULSE_WEBHOOK_URL=https://hooks.slack.com/services/... \
  openpulse check --watchlist data/fixtures/watchlist_sample.yaml --event data/fixtures/bitnami/event.json --digest

# Discovery, observation and reports
openpulse discover --manifest go.mod --images images.txt --out .openpulse/discovered
openpulse observe --namespace bitnami --repo redis
openpulse observe-github --repo minio/minio
openpulse release-license --ecosystem npm --package react --version 15.6.1
openpulse deprecation --ecosystem PyPI --package urllib3 --version 2.0.0
openpulse analyze --project redis
openpulse report --month 2026-09 --raw-bundle-dir path/to/bundles
openpulse lifecycle-report --month 2026-09

# Local history integrity
openpulse history-key generate
openpulse anchor --out anchors/latest.json
openpulse verify --anchor anchors/latest.json

pytest -q
```

Verdict commands bound evidence age: a NOT_AFFECTED needs evidence fetched within 90 days (`--max-evidence-age-days`, `--as-of`); `--replay` re-evaluates recorded evidence with no bound and says so. Expected `demo-bitnami` result: 🚨 on every `bitnami*` ref, ✅ on upstream `redis`, `postgres` and `nginx`.

## Reports

<img width="1552" height="832" alt="OpenPulse report summary" src="https://github.com/user-attachments/assets/a1bcbf0d-c842-4c84-9060-5e4095fb2ba5" />

OpenPulse publishes a monthly intelligence briefing and a lifecycle posture report over its catalog. Each edition is published at **[openpulse.ikaruslabs.net](https://openpulse.ikaruslabs.net/)**, and the reports `openpulse report` generated are kept in [`reports/`](https://github.com/IkarusAILabs/OpenPulse/tree/main/reports/) (September 2026 to January 2027). The site presents the output of this research instrument: it is not a service, and the limits in [Research status](#research-status) and [Known limits](#known-limits) apply to it. They read like security intelligence, not database exports: ranked findings with evidence confidence, scope, timing and a recommended investigation, never claims about your environment without your dependency list. `report --metadata-out` writes a machine-readable sidecar for web frontends.

## Repo layout

```
core/schema/        # Intelligence Schema 0.7.0, the source of truth for events
core/entities/      # catalog + resolve(): canonical project <-> package/artifact
core/evidence/      # policy, provenance, independence: the gate with veto power
core/risk/          # event-vs-dependency impact matching
core/agent_tools.py # the engine behind the MCP tools, including the trust checks
core/*.py           # trust checks (malicious, registry_existence, provenance, ...),
                    # trust_policy, evidence_contract, sarif, defectdojo, dtrack
core/observations/  # registry observations, history store, diffs, sweep
collectors/         # github, osv, nvd, cve, kev, endoflife, registries
analyzers/          # change, security, evidence and report analysts
cli/                # the openpulse CLI and the MCP server (cli/mcp_server.py)
benchmarks/         # trust-check measurements and the organic reputation set
reports/            # monthly report generator and published reports
schemas/            # evidence-contract JSON Schemas, every version
data/               # catalog, seed, official domains, reference fixtures
tests/              # offline tests (no network in CI)
```

## Docs

| Doc | Content |
|---|---|
| [`docs/GETTING_STARTED.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/GETTING_STARTED.md) | A first check in 10 minutes: install, run the example, read the result, check your own project |
| [`docs/MCP.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/MCP.md) | OpenPulse for AI coding agents: setup per client, tools, the trust block, security model |
| [`docs/TRUST_POLICY.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/TRUST_POLICY.md) | Trust policy, `openpulse gate`, pre-commit, bypass routes |
| [`docs/GITHUB_ACTION.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/GITHUB_ACTION.md) | The GitHub Action: inputs, permissions, SARIF levels, workflows |
| [`docs/INTEGRATIONS.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/INTEGRATIONS.md) | DefectDojo and Dependency-Track |
| [`docs/EVIDENCE_CONTRACT.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/EVIDENCE_CONTRACT.md) | Evidence contract 2.4 and every earlier version |
| [`docs/research/TRACK_T_MEASUREMENTS.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/research/TRACK_T_MEASUREMENTS.md) | How each trust check is measured, with false-positive rates |
| [`docs/SCHEDULED_CHECKS.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/SCHEDULED_CHECKS.md) | Scheduled checks, the detection ledger, webhook delivery |
| [`docs/KEYED_INTEGRITY.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/KEYED_INTEGRITY.md) | History keys, anchors and what they protect against |
| [`docs/METHODOLOGY.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/METHODOLOGY.md) | Sources, evidence rules, confidence levels, limitations |
| [`docs/ANALYSTS.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/ANALYSTS.md) | The four analysts and their rules |
| [`docs/LEAD_TIME_CASES.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/LEAD_TIME_CASES.md) | Verified lead-time cases, never averaged |
| [`docs/ROADMAP.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/ROADMAP.md) | Research track R, track T, milestones M1–M9, principles, metrics |
| [`docs/NEXT_PHASES.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/NEXT_PHASES.md) | The release-by-release implementation plan |
| [`CHANGELOG.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/CHANGELOG.md) | What changed in each release, with upgrade notes |
| [`SECURITY.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/SECURITY.md) | Reporting a vulnerability, supported versions, known limitations |

## Roadmap

Two tracks share one evidence model:

- **Upstream change intelligence:** M1 Trusted Evidence ✅ → M2 Upstream Discovery 🔨 (acceptance cases met, work continues) → M3 Report Product 🔨 (monthly reports published, work continues) → M4 Benchmark 🔨 (11 formalized scenarios) → M5 Dependency Context ✅ → M6 Early Warning 🔨 (ledger, digest, warnings, signed webhook delivery with retries, and the GitHub Action shipped) → M7 Network → M8 AI-mediated direction → M9 combined assurance experiment (research).
- **Track T, AI Dependency Trust Assurance:** identity and integrity checks (v0.12), agent trust evidence and contract 2.2 (v0.13), trust policy and measurements (v0.14), pre-install gates (v0.15), reputation indicators and contract 2.3 (v0.16), gate-to-install integrity (v0.17). The research questions, such as whether trust evidence changes what agents and people choose, remain open.

Full sequence, principles and metrics: [`docs/ROADMAP.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/ROADMAP.md); research framing: [`docs/research/RESEARCH_ALIGNMENT.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/research/RESEARCH_ALIGNMENT.md).

Deliberately *not* on the roadmap: becoming an EOL database, a generic SCA or a malware scanner, risk scores, collector-count vanity, and AI reasoning in the trusted decision path.

## OpenPulse within Ikarus AI Labs

[Ikarus AI Labs](https://ikaruslabs.net/) is an independent research and open-source engineering initiative focused on understanding, securing and controlling increasingly autonomous AI and robotic systems.

| Project | Question it works on | State |
|---|---|---|
| **OpenPulse** | Can we trust this dependency, and does an upstream change affect us? | Research software, released |
| [SafeAI](https://github.com/IkarusAILabs/SafeAI) ([page](https://ikaruslabs.net/safeai)) | What could this AI agent do, and what changed? | Early preview, released |
| [TrapAI](https://github.com/IkarusAILabs/TrapAI) | Did an AI agent touch something that no legitimate work needs? | Early (0.1.0). Works on Linux and Windows (tested in CI on Windows Server and Windows 11, not yet on an everyday PC). Apache-2.0 |
| [HaltAI](https://github.com/IkarusAILabs/HaltAI) ([page](https://ikaruslabs.net/haltai)) | Can operators contain an AI workload, and verify it? | Research prototype. Drills are simulated; the emergency commands are planned |
| [RobotID](https://github.com/IkarusAILabs/RobotID) ([page](https://ikaruslabs.net/robotid)) | What evidence supports a claim about a robot? | Robot profiles are online; a marketplace is in development |

**SafeAI complements OpenPulse.** SafeAI looks at the agent, OpenPulse at the packages the agent picks. They are separate tools with no shared runtime or evidence store. One experimental exchange of files exists: SafeAI can write which agents could change which dependency files, and `openpulse attest --agent-routes` can use that to name the agent behind a change ([interface 0.1](https://github.com/IkarusAILabs/OpenPulse/blob/main/docs/AGENT_ATTRIBUTION_INTERFACE.md)). It never changes what is checked or the verdict. OpenPulse has no integration with TrapAI, HaltAI or RobotID.

## Contributing

Start with [CONTRIBUTING.md](https://github.com/IkarusAILabs/OpenPulse/blob/main/CONTRIBUTING.md): setup, what reviewers look for, and how to sign off your commits. Everyone taking part follows the [Code of Conduct](https://github.com/IkarusAILabs/OpenPulse/blob/main/CODE_OF_CONDUCT.md).

No code needed: ask or debate in [Discussions](https://github.com/IkarusAILabs/OpenPulse/discussions), [test OpenPulse](https://github.com/IkarusAILabs/OpenPulse/issues/486) on packages that you know, or [review its methods independently](https://github.com/IkarusAILabs/OpenPulse/issues/485). OpenPulse is part of the [Ikarus Open Research Community](https://github.com/IkarusAILabs/SafeAI/blob/main/docs/community/README.md).

Evidence-first means contributions are easy to review:

1. **Add a collector:** subclass `collectors/base.py`, add pure `parse_*` functions and offline fixture tests. Network failures must return `error` dicts, never raise.
2. **Add an analyst rule:** extend the relevant `analyzers/*_analyst.py`, document the rule in `docs/ANALYSTS.md`, cover it with tests.
3. **Add a project:** append to `data/canonical_projects.yaml` (lowercase, tag-free aliases; tests enforce hygiene and reject alias and image collisions).
4. **Add a trust check:** a fixed-template statement, a closed status, injected network seams with offline defaults, and a measurement in `benchmarks/trust.py` before it can be prohibited.
5. Every event needs a source URL, a fetch date and a confidence. `UNVERIFIED` can never be `ACTION`.

```bash
ruff check .   # must pass
pytest -q      # must pass (offline)
```

Good first issues are labelled [`good first issue`](https://github.com/IkarusAILabs/OpenPulse/labels/good%20first%20issue).

## Security

Found a vulnerability, including an input that makes OpenPulse confidently wrong or a way past the gate? Please report it privately through GitHub's **Report a vulnerability** button (Security tab). Do not open a public issue. Scope, response times and known limitations: [`SECURITY.md`](https://github.com/IkarusAILabs/OpenPulse/blob/main/SECURITY.md).

## Contributors

Thank you to everyone moving OpenPulse forward. This list names contributors with three or more merged pull requests; work by other contributors is in the [merged pull requests](https://github.com/IkarusAILabs/OpenPulse/pulls?q=is%3Apr+is%3Amerged).

- **[@choksi2212](https://github.com/choksi2212)** — 28 merged pull requests. The first six: Unicode fallback for every CLI command ([#21](https://github.com/IkarusAILabs/OpenPulse/pull/21)), OSV live wiring ([#22](https://github.com/IkarusAILabs/OpenPulse/pull/22)), catalog identity metadata for forks/renames/ecosystem mappings ([#23](https://github.com/IkarusAILabs/OpenPulse/pull/23)), intelligence-semantics documentation ([#24](https://github.com/IkarusAILabs/OpenPulse/pull/24)), SBOM artifact upload ([#25](https://github.com/IkarusAILabs/OpenPulse/pull/25)), and the Windows CI runner ([#26](https://github.com/IkarusAILabs/OpenPulse/pull/26)). Then much of the early core: the SBOM, SPDX, lockfile, manifest and image-inventory readers ([#43](https://github.com/IkarusAILabs/OpenPulse/pull/43), [#56](https://github.com/IkarusAILabs/OpenPulse/pull/56), [#58](https://github.com/IkarusAILabs/OpenPulse/pull/58), [#59](https://github.com/IkarusAILabs/OpenPulse/pull/59), [#69](https://github.com/IkarusAILabs/OpenPulse/pull/69)), the detection ledger ([#44](https://github.com/IkarusAILabs/OpenPulse/pull/44)), the evidence contract's first schema and v1 ([#60](https://github.com/IkarusAILabs/OpenPulse/pull/60), [#70](https://github.com/IkarusAILabs/OpenPulse/pull/70)), the alert digest and the warning deadline engine ([#71](https://github.com/IkarusAILabs/OpenPulse/pull/71), [#73](https://github.com/IkarusAILabs/OpenPulse/pull/73)), registry tag fixes ([#35](https://github.com/IkarusAILabs/OpenPulse/pull/35), [#38](https://github.com/IkarusAILabs/OpenPulse/pull/38)), version scopes bound to the event's project ([#42](https://github.com/IkarusAILabs/OpenPulse/pull/42)), and the golden EOL and ownership-move scenarios ([#54](https://github.com/IkarusAILabs/OpenPulse/pull/54), [#55](https://github.com/IkarusAILabs/OpenPulse/pull/55), [#68](https://github.com/IkarusAILabs/OpenPulse/pull/68), [#72](https://github.com/IkarusAILabs/OpenPulse/pull/72), [#84](https://github.com/IkarusAILabs/OpenPulse/pull/84), [#85](https://github.com/IkarusAILabs/OpenPulse/pull/85)).
- **[@arin30](https://github.com/arin30)** — GitHub tokens kept out of process arguments ([#122](https://github.com/IkarusAILabs/OpenPulse/pull/122)), Poetry locks read as Poetry writes them ([#319](https://github.com/IkarusAILabs/OpenPulse/pull/319)), and npm aliases checked under their registry name ([#320](https://github.com/IkarusAILabs/OpenPulse/pull/320)).
- **[@chiragjangiir](https://github.com/chiragjangiir)** — `python -m cli` for MCP clients ([#146](https://github.com/IkarusAILabs/OpenPulse/pull/146)), a valid deterministic CycloneDX `serialNumber` ([#147](https://github.com/IkarusAILabs/OpenPulse/pull/147)), one shared decorator for the GitHub token options ([#149](https://github.com/IkarusAILabs/OpenPulse/pull/149)), and the Composer and NuGet lockfile readers ([#343](https://github.com/IkarusAILabs/OpenPulse/pull/343)).
- **[@iannini25](https://github.com/iannini25)** — the `uv.lock`, `Pipfile.lock`, `pnpm-lock.yaml` (versions 6 and 9) and `yarn.lock` (v1 and Berry) readers ([#393](https://github.com/IkarusAILabs/OpenPulse/pull/393), [#405](https://github.com/IkarusAILabs/OpenPulse/pull/405), [#406](https://github.com/IkarusAILabs/OpenPulse/pull/406), [#415](https://github.com/IkarusAILabs/OpenPulse/pull/415)), the revision of the SBOM lifecycle design note that keeps active support apart from end of support ([#404](https://github.com/IkarusAILabs/OpenPulse/pull/404)), and the Phase 16 A6 status update ([#414](https://github.com/IkarusAILabs/OpenPulse/pull/414)).

## License

Apache-2.0 — see [LICENSE](https://github.com/IkarusAILabs/OpenPulse/blob/main/LICENSE). Use, modification and distribution, including commercial use, are permitted under the licence. OpenPulse is research software and comes with no warranty (see [Research status](#research-status)).

## Citing OpenPulse

If you use OpenPulse or its results in research, please cite the technical report. [`CITATION.cff`](https://github.com/IkarusAILabs/OpenPulse/blob/main/CITATION.cff) gives the citation in machine-readable form.

> Mehmet Kış. *Evidence Before Impact: Upstream Change Intelligence for Dependency Decisions.* Technical Report TR-2026-01, Ikarus AI Labs, Cambridge, UK, 31 October 2026. OpenPulse v0.8.0. https://github.com/IkarusAILabs/OpenPulse
