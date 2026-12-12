# SBOM lifecycle fields: support level and end of support (design note)

**Status: design note, 2026-12-12 (Phase 16 item A6, issue #388). No code until this note is approved.**
Proposed, not approved. Field names and versions were checked against the specification text and JSON schemas on 2026-12-12; see [Sources](#sources).

This note maps the lifecycle and support facts OpenPulse already produces onto CycloneDX and SPDX, explains how `UNKNOWN` is kept from reading as "supported", and says where the mapping should live in OpenPulse. It is a field mapping, not legal or compliance advice. OpenPulse makes no compliance claim, and nothing here says a component, product or manufacturer meets the FDA premarket guidance, the EU Cyber Resilience Act or any other obligation.

## The facts OpenPulse has

OpenPulse already produces these support and lifecycle facts from cited evidence:

| OpenPulse fact | Where it comes from today | Meaning |
|---|---|---|
| End of life (`EOL`) | `core/schema/enums.py` `EventType.EOL`; `reports/lifecycle.py` `STATUS_EOL` | A release line is or becomes end of life, with a date when published |
| End of support (`EOS`, `SUPPORT-ENDED`, `SUPPORT_CHANGE`) | `EventType.EOS` / `EventType.SUPPORT_CHANGE`; `reports/lifecycle.py` `STATUS_SUPPORT_ENDED` | The supplier stops or changes support for a release line |
| Upcoming end of life or support end | `reports/lifecycle.py` `STATUS_UPCOMING` | Same facts, with a future effective date |
| Supported | `core/agent_tools.py` `_cycle_status` returns `supported` when the source says `eol: false` or the EOL date is in the future; it reads only `eol` today. `reports/lifecycle.py` reads both `eol` and `support` | A source-declared supported state, not an inference from silence; it holds only while neither the support end nor the EOL date has passed |
| Deprecated | `EventType.DEPRECATION` | The package or release line is deprecated; this is not necessarily an end of support |
| Archived | `EventType.PROJECT_ARCHIVED`; `core/observations/repository.py` | The upstream repository is archived; project activity, not a supplier support statement |
| Not established (`NO-DATA`) | `STATUS_NO_DATA`; `docs/EVIDENCE_CONTRACT.md` `unknowns` | No evidence establishes a lifecycle state |
| End reached, date not published | `reports/lifecycle.py` records a dateless `eol: true` as EOL with `date: None`; `core/freshness.py` calls the same record `UNKNOWN` because it has no effective date | The source says the line is EOL or out of support, but no date is published: a known end with an unknown date, not an absent state |

Four cautions follow from the code:

- A vulnerability or applicability verdict's `verdict_meaning.maintenance_or_support` is always `not_evaluated` in the evidence contract (`core/verdict_meaning.py`). The support facts above come from the lifecycle surface (endoflife.date collection, `reports/lifecycle.py`, `dependency_status` and `project_lifecycle`), not from a vulnerability relationship. Mapping them into an SBOM must not turn a `RELATED`/`NOT_AFFECTED` verdict into a support claim.
- `reports/lifecycle.py` `STATUS_OK` means "lifecycle data present, nothing actionable", not "supported forever". It must not be mapped to a positive support level unless the source explicitly declares the line supported. Otherwise an empty horizon would read as a promise.
- **"Supported" needs both dates in the future.** `_cycle_status` reads only `eol`, so a cycle with `support: 2026-06-30` and `eol: 2027-12-31` reads `supported` on 2026-12-12, while `reports/lifecycle.py` classes the same cycle as SUPPORT-ENDED. For the mapping below, a line is supported only when the source declares support and neither the support end date nor the EOL date has passed; a passed support date means limited support or end of support, and the later EOL date is never copied into a support-end field.
- **endoflife.date boolean `support` is not symmetric with `eol`.** In the v0 JSON the collector reads (`https://endoflife.date/api/{product}.json`), `eol: true` means the line is EOL and `eol: false` means it is not. For `support`, `true` means active support is still ongoing: endoflife.date renamed the field to `eoas` (end of active support), and its v0 compatibility generator emits `support = eoas` for a date and `support = !eoas` for a boolean (`_plugins/generate-api-v0.rb`, checked 2026-12-12). A date is the support end date and `support: false` means support ended with no date. `reports/lifecycle.py` currently treats `support: true` as ended, which misclassifies ongoing-support cycles as SUPPORT-ENDED; that defect should be corrected before its facts are mapped into an SBOM.

## 1. CycloneDX 1.6 and later

### There is no dedicated component support field

The CycloneDX 1.6 and 1.7 JSON schemas define no per-component support level or end-of-support date. The `definitions.component` property list is (1.7): `type`, `mime-type`, `bom-ref`, `supplier`, `manufacturer`, `authors`, `author`, `publisher`, `group`, `name`, `version`, `versionRange`, `isExternal`, `description`, `scope`, `hashes`, `licenses`, `copyright`, `patentAssertions`, `cpe`, `purl`, `omniborId`, `swhid`, `swid`, `modified`, `pedigree`, `externalReferences`, `components`, `evidence`, `releaseNotes`, `modelCard`, `data`, `cryptoProperties`, `properties`, `tags`, `signature`. None of these is a support level or an end-of-support date.

`metadata.lifecycles` (added in CycloneDX 1.6) is **not** that field. It records the phase in which the BOM was captured (`design`, `pre-build`, `build`, `post-build`, `operations`, `discovery`, `decommission`, or a custom phase). It describes the document, not a component's support status. Using it for support would be a category error.

### The registered place is component properties

The CycloneDX Property Taxonomy registers a `cdx:lifecycle:milestone` namespace for component and service lifecycle facts. The relevant entries are ISO 8601 dates or timestamps carried in `component.properties[]`:

| Property name | Meaning |
|---|---|
| `cdx:lifecycle:milestone:endOfSupport` | The manufacturer ceases any and all support. The taxonomy calls this a transfer of risk to the consumer |
| `cdx:lifecycle:milestone:endOfLife` | The manufacturer stops selling the product after its useful life |
| `cdx:lifecycle:milestone:endOfGuaranteedSupport` | The manufacturer no longer provides assured support; further support is discretionary |
| `cdx:lifecycle:milestone:endOfDevelopment` | Development of the component or service ceases |
| `cdx:lifecycle:milestone:endOfProduction` | New units stop being produced |
| `cdx:lifecycle:milestone:endOfMarketing` | Active promotion or advertising stops |
| `cdx:lifecycle:milestone:generalAvailability` | General availability of the component or service |
| `cdx:lifecycle:milestone:endOfBusinessOperations` | The manufacturer ceases business |

A property is a plain name/value pair, for example:

```json
{
  "type": "library",
  "name": "example",
  "version": "2.4.0",
  "purl": "pkg:pypi/example@2.4.0",
  "properties": [
    {
      "name": "cdx:lifecycle:milestone:endOfSupport",
      "value": "2027-01-31T00:00:00Z"
    }
  ]
}
```

There is no registered `cdx:lifecycle:supportLevel` property. A support level can only be inferred from which milestone is present and the current date. Do not invent a `supportLevel` property under the `cdx` namespace: the taxonomy says unofficial names must not be used there. If a literal level is needed, that is a taxonomy registration request, not an OpenPulse field choice.

### What consumers read today

- Dependency-Track ingests CycloneDX component properties (Dependency-Track issue #2560, closed; PR #3499) and exposes them through its API and UI. That makes properties a usable transport.
- Dependency-Track does not natively treat end of life or end of support as a component state. Its EOL/EOS request (issue #3108) was still open on 2026-08-18, and a comment there notes that lifecycle data is not a first-class Dependency-Track concept. A later comment reports component properties being dropped on one import path (issue #4170). A property can therefore arrive and still not be actionable in the consumer.
- The Dependency-Track maintainers point to Common Lifecycle Enumeration (CLE, Ecma-428), OpenEoX and the Transparency Exchange API as future lifecycle channels. Those are worth tracking, but they are not a CycloneDX field a consumer reads today.

The practical conclusion: `cdx:lifecycle:milestone:*` is the correct registered carrier, but treat it as data for a consumer that already understands the taxonomy, not as a verdict the ecosystem acts on.

## 2. SPDX 2.3 and 3.0

### SPDX 2.3

SPDX 2.3 Package information defines one relevant field:

- **7.27 Valid until date.** JSON `validUntilDate`, tag `ValidUntilDate`, RDF `spdx:validUntilDate`. The specification says: "This field provides a place for recording the end of the support period for a package from the supplier." It is optional and is a date-time. There is no support-level field in SPDX 2.3.

So SPDX 2.3 can carry the end-of-support date and nothing else. A bare "supported" or "limited support" state cannot be expressed.

### SPDX 3.0 and 3.0.1

SPDX 3.0 makes support a first-class property of the Software profile's `Package` class (inherited from the Core artifact model):

- **`supportLevel`** (Core property; range `SupportType`; cardinality `0..*`). "Specifies the level of support associated with an artifact."
- **`validUntilTime`** (Core property; type `DateTime`; cardinality `0..1`). "Specifies until when the artifact can be used before its usage needs to be reassessed."

The `SupportType` vocabulary has these entries:

| Value | Meaning |
|---|---|
| `deployed` | Supported and known to be deployed and in use |
| `development` | In active development, not ready for formal support |
| `endOfSupport` | A defined end of support exists; the text says this may also be called end of life, and points to a valid-until date |
| `limitedSupport` | Released, with limited support from the supplier |
| `noAssertion` | No assertion about support is made; the default when no other type is used |
| `noSupport` | No support from the supplier; the consumer assumes the obligations |
| `support` | Released and supported by the supplier |

Note one inconsistency in the published model: the `SupportType` text refers to a `validUntilDate`, while the actual SPDX 3.0 property is `validUntilTime` (the SPDX 2.3-to-3.0 naming guide also records `validUntilDate` -> `validUntilTime`). Implementers should use `validUntilTime`.

`supportLevel` allows more than one value, which fits a fact that can hold several true entries at once (for example `support` plus `deployed`). It does not fit a single OpenPulse state cleanly, so emit only the entries the evidence establishes.

## 3. The mapping

Columns are the OpenPulse fact and the fields to write in each format. `-` means "leave the field out". `noAssertion` is SPDX 3.0's explicit unknown.

| OpenPulse fact | CycloneDX 1.6+ | SPDX 3.0 | SPDX 2.3 |
|---|---|---|---|
| Source declares the line supported; support end date known and in the future | `cdx:lifecycle:milestone:endOfSupport` = support end date | `supportLevel`: `support` (or `limitedSupport`); `validUntilTime` = support end date | `validUntilDate` = support end date |
| Source declares the line supported; no end date | `-` (CycloneDX has no bare "supported" milestone) | `supportLevel`: `support`; `-` for `validUntilTime` | `-` |
| End of support (effective or past) | `cdx:lifecycle:milestone:endOfSupport` = support end date | `supportLevel`: `endOfSupport`; `validUntilTime` = support end date | `validUntilDate` = support end date |
| End of life (effective or past) | `cdx:lifecycle:milestone:endOfSupport` = EOL date (for an OSS release line EOL means no further fixes); `cdx:lifecycle:milestone:endOfLife` = EOL date optional | `supportLevel`: `endOfSupport` (the vocabulary equates the two); `validUntilTime` = EOL date | `validUntilDate` = EOL date |
| EOL or support ended, date not published | `-`; annotation only (a milestone needs a date) | `supportLevel`: `endOfSupport`; `-` for `validUntilTime` | `-`; annotation only |
| Upcoming end of support | `cdx:lifecycle:milestone:endOfSupport` = future date | `supportLevel`: `support` (or `limitedSupport`); `validUntilTime` = future date | `validUntilDate` = future date |
| Upcoming end of life | `cdx:lifecycle:milestone:endOfSupport` = future EOL date; `endOfLife` optional | `supportLevel`: `support` (or `limitedSupport`); `validUntilTime` = future date | `validUntilDate` = future date |
| Deprecated | `-` for lifecycle milestones; do not use `endOfSupport` or `endOfLife` | Do not force a support level; record the fact as an annotation | `-` |
| Archived | `-` for lifecycle milestones; repository activity is not a supplier support statement | Do not force a support level; record the fact as an annotation | `-` |
| No support state established | `-` | `supportLevel`: `noAssertion`; `-` for `validUntilTime` | `-` |
| `NO-DATA` / not established | `-` | `supportLevel`: `noAssertion`; `-` for `validUntilTime` | `-` |

Four rules keep the table honest:

- **Deprecated and archived are not support levels.** They are real facts OpenPulse reports, but neither a deprecated package nor an archived repository is necessarily out of support, and saying so in an SBOM would overstate the evidence. Keep them in the annotation, not in `supportLevel` or a lifecycle milestone.
- **"Supported" needs a source that says so, and both dates in the future.** If the only basis is the absence of an EOL event, the answer is unknown, not `support`. A passed support date means end of support (or `limitedSupport` when the source still promises some support), even when the EOL date is in the future; the EOL date is never written as the support end date. `core/agent_tools.py` `_cycle_status` currently checks only `eol`, so it must be extended before it feeds this mapping.
- **For OSS release lines, EOL is end of support.** endoflife.date records when a release line stops receiving fixes, not when a manufacturer stops selling. That is the taxonomy's `endOfSupport`; `endOfLife` (the manufacturer stops selling) may be written alongside but is not the primary milestone. Dependency-Track reads component properties generically and has no native EOL/EOS state (section 1), so the milestone name is what a consumer sees. When both a support end date and an EOL date are published, the earlier support end date fills `endOfSupport` and `validUntilTime`; the EOL date goes only in `endOfLife` (CycloneDX) or the annotation.
- **An explicit declaration outranks `noAssertion`.** The `support` row applies when the source declares support. `noAssertion` is only for a line where no support state is established; a supported line with no end date is not also "no support end date established".

## 4. The `UNKNOWN` rule

The invariant is the one OpenPulse already states elsewhere: unknown is never clean, and absence of a support declaration is never a support declaration (`README.md`, `docs/INSUFFICIENT_EVIDENCE.md`).

`core/freshness.py` `UNKNOWN` is a statement about the effective date, not about the lifecycle state: a dateless `eol: true` is UNKNOWN for freshness yet is a known end of life (`reports/lifecycle.py` records it with `date: None`). It maps like the "date not published" row above: SPDX 3.0 can say `endOfSupport` without `validUntilTime`, while CycloneDX and SPDX 2.3 can only annotate, because their lifecycle fields are dates.

Per format:

- **CycloneDX 1.6+.** There is no registered "unknown" value for `cdx:lifecycle:milestone` and the values are ISO 8601 dates. Leave the property out. Never write a placeholder date (`1970-01-01`, `9999-12-31`, an empty string) and never write a milestone without a cited date. If a consumer needs an explicit unknown, that needs a newly registered property; until then, put the unknown in the evidence contract's `unknowns` and in the companion annotation, not in a fabricated milestone. An explicit unknown string in the milestone would either fail the date expectation or be silently ignored, and absence would still be read in its place.
- **SPDX 3.0.** Use `supportLevel: noAssertion`. It is the standards-defined explicit unknown and the model's default when no support type is used. It must never be `support`. Leave `validUntilTime` out unless the date is established.
- **SPDX 2.3.** There is no support-level field. Leave `validUntilDate` out; absence is the only representation. Because a consumer can read absence either as unknown or as unmentioned, pair it with an annotation or the separate evidence contract when the distinction matters.

This puts a request on consumers as well as producers: missing CycloneDX lifecycle properties, missing SPDX 2.3 `validUntilDate`, and SPDX 3.0 `noAssertion` must all be treated as not established, never as supported. No format, as used by real generators and consumers today, guarantees that on its own.

## 5. How evidence is referenced

An SBOM field carries a value, not the case for the value. For vulnerability facts, OpenPulse's evidence is the evidence contract (`docs/EVIDENCE_CONTRACT.md`): a versioned JSON document with a canonical content hash, cited sources, and explicit unknowns. The mapping should keep the SBOM value typed and point back to the source rather than stuffing provenance into the value.

Lifecycle facts are not in a contract today. Contracts are built per event or verdict, and the lifecycle surface this note draws on (`reports/lifecycle.py`, `project_lifecycle`, `dependency_status` cycles) emits none; a supported line has no event at all. Every contract also sets `verdict_meaning.maintenance_or_support` to `not_evaluated` (`core/verdict_meaning.py`), so citing a vulnerability verdict contract for a support value would misrepresent it as evaluated. Until a lifecycle evidence record exists (an additive contract minor or a separate lifecycle export), cite the endoflife.date product URL and the fetch time from the collector or lookup status directly, together with the cycle value and date. That record is a prerequisite for `annotate-sbom` if the citation rule below is to name a contract hash.

What to reference, from the contract once lifecycle facts are carried by one:

| Contract field | Use |
|---|---|
| `provenance.content_hash` | The identity of the exact contract that supports the value. `jcs-sha256` since contract 2.0.0 |
| `evidence_refs[].source_name`, `.url`, `.authority`, `.fetched_at` | Who said it, where, how authoritative, when fetched |
| `temporal.effective_date` | The date written into the SBOM field, when the fact is effective |
| `temporal.announcement_date` | Distinguishes "announced" from "effective" when a consumer needs it |
| `temporal.last_verified` | The freshness of the fact; pair with the consumer's own age bound |
| `identity` and the component `purl` | Binds the value to the component, not to a name that may collide |
| `unknowns` | The facts the contract does not establish, including a support level |

Where to put the reference in each format:

- **CycloneDX.** Keep the milestone property typed (a date). Add a `component.externalReferences[]` entry with type `other`, the URL of the contract or its durable location, and a `comment` naming the `provenance.content_hash`. A BOM-level `metadata.properties` or `externalReferences` entry can carry the same reference once for the whole run. Do not put the hash in the milestone value.
- **SPDX 3.0.** Add an `annotation` on the `Package` with the contract hash and URL in its `statement`, or an external reference. Keep `supportLevel` and `validUntilTime` as their typed values.
- **SPDX 2.3.** There is no typed place for a hash. Use `PackageExternalRefs` (category `OTHER`, type `other`, locator the contract URL) and/or `PackageComment` or `PackageAttributionTexts` naming the hash. Do not put a hash in `validUntilDate`.

A consumer that needs to justify a value recomputes or resolves the contract hash. If the contract is not available, the SBOM value is unproven and should be treated as such.

For lifecycle facts today, substitute the endoflife.date product URL (for example `https://endoflife.date/python`) and the fetch time for the contract URL and hash, and keep the annotation short: source, cycle, value and date. Do not imply that a contract hash exists.

The same pattern generalizes: an SBOM annotation should name the content hash when one exists (otherwise the source URL and fetch time) and the date, and should not restate a legal conclusion.

## 6. Where it goes in OpenPulse

Recommendation: both an annotate command and an export, with one shared mapping and no second matching engine.

1. **Annotate an existing SBOM (primary).** A command such as `openpulse annotate-sbom IN -o OUT` reads a CycloneDX or SPDX document, resolves each component by purl through the existing `core/sbom_reader.py` normalization, and writes the lifecycle fields above. Components that cannot be resolved are skipped and recorded, never guessed, matching the reader's current skip-and-record behaviour. Re-running replaces only OpenPulse-owned properties or annotations and preserves everything else. This is primary because the SBOM consumer already holds the document.
2. **Export (secondary).** The same mapping should be available as an export for a run that has contracts but no SBOM, for example from `lifecycle-report` or a future lifecycle contract export. The human-readable lifecycle report stays as it is; the export is the machine form of the same facts.

Design constraints for either surface:

- No compliance claim and no "certified" wording in output.
- Unknown stays unknown by the rule in section 4; never add `support` because no EOL event was seen.
- Every written value cites its source and date, and the contract hash once a lifecycle evidence record exists, as in section 5.
- Deterministic ordering and idempotent re-runs, so output can be diffed and hashed.
- State the source's date and fetch time, and let the consumer apply its own freshness bound.
- Do not change any verdict, contract version, default or exit code. If a new contract field is ever needed, it is an additive contract minor raised separately.

## Open questions for review

- Should OpenPulse request a registered CycloneDX `cdx:lifecycle:supportLevel` property, or keep milestones only? Milestones are registered today; a literal level is not.
- Should the first implementation emit SPDX 3.0 at all, or start with CycloneDX and SPDX 2.3 while SPDX 3.0 reader support for `supportLevel` remains uneven?
- For CycloneDX, should the contract reference live on each component, once at BOM level, or both?
- Is a positive `support` with no end date worth emitting (SPDX only), or should OpenPulse require a date before it writes any support level?
- Lifecycle dates change. An annotated SBOM is a snapshot; how prominently should the output say that the values can go stale, given the time-series concern the Dependency-Track maintainers raise?
- Should lifecycle facts get an additive contract minor (a lifecycle evidence record) or a separate lifecycle export, and is that record a prerequisite for `annotate-sbom` or only for the contract-hash citation?
- Should `reports/lifecycle.py` (boolean `support`) and `_cycle_status` (ignores `support`) be corrected in a separate PR before any SBOM mapping is implemented?

## Non-goals

- No compliance determination, attestation or certification.
- No claim that an SBOM field is itself evidence.
- No change to verdict semantics, contract versions or exit codes.
- No new matching engine: component resolution reuses the existing purl path.

## Sources

All URLs checked 2026-12-12.

- CycloneDX 1.6 JSON schema, `definitions.component` and `definitions.metadata.properties.lifecycles`: <https://github.com/CycloneDX/specification/blob/master/schema/bom-1.6.schema.json>
- CycloneDX 1.7 JSON schema, `definitions.component` and `definitions.metadata.properties.lifecycles`: <https://github.com/CycloneDX/specification/blob/master/schema/bom-1.7.schema.json>
- CycloneDX Property Taxonomy, `cdx:lifecycle` namespace: <https://github.com/CycloneDX/cyclonedx-property-taxonomy/blob/main/cdx/lifecycle.md> and <https://cyclonedx.github.io/cyclonedx-property-taxonomy/cdx/lifecycle.html>
- CycloneDX Property Taxonomy, parent rules on the `cdx` namespace: <https://github.com/CycloneDX/cyclonedx-property-taxonomy/blob/main/cdx.md>
- SPDX 2.3, section 7.27 Valid until date: <https://spdx.github.io/spdx-spec/v2.3.1/package-information/#727-valid-until-date>
- SPDX 2.3 JSON schema, `packages[].validUntilDate`: <https://github.com/spdx/spdx-spec/blob/support/2.3/schemas/spdx-schema.json>
- SPDX 3.0.1, Software `Package` class (`supportLevel`, `validUntilTime`): <https://spdx.github.io/spdx-spec/v3.0.1/model/Software/Classes/Package/>
- SPDX 3.0.1, Core `supportLevel` property: <https://spdx.github.io/spdx-spec/v3.0.1/model/Core/Properties/supportLevel/>
- SPDX 3.0.1, Core `SupportType` vocabulary: <https://spdx.github.io/spdx-spec/v3.0.1/model/Core/Vocabularies/SupportType/>
- SPDX 2.3 to 3.0 naming differences (`validUntilDate` -> `validUntilTime`): <https://spdx.github.io/using/diff/v2.3-v3.0/>
- Dependency-Track issue #2560, component properties: <https://github.com/DependencyTrack/dependency-track/issues/2560>
- Dependency-Track issue #3108, end of life / end of support: <https://github.com/DependencyTrack/dependency-track/issues/3108>
- Dependency-Track issue #4170, component properties dropped on import (reported in issue #3108 comments): <https://github.com/DependencyTrack/dependency-track/issues/4170>
- SPDX tools listing (reader support claims are vendor-provided, not verified here): <https://spdx.dev/use/spdx-tools/>
- endoflife.date API (v0, the endpoint the collector reads): <https://endoflife.date/docs/api/>
- endoflife.date v0 API generator, `support` kept backward compatible as `!eoas` for booleans: <https://github.com/endoflife-date/endoflife.date/blob/master/_plugins/generate-api-v0.rb>
- endoflife.date v1 API schema, `isEoas` = "whether the active support phase is over": <https://endoflife.date/docs/api/v1/openapi.yml>

Local references:

- `docs/EVIDENCE_CONTRACT.md`, `docs/INSUFFICIENT_EVIDENCE.md`
- `core/schema/enums.py`, `core/agent_tools.py`, `core/freshness.py`, `core/verdict_meaning.py`, `core/sbom_reader.py`
- `collectors/endoflife/collector.py`
- `reports/lifecycle.py`
