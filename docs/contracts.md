# Contracts and Evidence Rules (Draft)

The [contract schemas](../apps/agent/contracts/) use JSON Schema Draft 2020-12. [Test fixtures](../tests/fixtures/contracts/) demonstrate the file shapes with real snapshot IDs and synthetic claims.

## 1. Source bundle (collector output)

The [source bundle schema](../apps/agent/contracts/source_bundle.schema.json) requires a `bundle_id`, `target_doc_id`, primary `repository`, full 40-hex Git `revision`, `collected_at` timestamp and `sources`. Every source has a unique `ref`, source repository and revision, locator, classification and `sha256:<64 hex>` content hash. Sources in the primary repository share the bundle revision. Repository comparisons use a lowercase GitHub `owner/name` key.

| Source kind | Required locator fields |
| --- | --- |
| `git` | `path`, with optional `start_line` and `end_line` |
| `storybook` | `story_id` |
| `endpoint` | `endpoint_id` |
| `db_table` | `schema` and `table` |
| `db_view` | `schema` and `view` |
| `route` | `method` and `path` |
| `component_prop` | `component` and `prop` |
| `document` | `url` for an ADR, issue or PR |
| `affine` | `workspace_id` and `document_id` |

Source-bundle export (`python -m automation.collectors.bundle`) reads a reviewed spec conforming to [`bundle_spec.schema.json`](../apps/agent/contracts/bundle_spec.schema.json), assigns each source's `classification` from [`automation/policy/sources.json`](../automation/policy/sources.json) (`hjung3113/analytics-platform` → `public`; all other repositories → `unknown`), and computes `content_hash` deterministically:

- **`git`:** SHA-256 over the exact raw bytes of the cited line range (or single line when `end_line` is omitted), or the whole file when no line range is given.
- **`storybook`, `endpoint`, `db_table`, `db_view`, `route`, `component_prop`:** SHA-256 over the UTF-8 canonical JSON serialization (recursively sorted keys, compact `,` and `:` separators, unescaped UTF-8) of the matched snapshot entry.

The offline validator compares a typed reference's hash and display locator to the same values used by the exporter. Storybook and endpoint locators come from the snapshot header. Table, view and route locators come from the matched entry. A Git display locator must match its structured path and optional line range.

Storybook snapshots record the batch in `revision` and the observed deployment in `observed_revision` when carried forward. Bundles and impact locators carry the observed SHA when it differs from the batch. Storybook `SourceRef` uses `rev` for the observed SHA and `batchRev` for a different batch SHA. The validators check both coordinates against the snapshot for current pages. Story links and verification badges refer to the observed deployment, and current pages and catalog items whose verification depends on it retain their verification dates until another deployment is observed.

In `db-views.json`, a view renamed or moved to a different schema is listed under its new key, with a locator pointing to the name-changing migration statement. If the collector cannot resolve a name change, it adds an optional top-level `unresolved` array.

- Each item has `file` (repository-relative migration path), `line` (1-based statement line), and `kind` (`rename`, `set_schema` or `dynamic_alter`). A dynamic entry points to the enclosing `DO` statement.
- New entries include a `content_hash` (`sha256:` followed by 64 lowercase hex digits) of the entire `ALTER` or enclosing `DO` statement. The collector masks SQL comments, collapses whitespace runs and omits the outer statement terminator. It applies the same normalization within dollar-quoted PL/pgSQL `DO` bodies and preserves strings, quoted identifiers and whitespace that can affect literal concatenation. Earlier snapshots may omit the hash.
- Optional `source` and `target` objects contain the readable `schema` and/or `view` parts of the old and new keys. Consumers can use these hints to identify evidence that needs review.
- `snapshot.entry_count` counts active entries in `views`. The collector omits `unresolved` when it finds no unresolved changes. Dynamic SQL detection looks for recognizable view rename or schema move text inside `DO` blocks. It cannot infer DDL assembled without those clues.

Sync treats a retired view key as missing evidence and holds for a manual re-pin. It also holds when a new or changed unresolved statement names a cited view or could affect it because the source name is unknown. Carry-over requires matching migration path, line, kind, any source and target names, and the content hash. For a legacy base entry, sync re-extracts the migration at the pinned base commit and requires an unambiguous matching hash. An unavailable file, missing match or ambiguous hash leaves the change unresolved for the batch. The source's `hold_reason` and the batch summary identify the migration path and line.

Reviewed collection specs live in `atlas/specs/<name>.json`. Committed atlas sets follow the convention `atlas/catalog/<name>.json` paired with `atlas/bundles/<name>.json` and validated against `atlas/snapshots/<repo name>/` (for example, [`atlas/snapshots/analytics-platform/`](../atlas/snapshots/analytics-platform/README.md)). Standalone `atlas/bundles/<name>.json` bundles without a catalog are also discovered and validated for schema and snapshot consistency. Running `python scripts/validate_contracts.py` with no arguments validates both the test fixtures and every discovered atlas set.

The classification gate admits a validated bundle only when every source is `public` or `externally_approved`, and denies `internal_only`, `restricted` and `unknown`. Under the 2026-11-25 owner decision only allowlisted sources classified `public` may be sent. No source is classified `externally_approved`, and classifying one needs a new owner decision. The current product source is `hjung3113/analytics-platform`. Its committed content is classified `public` under the 2026-11-25 owner decision. In-house menus and company data stay outside that classification.

## 2. Doc proposal

A [proposal](../apps/agent/contracts/doc_proposal.schema.json) names its input by `bundle_id` and `source_revision`. Its `doc_id` identifies the bundle's target page. It contains sections, claims and explicit unknowns.

### Required invariants

1. Every `claims[].source_refs` is nonempty and points to an existing item in the input source bundle.
2. `doc_id` is a slug path and must map to exactly one output page.
3. `source_revision` comes from the collector.
4. Story IDs, props, event names and routes come from a real manifest or source.
5. Render the JSON to MDX using a deterministic template and allowlisted components.
6. Every proposal has `review_required: true` and `status: draft`. Publication approval is a separate human decision.
7. Validation records false or missing claims. Drafts preserve unresolved questions in `unknowns`.

`automation.render.render_proposal` validates proposal and bundle structure, checks claim refs, and escapes text, headings and attributes as inert content. Git and Storybook refs use `SourceRef`. Other snapshot evidence renders its locator in inline code and adds a Git SourceRef when the snapshot identifies the defining file and lines. Claims are marked inferred by default. Matching human or deterministic verdicts can mark claims verified. Model verdicts can mark a claim unknown or blocked. Identical inputs produce identical draft MDX.

## 3. Review verdict

A [verdict](../apps/agent/contracts/review_verdict.schema.json) addresses one claim by `doc_id`, `bundle_id`, `source_revision`, zero-based `section_index` and `claim_index`, and `proposal_hash`. The hash binds the verdict to the entire proposal, so any change to the proposal requires a new verdict.

Compute `proposal_hash` as `sha256:<64 hex>` over the UTF-8 encoding of the parsed proposal serialized as canonical JSON. Sort object keys recursively, preserve array order, omit whitespace between tokens, and leave non-ASCII characters unescaped. File formatting, object key order and equivalent string escapes have no effect. To print the hash, run `python scripts/validate_contracts.py --print-proposal-hash <file>`.

- `verified` requires nonempty `source_refs` and means the reviewer found that the cited source supports the claim.
- `needs_revision` records false or contradictory text. Add a suggested correction and evidence when available.
- `unknown` records incomplete evidence that requires owner review.
- `blocked` records a security, evidence or validation blocker.

Model and deterministic verdicts are recommendations. A `verified` verdict from a self-declared `human` reviewer may include `approval: { "approved": true }`. The validator requires the addressed proposal when approval is supplied and checks the hash whenever it has both the proposal and verdict. Reviewer `kind` and `id` are self-declared, so passing verdicts are structurally valid only. Approval takes effect through authenticated human review in the docs PR.

## 4. Document publishing

1. Collect the source bundle, classify sources, and hash the collected material before drafting.
2. Validate schemas, revisions, bundle IDs and source references.
3. Generate MDX using allowlisted static components. Run `python scripts/validate_docs.py` from the repository root to check the content file set, navigation JSON, proposal schema gates, repository links and anchors, and `SourceRef` resolution against committed snapshots. The Finding pages require exact locator matches in the Finding bundle. In `apps/docs`, run `npm run check:mdx` to check MDX syntax, frontmatter and local content links. The Node gate also runs before every `npm run build` and `npm run dev`.
4. Submit a PR showing the source revision and review notes.
5. Merge after human review and publish the approved static export.

### Daily sync artifact

The [impact schema](../apps/agent/contracts/sync_impact.schema.json) describes the batch date, allowlisted repository, base and head, commits, merged PR numbers, changed paths, and per-document decisions with old and new locators and SHA-256 hashes. The input hash covers base, head and each source's head hash. A missing source has no new locator or hash. When present, the component-props snapshot is regenerated from its extraction spec using the pinned TypeScript parser. The Storybook record states whether the index was carried forward and preserves the observed deployment revision.

`skip` and `hold` produce only `impact.json` and `summary.md`. `publish` also produces proposal/bundle pairs and a `tree/` overlay. The publisher accepts regular JSON files under `atlas/snapshots/`, `atlas/specs/`, `atlas/bundles/` and `atlas/catalog/`, plus MDX and `meta.json` files under `apps/docs/content/docs/`. Symlinks and path escapes are rejected. The impact report can request removal of a prior snapshot that is absent from the regenerated set. All publication gates run before any push.

The `docs-sync/*` branches are reserved for the workflow. After every non-dry inspection, the publisher reconciles open PRs from this repository's `docs-sync/YYYY-MM-DD` branches to the default branch. It refreshes and reconciles a PR opened by a maintainer from the compare link the same way it handles a PR opened by the bot. It reads each proposal's source SHA from the committed Git snapshot at the PR head and compares it with the inspection SHA using the platform commit graph exported by the read-only inspect job. A `skip`, a `hold`, or a projected tree that matches Hub default closes proposals at the same platform SHA or an ancestor, with the decision, both SHAs and the reason in a comment. Before each closure the publisher checks the live Hub default-branch head against the inspected Hub SHA. The batch branches remain available. An inspection at an ancestor of an open proposal exits successfully with a summary and leaves the newer proposal intact. Dry-run inspection produces reports without invoking the publisher.

Published pages under `apps/docs/content/docs/decisions-operations/sync-log/` retain the source revision and line ranges of the batch that created them. If a later batch has the same date and document, its new log page includes the head SHA in the slug. The offline docs validator checks the format of historical `SourceRef` locators, the repository allowlist, and consistency with any page-level revision. Historical references are exempt from current snapshot revision and locator membership checks and from bundle membership checks.

Git paths that cannot be decoded as UTF-8 are excluded from citable snapshots. In `impact.json`, `uncitable_paths` lists these paths at head as escaped bytes. Changed paths and per-commit paths record those bytes in `uncitable_old_path` or `uncitable_new_path`.

## 5. Usage journal

The [usage journal schema](../apps/agent/contracts/usage_journal.schema.json) validates one JSON Lines entry at a time. A `doc_sync_batch` records the merged `main` SHA and batch date for the daily post-merge run. Optional `base_revision` and `pr_numbers` describe the batch input. `credit_use` and `manual` use the same entry format.

Each entry records identifiers, token counts, estimated USD, optional provider-reported totals, result hash, sensitivity and outcome. A failed entry requires an enumerated failure reason. Store prompt text, source excerpts and credentials outside this journal. The proposal schema has no usage field.

## 6. MVP limitation

The offline validator checks the contracts, resolves evidence references, and checks `git` (blob path, line-range bounds and order, and whole-file SHA-256), `storybook`, `endpoint`, `db_table`, `db_view`, `route` and `component_prop` sources against committed snapshots. `npm run check:mdx` enforces frontmatter, allowed MDX syntax and local content links using the build parser and schema. `validate_docs.py` checks the content file set, navigation JSON, proposal schema gates and repository Markdown links and anchors. A successful offline check attests to contract and snapshot consistency. Claim meaning, `document` URLs, `affine` locators and `git` line-range byte hashes (checked against a checkout via `python -m automation.collectors.bundle --check`) still need review or checkout verification. The CLI lists source locators it could not check offline.

Snapshot collection, bundle export, impact analysis, rendering and publication gates run offline. Branch and PR updates were exercised against a local Git remote and simulated GitHub CLI. Live scheduling, provider calls and journal writers remain open.

## 7. Trace catalog

A [trace catalog](../apps/agent/contracts/trace_catalog.schema.json) names its bundle, repository and revision. Node and edge IDs are unique across the catalog. Each item has a status, evidence refs, revision, sensitivity, verification timestamp or null, and a description. Nodes identify their owning repository and optional team. Edges name existing `from` and `to` nodes.

`verified` requires a timestamp and at least one snapshot-checked evidence reference with the same repository and revision as the item. A node uses its `owner.repository`. An edge uses the catalog's top-level `repository`. Neither endpoint of a verified edge may be blocked. `unknown` and `blocked` require a reason so that gaps such as dynamic SQL or in-house handlers remain visible. `inferred` records a candidate relationship.

The catalog's top-level revision tracks the batch. A verified item supported by carried-forward Storybook evidence retains its observed revision and verification timestamp while that evidence remains applicable.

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
