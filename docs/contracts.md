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

Sync treats a retired view key as missing evidence and holds for a manual re-pin. It also holds when a new or changed unresolved statement names a cited view or could affect it because the source name is unknown. Carry-over requires matching migration path, line, kind, any source and target names, and the content hash. For a legacy base entry, sync re-extracts the migration at the pinned base commit and requires an unambiguous matching hash. An unavailable file, missing match or ambiguous hash leaves the change unresolved for the batch. Inspection writes the recovered hashes into the run directory's base snapshot. The pre-send evidence check applies the same comparison to that snapshot and sends nothing for a document whose cited view is hit by a change that is not carried over. The source's `hold_reason` and the batch summary identify the migration path and line.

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

`automation.render.render_proposal` validates proposal and bundle structure, checks claim refs, and escapes text, headings and attributes as inert content. Git and Storybook refs use `SourceRef`. Other snapshot evidence renders its locator in inline code and adds a Git SourceRef when the snapshot identifies the defining file and lines. Claims are marked inferred by default. Matching human or deterministic verdicts can mark claims verified. In sync model sections, an agreeing verdict renders as inferred, a revision request or unknown verdict renders as unknown, and a blocked verdict renders as blocked. Identical inputs produce identical draft MDX.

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
3. Generate MDX using allowlisted static components. Run `python scripts/validate_docs.py` from the repository root to check the content file set, navigation JSON, proposal schema gates, repository links and anchors, and `SourceRef` resolution against committed snapshots and feature bundles. In `apps/docs`, run `npm run check:mdx` to check MDX syntax, frontmatter and local content links. The Node gate also runs before every `npm run build` and `npm run dev`.
4. Submit a PR showing the source revision and review notes.
5. Merge after human review and publish the approved static export.

### Feature bundle frontmatter

The offline gate requires an explicit `feature_bundle` wherever parsed content under `apps/docs/content/docs/` presents evidence. This includes Git or Storybook `SourceRef` components, `PropsTable`, `StoryList`, LikeC4 views with verified nodes, platform blob or tree links, and any verified `EvidenceStatus` badge. A page with verified frontmatter also requires a bundle. Moving a page between sections preserves this requirement. Historical sync logs follow the historical reference policy below.

The validator names the navigation exceptions by exact path. They may omit the bundle while they contain only navigation and carry a non-verified status. Ordinary Storybook navigation outside verified claims is allowed. The Server and Data index cites source files and uses its own bundle. A declared bundle must exist and match the page's repository and revision. Use lowercase alphanumeric slugs with optional single hyphens or underscores between segments. A bound feature page at `features/<feature>.mdx` or under `features/<feature>/` uses `atlas/bundles/<feature>.json`. Companion flows, ERDs and DB references declare the bundle covering their evidence. The page layout renders `Revision` from frontmatter.

Every Git SourceRef must match a bundled repository, revision and path. A line range must fit within one bundled excerpt or a whole-file item. A Git reference without lines requires a whole-file item. Storybook SourceRefs match an exact bundled Story ID, its observed revision and its batch revision. `PropsTable` requires the bundled export and variant Git locators and declared prop entries. `StoryList` requires every rendered Storybook docs and story ID in the bundle. The component reference pages use `components-pages`. A document SourceRef on a bound page serves as navigation and uses non-verified status. Use typed Git or Storybook SourceRefs for platform blob or tree links and Storybook deep links in a verified claim, including links authored with Markdown reference syntax.

A verified `EvidenceStatus` badge requires at least one rendered, bundle-checked Git or Storybook SourceRef in its claim container. A heading has its own claim, even inside a list item. Other claim containers are the nearest Markdown list item, Markdown table row or native `<details>` block. A paragraph with an inline `TraceLayer` also serves as a claim container outside those structures. Author `EvidenceStatus` and `SourceRef` as leaves. Code examples, generated tables and navigation links cannot support a badge. The fixed status legends on the overview, token and platform atlas pages display swatches and still declare bundles. Reviewers check whether a citation supports the prose.

Citations inside `Tabs`, `Tab`, `CodeBlockTabs` or `CodeBlockTab`, or in elements marked with `hidden` or `aria-hidden`, cannot support a verified badge. The Node gate rejects `hidden` on allowlisted wrappers on pages that declare a bundle.

Each verified LikeC4 node in an embedded view requires a pinned GitHub blob link. The offline gate checks its model and rendered node links against the repository, revision, path and optional line range in the bundle bound to each page that renders the view.

The Python evidence gate reads the same parsed MDX and frontmatter as the Node syntax gate. Install the pinned docs dependencies before running either gate. See [Add a feature page](../atlas/README.md#add-a-feature-page) for a complete example.

### Daily sync artifact

The [impact schema](../apps/agent/contracts/sync_impact.schema.json) describes the batch date, allowlisted repository, base and head, commits, merged PR numbers, changed paths, and per-document decisions with old and new locators and SHA-256 hashes. The input hash covers base, head and each source's head hash. A missing source has no new locator or hash. When present, the component-props snapshot is regenerated from its extraction spec using the pinned TypeScript parser. The Storybook record states whether the index was carried forward and preserves the observed deployment revision.

Docs sync binds newly listed head props for components the spec already cites. The optional `added_sources` list records the new refs, locators and hashes in component and prop order. An empty list is omitted, preserving the prior input hash for batches without additions. A new prop triggers review, and a page that renders it moves to draft for `cited evidence changed`. A missing cited prop still holds the batch. A generated ref collision fails inspection.

`skip` and `hold` produce only `impact.json` and `summary.md`. `publish` also produces proposal/bundle pairs and a `tree/` overlay. The publisher accepts regular JSON files under `atlas/snapshots/`, `atlas/specs/`, `atlas/bundles/` and `atlas/catalog/`, plus MDX and `meta.json` files under `apps/docs/content/docs/`. Symlinks and path escapes are rejected. The impact report can request removal of a prior snapshot that is absent from the regenerated set. All publication gates run before a docs-branch push.

After artifact upload, inspection extracts the clean Hub HEAD into a temporary directory, applies the publish overlay and removals there, and runs the same contract and docs validators used by publication. The checkout is never changed, and an overlay path Git ignores is refused. Failure stops the workflow before key checks or usage reservations.

Generated database pages start as drafts. The collector carries a verification date forward when the prior published page has verified metadata at the prior database bundle pin and the new page makes the same claims with byte-equivalent evidence. To verify new prose or intentionally re-anchor a claim to changed evidence, review the generated page against the pinned sources and record `status: verified` and the review date in `verified_at` in the Hub PR.

During a pin move, curated, glossary and database approval inputs come from the same inspected Hub commit, including snapshots, bundles, catalogs and diagram models. Directory fixtures can explicitly select `--directory-baseline` when Git metadata is absent. The standalone glossary collector applies the same status rule during regeneration and `--check`. Both commands use the completed deterministic logs to match glossary terms to Hub pages.

When Git hunk mapping cannot map a cited range, sync relocates it only if its exact line bytes occur once in the head file, including a file Git detects as renamed. Zero or multiple matches leave the citation missing.

Curated and glossary pages carry reviewed or verified status from the published page bound to the old bundle. Sync compares the page's prose and the evidence it renders, including rows from `PropsTable` and `StoryList` and views and node links from LikeC4. Git ranges are compared by their bytes after relocation. Badge claims also use the resolved Markdown link destinations in their own document context. A verification date stays at the original review date. The batch summary and generated sync log list demotions with reasons and citation locators, including claim IDs for catalog entries. A batch with demotions and no document-specific review gets a batch-level log. Existing missing-source holds and publication gates still apply.

During a publishing batch, inspection re-pins changed verified LikeC4 citations to their relocated ranges and marks their elements' evidence status `unknown`. The inspection summary and `diagram_demotions` in `impact.json` record the elements, their views, and the old and new links. Pages embedding those views go through the page review checks. Missing verified citations hold inspection. The summary and `unresolved_diagram_evidence` list unresolved optional LikeC4 citations by page. A continuing optional link on a draft page does not trigger a batch-level log by itself.

Inspect also exports the base snapshots and `excerpts/<doc slug>.json` for review documents. The canonical impact document contains the manifest of excerpt coordinates and hashes. Inspect emits its SHA-256 as a job output separately from the artifact. Before each request, draft checks that digest and revalidates the bundle, source classification, snapshot coordinates and excerpt bytes. Added props contribute head evidence from the validated snapshot. Unchanged sources contribute locators only. For a direct run without the digest, `--platform-repo` regenerates the manifest from the pinned Git commits and Hub baseline. When neither verification path is available, draft skips with `source_unavailable`.

Draft searches the usage journal, its stored results, and proposal receipts on the default branch and open `docs-sync/*` PR branches. Reused proposals and verdicts must match the journal result hashes and pass validation against the current bundle. Evidence text is untrusted. The draft job uploads only the contents of `draft/` as a separate handoff: `status.json`, a metadata-only `journal.jsonl` when there are records, and validated `<doc slug>/proposal.json`, `verdicts.json` and `missing-evidence.json` when available. Each model verdict addresses exactly one claim and binds to the proposal hash with a model reviewer and no approval. Publish validates the JSON again and renders the model sections itself. It stores accepted JSON at `atlas/proposals/<batch date>-<doc slug>.json`, with adjacent `.review.json` (verdicts and missing evidence) and `.receipt.json` (full input hash) files. The PR body lists review outcomes, usage and missing evidence.

The `docs-sync/*` branches are reserved for the workflow. After every non-dry inspection, the publisher reconciles open PRs from this repository's `docs-sync/YYYY-MM-DD` branches to the default branch. It refreshes and reconciles a PR opened by a maintainer from the compare link the same way it handles a PR opened by the bot. It reads each proposal's source SHA from the committed Git snapshot at the PR head and compares it with the inspection SHA using the platform commit graph exported by the read-only inspect job. A `skip`, a `hold`, or a projected tree that matches Hub default closes proposals at the same platform SHA or an ancestor, with the decision, both SHAs and the reason in a comment. Before each closure the publisher checks the live Hub default-branch head against the inspected Hub SHA. The batch branches remain available. An inspection at an ancestor of an open proposal exits successfully with a summary and leaves the newer proposal intact. Dry-run inspection produces reports without invoking the publisher.

Published pages under `apps/docs/content/docs/decisions-operations/sync-log/` retain the source revision and line ranges of the batch that created them. If a later batch has the same date and document, its new log page includes the head SHA in the slug. The offline docs validator checks the format of historical `SourceRef` locators, the repository allowlist, and consistency with any page-level revision. Historical references are exempt from current snapshot revision and locator membership checks and from bundle membership checks.

Verified badges in historical sync logs still require a visible Git or Storybook SourceRef in the same claim.

Git paths that cannot be decoded as UTF-8 are excluded from citable snapshots. In `impact.json`, `uncitable_paths` lists these paths at head as escaped bytes. Changed paths and per-commit paths record those bytes in `uncitable_old_path` or `uncitable_new_path`.

## 5. Usage journal

The [usage journal schema](../apps/agent/contracts/usage_journal.schema.json) validates one JSON Lines entry at a time. A `doc_sync_batch` records the merged `main` SHA and batch date for the daily post-merge run. Optional `base_revision` and `pr_numbers` describe the batch input. `credit_use` and `manual` use the same entry format.

Each entry records identifiers, token counts, estimated USD, optional provider-reported totals, result hash, sensitivity and outcome. A failed entry requires an enumerated failure reason. The journal excludes prompts, excerpts and credentials. Input totals include cached and cache-write input. The optional `usage_scope: single_call` marks totals from a single priced call using the reserved and answering model. The proposal schema has no usage field. Batch dates remain separate metadata. Older journal entries remain valid.

A preflight job with no repository permissions reports only whether each provider key is present. When external calls are enabled and Anthropic's key is present, the key-free reserve job checks both budgets against the current remote journal and pushes reservations for eligible calls. An absent Anthropic key leaves no reservations, and an absent OpenAI key leaves no review reservations. Draft reads the remote ref immediately before each request and checks the matching job ID, input coordinates, inspect digest, model, amount and run attempt. A later attempt cannot use an earlier attempt's reservation. Within the attempt, the draft runner records local use before calling. The document ID, full input hash and stage identify jobs across batch dates. Direct runs use distinct `GITHUB_RUN_ID` and `GITHUB_RUN_ATTEMPT` coordinates with one draft runner per attempt. Draft refuses a reservation that crosses its provider billing-cycle boundary.

Both non-streaming providers allow 600 seconds of read inactivity and 16,000 output tokens. The SDK and transport retries are zero. A reserve covers one HTTP request. Input is estimated as the UTF-8 bytes of the system instructions, payload, and wire schema plus 2,048 tokens of overhead. The reserve prices the maximum of ordinary input and a default-lifetime cache write (five minutes for Claude, 30 minutes for OpenAI) and adds 16,000 output tokens. For Claude models with refusal fallback enabled, it also prices the most expensive permitted fallback hop with another 16,000 output tokens and up to 16,000 extra input tokens from the first hop. Review reserves include the inspected payload, the extra JSON field and up to 128,000 bytes of canonical proposal JSON. Draft checks the actual review request fits the reserve and skips proposals above that limit. Each stage permits up to three new requests, including review of previously drafted proposals. Six 10-minute read windows fit within the 66-minute model step limit. The 80-minute job limit leaves time for setup and the always-run upload. The step timeout provides a wall-clock bound even if individual network phases outlast their nominal read windows.

Publish downloads inspection and draft into separate directories and matches every handoff record against both the independent inspection and the remote reservation before any journal write. Draft and publish use the same pinned rates for uncached input, cache reads, cache writes and output, with any input tier selected from total input. OpenAI reports cache reads and writes inside `input_tokens`; ordinary input is the remainder. Earlier OpenAI journal entries record zero cache-write tokens and price those tokens as ordinary input. Settlement still matches them because the other rates are unchanged. The underestimate is bounded by a quarter of their ordinary input cost. A reconstructable settlement must match the computed amount exactly after converting the Decimal calculation to the journal's JSON float representation. A settlement with missing or zero usage, an unpriced model, a changed answering model or folded Claude fallback calls must cover at least the reservation. Legacy settlements without `usage_scope` also use that floor.

Valid settlements persist before publication gates, including when model output is invalid. The reservation and its later settlement are appended to `journal/<YYYY-MM>.jsonl` on `sync-journal` with the same job ID. Each job counts once at its accepted record's `estimated_usd` amount. When the amount in an already-recorded settlement fails validation, history keeps the reservation active in both budgets. Unsettled reservations count at the reserved amount in the development budget and the applicable provider billing cycle and block repeat requests. The same commit can add validated, hash-matched proposals and reviews under `journal/results/<document SHA-256>-<input SHA-256>.{proposal,review}.json`. The first journal commit is parentless. Identical records and results are no-ops. A conflict or rejected push fails the writing job. The workflow never forces the branch. Usage is bucketed by recorded date in Asia/Seoul, with the batch date as the fallback for older entries.

If the draft runner or handoff is lost, the exact bill or model result may be unavailable while the remote reservation keeps the input charged. A rejected settlement push likewise leaves the reservation charged. A valid handoff can retry settlement while the artifact is available. Unused reservations also remain charged if a prerequisite fails after reservation, such as when a draft produces no proposal for planned review.

## 6. MVP limitation

The offline validator checks the contracts, resolves evidence references, and checks `git` (blob path, line-range bounds and order, and whole-file SHA-256), `storybook`, `endpoint`, `db_table`, `db_view`, `route` and `component_prop` sources against committed snapshots. `npm run check:mdx` enforces frontmatter, allowed MDX syntax and local content links using the build parser and schema. `validate_docs.py` checks the content file set, navigation JSON, proposal schema gates and repository Markdown links and anchors. A successful offline check attests to contract and snapshot consistency. Claim meaning, `document` URLs, `affine` locators and `git` line-range byte hashes (checked against a checkout via `python -m automation.collectors.bundle --check`) still need review or checkout verification. The CLI lists source locators it could not check offline.

Snapshot collection, bundle export, impact analysis, rendering and publication gates run offline. Branch and PR updates were exercised against a local Git remote and simulated GitHub CLI. Synthetic SDK replay covers both remote reservations and append-only settlement locally, including lost runners and rejected settlement pushes. Live scheduling, provider calls and GitHub writes remain unverified.

## 7. Trace catalog

Finding atlas pages open with the diagram below the page title and provenance. The diagram fits the default frame, and the detail view supports reading at full size. Put one short summary per layer, step or ERD group below the diagram, with its pinned evidence inside a native collapsed disclosure. The detailed LikeC4 call paths are on [Finding components](../apps/docs/content/docs/features/finding/components.mdx).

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
