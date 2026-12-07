# Agent interface, first end-to-end run (2026-12-07)

These are the documents from the first run that fed **SafeAI's real exporter output** into
OpenPulse's `attest --agent-routes` (Phase 16 A3; `docs/AGENT_ATTRIBUTION_INTERFACE.md`).
Before this run, each side was tested only on its own hand-written documents.
`tests/test_agent_interface_recorded.py` keeps them valid. The JSON files are byte-exact
(`-text` in `.gitattributes`) because the routes document is referenced by its digest.

## Inputs

- **Repository and change:** `actions/checkout` (MIT), pull request 2462, a Dependabot bump
  of `@vercel/ncc`, `prettier` and `ts-jest` (squash commit `f0282184c7ce`, parent `d914b262ffc2`).
  The change is real.
- **The agent configuration is added for the run.** Neither repository has an agent
  configuration, so a local clone adds a commit on top of the PR's parent with
  `.claude/settings.json`:
  `{"permissions": {"allow": ["Bash(npm install:*)", "Bash(npm ci)", "Write(package-lock.json)", "Edit(package.json)", "Read(**)"]}}`.
  The PR's change is then cherry-picked on top. So the base and head commits in the
  documents (`1932d4fa…`, `97a59c7d…`) exist only in that clone.
- **Versions:** SafeAI `main` at `f8ecc91` (v2.17.0 plus #373 and #374, the exporter, run
  from the checkout); OpenPulse `main` at `a06eb54` (v0.24.0).

## Commands

```bash
# in the clone, head checked out
python -m safeai scan . --no-registry --manifest ../safeai-manifest.json --sarif ../safeai.sarif
python -m safeai manifest agent-routes ../safeai-manifest.json --base "$BASE" \
  -o ../routes.json --repository actions/checkout --pull-request 2462
openpulse attest --lockfile package-lock.json --base-lockfile ../base-package-lock.json \
  --event <each of the Action's four bundled events> \
  --agent-routes ../routes.json --change-evidence ../change-evidence.json \
  --repository actions/checkout --pull-request 2462 --base-commit "$BASE" --head-commit "$HEAD" \
  --output ../contracts.jsonl
```

## Results

- `agent-dependency-routes.json` (SafeAI): one agent with routes `manifest:package-lock.json`,
  `manifest:package.json` and `npm:install`; both changed files listed; one unknown (the shell
  grant). Accepted by OpenPulse's strict reader.
- `dependency-change-evidence.json` (OpenPulse, regenerated after the fix below): `package-lock.json`
  is `match`, `package.json` is `not_compared` and named in `unknowns`; eight added or
  changed packages; the agent is named under `attribution`. `policy` and `trust_summary` are
  null because the run used no `--policy` and no `--trust`.
- `dependency-change-evidence-stale.json`: the same run after one byte was appended to the
  lockfile following the export. The routes document is refused (`hash_mismatch`,
  `attribution: null`, the reason in `unknowns`), as designed.

## What the run found

1. **`package.json` was always `only_safeai` for npm.** SafeAI lists it because it changed.
   OpenPulse never reads `package.json` (`--manifest` refuses it; the lockfile is the input), so
   it is not among OpenPulse's files, and `only_safeai` read as a disagreement. Fixed in #395:
   a listed file that is not an input to the run is `not_compared` and named in `unknowns`;
   the schemas are unchanged. The first output said `only_safeai`; the recorded documents were
   regenerated with the fix.
2. **`attest` requires at least one `--event`.** The example in
   `docs/AGENT_ATTRIBUTION_INTERFACE.md` left it out; the Action passes its four bundled events
   by default. The example is corrected.
3. **Agent identity is opaque** (`agent-ea4ac20be42c`): SafeAI's manifest identifier, as
   designed. A reviewer needs SafeAI's manifest to resolve it.
