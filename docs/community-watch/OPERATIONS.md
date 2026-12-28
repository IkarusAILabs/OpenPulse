# Community Watch: operations

**Status: Phase 1 (decision 26, approved 2026-12-19).** How to run the read-only pilot. Nothing here writes to GitHub or contacts anyone.

## Commands

```bash
openpulse community-watch assess --candidates pilot.yaml --store .openpulse/community-watch
openpulse community-watch review --store .openpulse/community-watch --out REVIEW.md
```

`assess` options:

| Option | Meaning |
|---|---|
| `--candidates FILE` | The candidate list (`DISCOVERY.md`) |
| `--store DIR` | The private finding store |
| `--github-token-file FILE` | Token file (else `GITHUB_TOKEN`, then `GH_TOKEN`). There is no argv token option |
| `--event FILE` | A curated event JSON to check against as well (repeatable) |
| `--max-repositories N` | Assess at most N candidates from the top of the list (default 50, at most 100) |
| `--max-requests N` | Send at most N Community Watch GitHub requests in the run (default 1000, at most 10000; see "GitHub budget") |

`review` options: `--store DIR`, `--out FILE`, and `--run ID` for a run other than the latest. The report file is created owner-only on POSIX.

Both commands exit 0 when they ran, even if some repositories failed: each failure is recorded in the run and shown in the report. They exit non-zero for an invalid candidate file, an unreadable token file, a busy store or a missing run.

## Token

- Use a **fine-grained token with public-repository read access only**, or a classic token with **no scopes**. Community Watch only reads public data.
- If a classic token reports write scopes (`repo`, `public_repo`, `workflow`, `write:*`, `admin:*`, `delete_repo`), `assess` warns on stderr and the review report says so. A fine-grained token's permissions are not visible to the client; the instruction above is the control.
- Without a token, GitHub allows 60 requests an hour, which will not cover a batch: checks that cannot run are recorded as insufficient evidence, never as "new".
- Keep the token file owner-only (`chmod 600`); `assess` warns otherwise.

## GitHub budget

Per repository, roughly:

- 1 metadata read;
- the inventory: 2 reads to pin the commit, 1 tree read, 1 read per dependency file (at most 200 files);
- discovery: 1 read per GitHub repository the dependencies name (at most 200) and one OSV query per package (OSV, not GitHub);
- the existing-report check: 1 advisory list per repository, then up to 4 searches per finding (3 identifiers and the package name).

Search is paced to one request every 2.1 seconds (GitHub's 30 a minute). When GitHub says the rate limit is spent, the client sends nothing more in that run; the remaining checks record `insufficient_evidence`. Re-run later: the store keeps finding identities stable, so a re-run adds nothing twice.

`--max-requests` is a budget of your own on top of GitHub's (THREAT_MODEL T7, T13). It counts the requests of Community Watch's own client: the metadata reads, advisory lists and searches above. Once it is spent the client sends nothing more, exactly as at the rate limit: the remaining existing-report checks record `insufficient_evidence`, later repositories are recorded as failed with the reason, `assess` says so on stderr, and the run and the review report record the budget and that it was spent. The inventory and discovery reads go through the engine's own client and are not counted; they are bounded by the file and target caps listed above.

## Store

```
<store>/runs/<run id>.json   one per run, never rewritten
<store>/findings.json        one entry per fingerprint: first and last seen, state, label, existing-report result
```

- Choose a path that is **not tracked**: `.openpulse/` is already in this repository's `.gitignore`. The store and the report hold unreviewed findings about other people's projects (`REPORTING_POLICY.md` §2).
- The store holds derived data only: inventory facts, verdict fields, citations and sanitised search hits. No file content from a target repository is kept.
- Writes are atomic under an exclusive lock; a second `assess` on the same store waits up to 5 seconds, then stops with "lock busy".
- Each run file carries `content_sha256`, SHA-256 over the RFC 8785 (JCS) canonical form of the run without that field, and `findings.json` keeps the same hash under `runs` (THREAT_MODEL T11). `review` recomputes it and refuses a run whose content, recorded hash or index entry disagree; the report states the result. Reformatting the JSON does not change the hash. This catches corruption and an edited run file, not someone who can rewrite both the run and the index: the hash is not keyed. Runs stored before hashes were recorded load as "no content hash".
- State: `detected` while a finding is present; `already_fixed` when a later run re-reads the repository with COMPLETE coverage and the finding is gone from the current dependency state. PARTIAL coverage never concludes a fix, and neither does a run in which OSV was not asked about the package, or did not answer: a security finding then stays `detected`.
- Retention: delete runs you no longer need. Nothing reads runs older than the one being reviewed except the index.

## Review procedure (the Phase 1 exit measure)

1. Run `assess` over the pilot list, then `review`.
2. For each **ready for review** finding, open the evidence and the existing-report matches and candidates, and fill in the reviewer line: would it be worth reporting, and why (or why not: already known, wrong version, development-only, not exploitable in context, and so on).
3. Record **needs verification** findings that turned out right or wrong, too: they measure the label.
4. Count: findings reviewed, worth reporting, false positives (with cause). These numbers decide whether Phase 2 is proposed (`ROADMAP.md`).

Do not contact maintainers from Phase 1 results.
