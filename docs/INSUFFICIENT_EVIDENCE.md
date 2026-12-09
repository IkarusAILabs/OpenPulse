# Insufficient evidence as its own outcome (design note)

**Status: implemented and released in v0.23.0 "Not Established", 2026-12-07 (Phase 16 item A4, decision 21; #374-#377).** Proposed 2026-12-06; the design below is kept as approved, and "As built" and the answered questions at the end record where the implementation settled. Nothing here changes a verdict, a default, or an exit code for an existing user.

## The problem

`openpulse gate`, `check --policy` and `attest --policy` answer with two outcomes: no violation, or a violation. A third answer is real but has no name: **the run could not establish whether a prohibited condition holds**. Today that answer is folded into one of the other two, differently in each command, and sometimes not reported at all.

| Situation | `gate` today | `check --policy` / `attest --policy` today |
|---|---|---|
| A prohibited check applied but did not run (source down, rate-limited, budget spent) | Exit 1, printed as `policy: PROHIBITED unchecked <condition>`, the same form as a violation. With `unchecked: pass`: exit 0 and a count on stderr | Exit 0 and a count on stderr |
| A changed lockfile digest could not be compared (budget spent, source down) | As the row above | As the row above |
| A package in an ecosystem the trust and digest checks do not cover (Composer, NuGet, Cargo, Go, Maven) | **Exit 0, counted as "checked".** No line says that `digest_mismatch`, although implied for every package, was not checked for them | Nothing reported |
| A named dependency file it cannot read | Exit 2 ("error") | Exit 1 (a usage error) |
| An entry that is not exactly pinned (`flask>=2`, a git or path source) | Listed as "not checked", exit 0 | Listed as skipped, exit 0 |
| `MISSING_EVIDENCE` (for example no provenance) | Fails only through a scoped condition such as `missing_provenance` | The same |
| Repository coverage PARTIAL | Not applicable | `check` fails only with `--fail-on-partial` (decision 15 still open); summaries name what was not inspected (v0.18.0 S4) |
| Repository coverage FAILED | Not applicable | Any gate fails |

The row about other ecosystems was confirmed on `main` (2026-12-06): `openpulse gate data/fixtures/lockfiles/composer.lock data/fixtures/lockfiles/Cargo.lock` with a policy prohibiting `digest_mismatch` prints `gate: passed (5 dependencies, 5 checked, no violation)`. None of the five had a digest or trust check. `docs/TRUST_POLICY.md` says the gate compares "every lockfile entry the change adds", which holds for npm and PyPI only.

Why it matters:
- **CI cannot tell the cases apart.** In `gate`, "a source was down" and "a malicious package" are both exit 1 with the same prefix. In `check` and `attest`, "nothing was checked" can be exit 0 with one stderr line.
- **A pass can claim more than was checked.** The Composer and Cargo case above reads as a clean pass.
- **The SafeAI interface (A3) needs a three-valued answer.** An agent's dependency change should come back as allowed, prohibited, or not established. Folding the third into either of the others is exactly what OpenPulse avoids for verdicts (RELATED and UNKNOWN never clear).

## Proposal

### One outcome, computed in one place

Every policy evaluation produces one **outcome**:

| Outcome | Meaning | Precedence |
|---|---|---|
| `VIOLATION` | At least one prohibited condition holds | Highest: a violation is reported as one even if other checks did not run |
| `INSUFFICIENT_EVIDENCE` | No violation found, but at least one thing the policy asks about could not be established | Middle |
| `PASS` | Every check the policy asks about ran for every dependency it applies to, and none holds | Lowest |

Usage errors (an unknown ref, a bad policy) stay errors and are not outcomes.

Each insufficient item carries the dependency label, the condition, and one **reason** from a closed list:

| Reason | When |
|---|---|
| `check_not_run` | A prohibited check applied and returned `NOT_PERFORMED` (source unreachable, rate-limited) |
| `budget_spent` | The lookup budget ran out before the check |
| `ecosystem_not_covered` | The policy prohibits a condition whose check does not exist for this ecosystem (today: every trust and digest check outside PyPI and npm) |
| `file_unreadable` | A named dependency file could not be read, so nothing in it was evaluated |

Two situations are **listed but do not make the outcome insufficient by default**, because they concern inputs rather than checks, and counting them would change behaviour for many existing runs:
- `entry_unpinned`: an entry that is not exactly pinned (the lockfile is the place to gate it);
- `coverage_partial`: repository coverage PARTIAL (decision 15 owns this).

Both are included in the machine-readable list with `counted: false`, so a consumer can see them.

The outcome is computed by one function (`core/policy_outcome.py`) from the violations and the insufficient items, so `gate`, `check`, `attest`, the Action and the MCP tools cannot disagree.

### Exit codes stay as they are

| Command | `PASS` | `VIOLATION` | `INSUFFICIENT_EVIDENCE` |
|---|---|---|---|
| `gate` (default `unchecked: fail`) | 0 | 1 | 1, as today for `check_not_run` and `budget_spent`. **New items (`ecosystem_not_covered`) do not change the exit code**; see below |
| `gate` with `unchecked: pass` | 0 | 1 | 0 |
| `check --policy`, `attest --policy` | 0 | 1 | 0, as today |
| `gate` with `file_unreadable` | – | – | 2, as today |

`ecosystem_not_covered` would fail every PHP, .NET and Rust gate if it counted toward exit 1, which is why the Composer and NuGet digests were left out in #343. So it is reported, never failing by default, until those checks exist. A user who wants it to fail opts in (below).

**Opt-in only:**
- `--exit-insufficient N` on all three commands: exit `N` (3 is suggested) when the outcome is `INSUFFICIENT_EVIDENCE`, so CI can branch on it without parsing text. It also makes `ecosystem_not_covered` count.
- In the policy file, `unchecked: fail|pass` stays as it is. No new key is needed for the first step.

### What the user sees

- **Every existing line stays byte-identical**, including `policy: PROHIBITED unchecked <condition>: ...`, so scripts that grep it keep working.
- **One new summary line** on stderr after the existing ones, for example `policy outcome: INSUFFICIENT_EVIDENCE (3 not established: 2 check_not_run, 1 ecosystem_not_covered)`.
- **`gate`'s pass line stops overstating.** `gate: passed (5 dependencies, 5 checked, no violation)` becomes `gate: passed (5 dependencies; 2 checked, 3 not covered by the policy's checks)` when the outcome is `INSUFFICIENT_EVIDENCE` with only uncounted reasons. This is a wording change, not an exit-code change. It is listed under Upgrade notes.

### Machine-readable surfaces

| Surface | Change | Version |
|---|---|---|
| Gate receipt | New fields `outcome` and `insufficient` (the list above). `decision` keeps its values (`passed`, `failed`, `error`) and meaning | `receipt_version` 1.1, additive; `--verify-receipt` accepts 1.x as today |
| GitHub Action | New output `policy-outcome` (`PASS`, `VIOLATION`, `INSUFFICIENT_EVIDENCE`, or empty without a policy). `threshold-breached` unchanged | Additive |
| SARIF | One `note` result per insufficient item under `openpulse/policy/insufficient-evidence`; never `error` | Additive |
| Job summary | A line with the outcome and the reasons | Additive |
| Evidence contract | **No change in the first step.** `trust_assurance` already records `NOT_PERFORMED` per check. Putting the run-level outcome in the contract would be contract 2.5.0 and needs its own decision | – |
| MCP (`check_dependency_file`) | Proposed: the answer gains `policy_outcome`. **Not built.** The MCP tools apply no trust policy, so agents get the outcome through A3's change-evidence document instead (its `policy` block, v0.24.0; `docs/AGENT_ATTRIBUTION_INTERFACE.md`) | – |

## What does not change

- Verdict semantics, `--fail-on`, `--strict`, `--fail-on-partial`, and every default.
- Every exit code, unless the user passes `--exit-insufficient`.
- The frozen evaluation (`evaluation/`, the freeze tags).
- `unchecked: fail|pass` and what it does today.

## Implementation (done, v0.23.0)

Each step was one pull request with tests:

1. `core/policy_outcome.py`: the outcome and the reason list, with unit tests for precedence and every reason.
2. `gate`: compute the outcome; `ecosystem_not_covered` items for policies whose checks do not exist for an ecosystem; the corrected pass line; receipt 1.1. A bypass test in `tests/test_gate_bypass.py` pins that a Composer, NuGet or Cargo package under a digest policy is reported as not established, never counted as checked.
3. `check --policy` and `attest --policy`: the same outcome and summary line; `--exit-insufficient`.
4. Action output, SARIF results, job summary line; `docs/TRUST_POLICY.md` and `docs/GITHUB_ACTION.md` (#377). The MCP field was not built; see the table above.

No contract version change.

### As built

- Reasons and whether they count toward `INSUFFICIENT_EVIDENCE`: `check_not_run`, `budget_spent`, `ecosystem_not_covered` and `file_unreadable` count; `entry_unpinned` and `coverage_partial` are listed with `counted: false` and never change the outcome (`REASONS` in `core/policy_outcome.py`).
- Only `check_not_run` and `budget_spent` fail `gate` by default under `unchecked: fail` (`GATE_FAILING`), exactly as before. `ecosystem_not_covered` makes the outcome `INSUFFICIENT_EVIDENCE` but keeps exit 0 unless `--exit-insufficient` is given.
- `--exit-insufficient N` accepts 1 to 125 and refuses 2 (the usage-error code); 0 is outside the range. It applies only after every other gate of the command (`--fail-on`, coverage) passed; a violation still exits 1.

## Questions asked before implementation, and how they were settled

1. **Should `ecosystem_not_covered` count by default in `gate`?** Settled: it counts toward the outcome (the gate no longer reports such packages as checked), but it does not change the exit code by default.
2. **Is `--exit-insufficient` the right opt-in**, or should the policy file carry it? Settled: the CLI flag, on all three commands. No new policy key; `unchecked: fail|pass` is unchanged.
3. **Is 3 the suggested distinct exit code?** Settled: the user chooses N; 3 is suggested in the help and docs; 2 is refused.
4. **Should the run-level outcome enter the evidence contract later** (2.5.0)? Settled for now: no contract change. A3 carries the outcome to SafeAI and agents in its change-evidence document. A contract change would still need its own decision.
