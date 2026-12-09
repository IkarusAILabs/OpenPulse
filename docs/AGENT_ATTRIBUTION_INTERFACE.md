# Agent-to-dependency attribution interface (design note)

**Status: approved 2026-12-07 (Phase 16 item A3, decision 22), with the open questions below answered as proposed; released in v0.24.0 "Attributed Changes", experimental 0.1; first run end to end with SafeAI's real exporter on 2026-12-07 (see *Implementation*). Step 1, the schemas, is in `schemas/agent-interface/v0.1/` with examples; step 2, the strict reader for document 1, and step 3, the builder for document 2, are `core/agent_interface.py`; step 4 wires them into `attest` (`--change-evidence`, `--agent-routes`, `--repository`, `--pull-request`, `--base-commit`, `--head-commit`) and the Action (`change-evidence`, `agent-routes`, output `change-evidence-file`).**

Decisions made while building step 3:

- **A routes document for another repository, pull request or head commit** than the run's is refused like a stale one: no attribution, and the reason in `unknowns`.
- **Coverage of a file by a route:** `manifest:<path>` covers exactly that path; `<manager>:install` covers the files that manager writes (npm, pnpm, yarn, pip, uv, poetry, cargo, go, by file name). A manager not on that list covers nothing, and publish routes change no file.
- **A file OpenPulse could not compare with a base** has `agreement: not_compared`, and its agents still count for attribution, since the file may have changed. A file SafeAI listed that was not an input to the run is `not_compared` too, never `only_safeai`: OpenPulse did not look at it, so it cannot say it found no change (found in the first end-to-end run with SafeAI's exporter, where SafeAI lists `package.json` and `attest` reads only the lockfile). Nothing here changes a verdict, a contract version or an exit code.

## The question

A coding agent changes a lockfile in a pull request. Two questions follow, and they belong to two planes:

| Question | Answered by | Already shipped |
|---|---|---|
| *Could and did* an agent change the project's dependencies? | SafeAI (agent authority) | The `dependency` authority dimension (SafeAI v2.9): package-manager routes such as `npm:install`, `npm:publish`, `manifest:package-lock.json` |
| *What is* each dependency it added or changed: trust checks, upstream changes, policy outcome? | OpenPulse (software ecosystem evidence) | `attest` with `--base-lockfile` / `--base-manifest`, evidence contract 2.4, trust policy and its outcome (v0.23.0) |

Neither project answers the other's question (SafeAI `ROADMAP.md`, "Division with OpenPulse"; OpenPulse `docs/ROADMAP.md`, "SafeAI / OpenPulse boundary"). This note defines two JSON documents that let them be read together for one pull request, through files, without either importing the other.

## Principles

1. **A contract, not a code dependency.** Two versioned JSON documents with JSON Schemas. Each tool runs alone; in CI they exchange files (workflow artifacts or the workspace). No network call between them, no shared library.
2. **SafeAI's document can add context, never reduce checking.** It is built from repository configuration that the pull request itself can change. OpenPulse therefore never uses it to decide *what* to check: it computes the changed dependencies itself, from the base and head files. SafeAI's document only says which agent held which route, and OpenPulse reports any disagreement between SafeAI's list of changed files and its own.
3. **Unknown stays unknown.** A field neither side can establish is `null` with a reason, never a default that reads as safe. Insufficient evidence is the outcome A4 already names.
4. **Bound by digests.** Every file named on either side carries its SHA-256. OpenPulse recomputes the hashes from the checkout and refuses a SafeAI document whose files do not match (a stale or foreign document).
5. **No combined decision here.** Whether an agent's change *should* merge, given both planes, is SafeAI's D-4 (Agent Change Manifest) and stays a research item. This interface only carries evidence.
6. **Minimal data.** OpenPulse receives no credential names, prompts or tool configuration; only what it needs to label its evidence.

## Document 1: SafeAI → OpenPulse, `agent-dependency-routes`

Produced by SafeAI per pull request. Draft shape:

```json
{
  "document": "safeai.agent-dependency-routes",
  "version": "0.1",
  "repository": "owner/name",
  "pull_request": 123,
  "base_commit": "<40 hex>",
  "head_commit": "<40 hex>",
  "agents": [
    {
      "agent_id": "claude-code:.claude/settings.json",
      "routes": ["npm:install", "manifest:package-lock.json"],
      "route_status": "observed"
    }
  ],
  "changed_dependency_files": [
    {"path": "package-lock.json", "base_sha256": "<64 hex>", "head_sha256": "<64 hex>"}
  ],
  "unknowns": [{"field": "agents[0].routes", "reason": "a Bash(*) grant: dependency authority not inferred"}],
  "safeai_manifest_digest": "sha256:<64 hex>"
}
```

- `agent_id` is SafeAI's identifier for the agent configuration, as its manifest names it. OpenPulse treats it as an opaque label.
- `routes` are SafeAI's `dependency`-dimension targets. A broad grant (`Bash`, `Write(*)`) yields no route, and SafeAI says so in `unknowns`, as `safeai/analysis/package_managers.py` already does.
- `route_status` is `observed` (from configuration), never `confirmed`: SafeAI states authority, not what ran.
- `changed_dependency_files` is SafeAI's view of the pull request. OpenPulse checks it against its own (principle 2).
- `safeai_manifest_digest` lets a later D-4 record bind both documents.

## Document 2: OpenPulse → SafeAI, `dependency-change-evidence`

Produced by OpenPulse for the same pull request. Draft shape:

```json
{
  "document": "openpulse.dependency-change-evidence",
  "version": "0.1",
  "repository": "owner/name",
  "pull_request": 123,
  "base_commit": "<40 hex>",
  "head_commit": "<40 hex>",
  "routes_document_digest": "sha256:<64 hex>",
  "files": [
    {
      "path": "package-lock.json",
      "head_sha256": "<64 hex>",
      "agreement": "match",
      "inspection_coverage": "COMPLETE"
    }
  ],
  "dependencies": [
    {
      "label": "npm:left-pad==1.3.0",
      "change": "added",
      "file": "package-lock.json",
      "trust_summary": {"CONFIRMED_MALICIOUS": 0, "VERIFIED_FAILURE": 0, "NOT_PERFORMED": 1},
      "relationships": ["UNKNOWN"],
      "contract_hashes": ["sha256:<64 hex>"]
    }
  ],
  "policy": {"outcome": "INSUFFICIENT_EVIDENCE", "not_established": [{"reason": "check_not_run", "dependency": "npm:left-pad==1.3.0", "condition": "confirmed_malicious"}]},
  "attribution": {"agents_with_routes": ["claude-code:.claude/settings.json"], "basis": "safeai.agent-dependency-routes 0.1, observed routes"}
}
```

- `dependencies` are the entries OpenPulse found added or changed between the base and head files, the same set `attest --base-lockfile` checks today. Each carries the verdict relationships and trust summary from its evidence contracts, and the contracts' `provenance.content_hash` values, so a consumer can fetch and verify the full contracts with the v0.19.0 evidence consumer.
- `agreement` per file:
  - `match`: SafeAI and OpenPulse agree that the file changed;
  - `only_openpulse`: OpenPulse found a change SafeAI did not list;
  - `only_safeai`: SafeAI listed a change OpenPulse did not find: the file was an input to the run, compared with its base and unchanged;
  - `not_compared`: OpenPulse could not compare the file: no routes document, a refused one, no base copy, or a file SafeAI listed that was not an input to the run (for example `package.json` when only `--lockfile` was given). Listed files of the last kind are also named in `unknowns`;
  - `hash_mismatch`: the file named is not the file checked out.
  Anything but `match` is reported. Only `hash_mismatch` refuses the routes document.
- `policy` is the v0.23.0 outcome (A4) for the run. This is where the "MCP field" that A4 deferred lands: the agent interface gets the policy outcome through this document, not through a new MCP tool.
- `attribution` names the agents whose routes cover a changed file. It is SafeAI's statement, carried; OpenPulse does not verify which agent made a change.

## How it runs

Both commands exist: OpenPulse's options since v0.24.0 (step 4, see *Implementation*), SafeAI's exporter on SafeAI's `main`, not yet in a SafeAI release (its D-3; SafeAI `docs/exports/agent-dependency-routes.md`).

```bash
safeai scan . --manifest safeai-manifest.json            # SafeAI, in the pull request's checkout
safeai manifest agent-routes safeai-manifest.json \
  --base "$BASE_SHA" -o routes.json
openpulse attest --lockfile package-lock.json --base-lockfile base/package-lock.json \
  --event event.json \
  --agent-routes routes.json --change-evidence evidence.json --output contracts.jsonl
```

- **`--agent-routes`:** optional. Without it, the second document is still written, with `attribution: null`. OpenPulse works alone, as today.
- **`--change-evidence`:** writes document 2. Contracts, SARIF and exit codes are unchanged.
- **In the Action:** an `agent-routes` input and a `change-evidence-file` output, both additive. Both tools must see the pull request's head commit (`actions/checkout` with `ref: ${{ github.event.pull_request.head.sha }}`), not the merge commit `actions/checkout` uses by default. Otherwise SafeAI's document names another head commit and is refused. Found while wiring SafeAI's Action (its `agent-routes` input, D-3 step 3).

## What this does not do

- It does not judge an agent, and it does not tell SafeAI to block.
- It does not trust SafeAI's file list for scope, and it does not change what OpenPulse checks.
- It changes no evidence contract. Document 2 references contracts by hash; it does not extend them.
- It is not D-4. A shared Agent Change Manifest that references both documents by digest stays SafeAI's research item.

## Implementation, after decision 22

1. **Schemas.** `schemas/agent-interface/v0.1/` holds both schemas, with copies in SafeAI. A conformance test in each repository validates the other's examples, so neither can drift alone.
2. **Reader.** OpenPulse's reader for document 1 is strict: it checks hashes and refuses unknown versions.
3. **Writer.** OpenPulse's writer for document 2, with the agreement check.
4. **Wiring.** The `attest` options and the Action input and output, with CLI tests over hand-written routes documents (`tests/test_agent_interface_cli.py`).

**First end-to-end run, 2026-12-07.** SafeAI's real exporter (SafeAI `main`, unreleased) was run on a real dependency change, `actions/checkout` pull request 2462, a Dependabot npm bump. The agent configuration was added for the run, because neither repository has one. Its output went into `attest --agent-routes`. The strict reader accepted it, the lockfile came out as `match` with the agent attributed, and a lockfile changed after the export was refused as `hash_mismatch`. The documents are kept in `data/fixtures/agent-interface-e2e/` (README there) and checked by `tests/test_agent_interface_recorded.py`.

The run found three things:

- `package.json` was reported as `only_safeai` for npm, although OpenPulse does not read it. It is now `not_compared` and named in `unknowns` (#395; above).
- `attest` needs an `--event`, which the example here first left out.
- Agent identifiers are SafeAI's opaque manifest IDs.

**In real CI, 2026-12-07.** SafeAI released the exporter and its Action input in v2.18.0. Both Actions then ran together on a real pull request in a private test repository holding the same npm change, with the workflow from SafeAI's `docs/exports/agent-dependency-routes.md`: SafeAI v2.18.0, then OpenPulse at `main` 4dbae98 with `trust: pull-request`. The routes document was accepted, both documents name the same repository, pull request and head commit, `package-lock.json` is `match` and `package.json` `not_compared` (in `unknowns`), the agent is attributed, and the trust summaries of the 8 changed packages come from live checks. The first attempt failed only because PyPI had not yet served the minutes-old release to the runner; the rerun passed.

Still open before the interface leaves experimental 0.1: an owner decision to call it 1.0 (open question 1 below), ideally after a pull request made by a real coding agent rather than an added configuration.

Size: M in total, in three or four PRs. SafeAI's side (document 1) is D-3 there.

## Open questions for the owner

1. **Version prefix:** `0.1` (experimental) until both sides have shipped once, then `1.0`?
2. **Schema location:** one canonical copy in each repository with a cross-check test (proposed), or one shared repository?
3. **`only_openpulse` changes:** should OpenPulse flag them in SARIF as "changed outside any agent route", or only list them in document 2 (proposed)?
4. **Order in CI:** should OpenPulse wait for SafeAI's artifact? Proposed: no. Each runs independently, and document 2 is written with `attribution: null` when no routes document is present.
