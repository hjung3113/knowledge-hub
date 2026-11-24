# Contracts and Evidence Rules (Draft)

The [contract schemas](../apps/agent/contracts/) use JSON Schema Draft 2020-12. [Test fixtures](../tests/fixtures/contracts/) demonstrate the file shapes with real snapshot IDs and synthetic claims.

## 1. Source bundle (collector output)

The [source bundle schema](../apps/agent/contracts/source_bundle.schema.json) requires a `bundle_id`, `target_doc_id`, primary `repository`, full 40-hex Git `revision`, `collected_at` timestamp and `sources`. Every source has a unique `ref`, source repository and revision, locator, classification and `sha256:<64 hex>` content hash. Sources in the primary repository share the bundle revision.

| Source kind | Required locator fields |
| --- | --- |
| `git` | `path`, with optional `start_line` and `end_line` |
| `storybook` | `story_id` |
| `endpoint` | `endpoint_id` |
| `db_table` | `schema` and `table` |
| `document` | `url` for an ADR, issue or PR |
| `affine` | `workspace_id` and `document_id` |

A validated bundle is eligible for external processing only when every source is `public` or `externally_approved`. The classification gate denies `internal_only`, `restricted` and `unknown`. The current product source is `hjung3113/analytics-platform`. Its committed content is classified `public` under the 2026-11-25 owner decision. In-house menus and company data stay outside that classification.

## 2. Doc proposal (model output)

A [proposal](../apps/agent/contracts/doc_proposal.schema.json) names its input by `bundle_id` and `source_revision`. Its `doc_id` identifies the bundle's target page. It contains sections, claims and explicit unknowns.

### Required invariants

1. Every `claims[].source_refs` is nonempty and points to an existing item in the input source bundle.
2. `doc_id` is a slug path and must map to exactly one output page.
3. `source_revision` comes from the collector.
4. Story IDs, props, event names and routes come from a real manifest or source.
5. Render the JSON to MDX using a deterministic template and allowlisted components.
6. Every proposal has `review_required: true` and `status: draft`. Publication approval is a separate human decision.
7. Validation records false or missing claims. Drafts preserve unresolved questions in `unknowns`.

## 3. Review verdict

A [verdict](../apps/agent/contracts/review_verdict.schema.json) addresses one claim by `doc_id`, `bundle_id`, `source_revision`, and zero-based `section_index` and `claim_index`. Review against the same proposal order. If claims are reordered or rewritten, regenerate the verdicts.

- `verified` requires nonempty `source_refs` and means the reviewer found that the cited source supports the claim.
- `needs_revision` records false or contradictory text. Add a suggested correction and evidence when available.
- `unknown` records incomplete evidence that requires owner review.
- `blocked` records a security, evidence or validation blocker.

A model or deterministic reviewer may record a recommendation. Only a human verifier can supply `approval: { "approved": true }` on a `verified` verdict. The validator also requires the addressed proposal when approval is supplied. A per-claim approval does not replace PR approval.

## 4. Document publishing

1. Collect the source bundle, classify sources, and hash the collected material before drafting.
2. Validate schemas, revisions, bundle IDs and source references.
3. Generate MDX using allowlisted static components, then check links and metadata offline and run the Next.js build.
4. Submit a PR showing the source revision and review notes.
5. Merge after human review and publish the approved static export.

## 5. Usage journal

The [usage journal schema](../apps/agent/contracts/usage_journal.schema.json) validates one JSON Lines entry at a time. A `doc_sync_batch` records the merged `main` SHA and batch date for the daily post-merge run. Optional `base_revision` and `pr_numbers` describe the batch input. `credit_use` and `manual` use the same entry format.

Each entry records identifiers, token counts, estimated USD, optional provider-reported totals, result hash, sensitivity and outcome. A failed entry requires an enumerated failure reason. Store prompt text, source excerpts and credentials outside this journal. The proposal schema has no usage field.

## 6. MVP limitation

The offline validator checks the five contracts, resolves evidence references, and checks Storybook, endpoint and table IDs against the committed snapshots. The MDX checks enforce metadata, allowed syntax and local links. A successful offline check attests to contract and snapshot consistency. Claim meaning, Git paths, document URLs and AFFiNE locators still need review. The CLI lists source locators it could not check offline.

Collectors, provider calls, the JSON-to-MDX renderer, journal writers and PR automation are future execution steps. The journal format and validation already run offline.

## 7. Trace catalog

A [trace catalog](../apps/agent/contracts/trace_catalog.schema.json) names its bundle, repository and revision. Node and edge IDs are unique across the catalog. Each item has a status, evidence refs, revision, sensitivity, verification timestamp or null, and a description. Nodes identify their owning repository and optional team. Edges name existing `from` and `to` nodes.

`verified` requires a timestamp and at least one evidence reference checked against a matching snapshot. Neither endpoint of a verified edge may be blocked. `unknown` and `blocked` require a reason so that gaps such as dynamic SQL or in-house handlers remain visible. `inferred` records a candidate relationship.

| Epic node kind | Schema ID |
| --- | --- |
| System | `system` |
| Service | `service` |
| Module | `module` |
| Feature | `feature` |
| Screen | `screen` |
| Route | `route` |
| Component | `component` |
| Story | `story` |
| API Operation | `api_operation` |
| Handler | `handler` |
| UseCase | `use_case` |
| DB Schema | `db_schema` |
| DB Table | `db_table` |
| DB View | `db_view` |
| DB Column | `db_column` |
| DB SP | `db_stored_procedure` |
| Domain Concept | `domain_concept` |
| Flow | `flow` |
| Test | `test` |
| ADR | `adr` |
| Runbook | `runbook` |
| Document | `document` |
| Issue | `issue` |
| PR | `pr` |
| Release | `release` |

| Epic edge kind | Schema ID |
| --- | --- |
| contains | `contains` |
| implements | `implements` |
| renders | `renders` |
| calls | `calls` |
| reads | `reads` |
| writes | `writes` |
| depends_on | `depends_on` |
| produces | `produces` |
| consumes | `consumes` |
| documented_by | `documented_by` |
| tested_by | `tested_by` |
| decided_by | `decided_by` |
| tracked_by | `tracked_by` |
| changed_by | `changed_by` |
