# Community Watch: choosing candidates

**Status: Phase 1 (decision 26, approved 2026-12-19).** Candidates are chosen by a person. Community Watch has no search-based discovery and does not suggest repositories (`ROADMAP.md`, Deferred).

## The candidate file

A YAML file the operator passes with `--candidates`. The format, with fictional entries, is `candidates.example.yaml` in this folder.

```yaml
version: 1
candidates:
  - repository: owner/name          # never a URL
    category: agent-framework
    reason: why this repository is in the pilot
    added_by: the reviewer's handle
    added_on: 2026-12-19
```

`community_watch/candidates.py` rejects the whole file if any entry is wrong, naming the entry and the reason:

- every field is required, and no other field is allowed (so "stars" or "priority" cannot creep in);
- `repository` is `owner/name` with GitHub's own character rules, never a URL, so the list cannot point anywhere but github.com;
- `category` is one of `agent-framework`, `mcp-server`, `ai-coding-tool`, `llm-application`, `ml-library`, `other`;
- `reason` and `added_by` are non-empty text of at most 500 characters, with no control or invisible characters;
- `added_on` is a date;
- a repository appears once (case-insensitive);
- at most 100 entries and 256 KiB. `assess --max-repositories` (default 50) caps a run further.

## How to choose

For the pilot, about 20 repositories:

- **AI-native and early:** agent frameworks, MCP servers, AI coding tools and LLM applications whose maintainers are unlikely to have dependency-review processes yet.
- **Checkable:** a committed lockfile OpenPulse reads (`package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `poetry.lock`, `uv.lock`, `Pipfile.lock`, `Cargo.lock`, `composer.lock`, `packages.lock.json`, `go.sum`) or an SBOM. A repository with only `bun.lock` or `setup.py` inspects PARTIAL and makes few findings worth review.
- **Active:** recent commits and an open issue tracker. An archived repository is skipped at run time.
- **Not a popularity contest:** stars are not a criterion and are not recorded.
- **Write the reason:** a reviewer later reading the run should see why each repository was there.

Keep the real list in version control where the reviewers can see its history. The list itself contains only public repository names and reviewer handles; the store and review report do not belong next to it (`OPERATIONS.md`).

## Checks made at run time

`community-watch assess` reads each repository's metadata first and records it. It skips, with the reason, a repository that is:

- not public;
- archived;
- disabled.

It then inspects the default branch at its current commit; coverage (COMPLETE or PARTIAL, with every reason) is recorded per repository and carried into each finding's review label.
