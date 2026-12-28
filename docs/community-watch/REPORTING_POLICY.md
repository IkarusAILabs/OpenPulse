# Community Watch: reporting policy

**Status: adopted with decision 26 (2026-12-19). No report has been sent.** Reporting itself starts only with Phase 2, which is not approved; this policy applies from then. Phase 1 sends nothing.

## 1. What may be reported

Only facts that are **already public**, verified against their source by a person, and found to apply to the project's **current default branch**:

- a published advisory (OSV, GHSA, CVE) that applies to the exact pinned version, where the project shows no sign of knowing about it (no open issue or PR and no Dependabot or Renovate PR);
- an effective or announced end of life or end of support for a runtime, framework or release line the project pins;
- a published upstream change that affects the pinned dependency (a registry or distribution move, a deprecation with a successor, a licence change).

Never reported:
- inferred weaknesses in the project's own code;
- anything not already public;
- reachability or exploitability claims;
- "archived" or "few contributors" on its own;
- style or "outdated version" findings without a concrete risk.

## 2. Where it is reported

1. Read the project's `SECURITY.md` and contributing guide first, and follow them.
2. Public, already-disclosed facts (§1): a public issue is normally appropriate, unless the project asks for another channel.
3. If a reviewer suspects something not yet public: no public report. Use the project's documented security contact or GitHub private vulnerability reporting, and follow the project's disclosure timeline. This should be rare: it is outside what Community Watch looks for (§1).

## 3. Rules

- A person publishes every report, from their own account, after reviewing the evidence. No automated publication.
- At most **one open report per project** at a time. Related findings are combined into one report.
- **No follow-up pings.** One follow-up comment at most, and only when there is new information (a fix released, a date passed).
- No promotion of OpenPulse beyond the one-line disclosure in the template. No requests for stars, acknowledgement or engagement.
- If a maintainer says no, or asks not to be contacted again, record it and never contact that project again.
- A wrong report is corrected publicly in the same thread, promptly, and counted as a false positive.

## 4. Report template

```markdown
**Title:** <package> <version>: <concrete fact, e.g. "release line 3.x reached end of life on 2026-06-30">

**Summary.** One or two sentences: what was found, in <file> on the default branch at <commit>.

**Affected dependency.** <ecosystem> <package> <version> (pinned in <lockfile>).

**What the source says.** <advisory id / lifecycle date / upstream change>, with severity *as published* by <source>.

**Why it may apply here.** The exact version above is pinned on the default branch. <Scope, where the file format records it.> Whether the affected functionality is used was **not** checked.

**Not verified.** <reachability, configuration, anything else.>

**Possible next step.** <upgrade to X / migrate to Y>, from the source's guidance.

**References.** <links to the advisory, release notes or lifecycle page>

---
Found with OpenPulse Community Watch (https://github.com/IkarusAILabs/OpenPulse), an open-source research project from the non-profit Ikarus AI Labs, and checked by a person before posting. If this isn't useful or is wrong, please say so and we will correct it.
```

## 5. Public programme reporting

- Aggregate only. Never a list or ranking of projects, and never findings about a named project, except what the project itself has published.
- Report: projects assessed, findings reviewed, findings reported, acceptance rate, verified-resolution rate, median time to resolution, false-positive rate (including retractions), and patterns by finding class.
- Never report the number of issues created as a success measure.
- Every public figure states its methodology, scope and limits.
