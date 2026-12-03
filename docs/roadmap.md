# Build Plan / Backlog (Draft v0.3)

Priority is measured by verified documentation quality.

## P0 — Foundation and spikes

- [x] Bootstrap the private `knowledge-hub` repository.
- [x] Define initial ownership, architecture, provenance and access boundaries.
- [x] Create a small Fumadocs docs portal source scaffold.
- [x] Commit the initial JSON proposal contract and lightweight offline tests.
- [x] Run `npm install` in `apps/docs`, commit a lockfile and confirm `npm run build` (Next 16.4.6, Fumadocs 16.19.7, CI `docs-build` job).
- [x] Inventory the existing Storybook version, sources, IDs and component coverage. [Source inventory](sources.md)
- [x] Decide the source for work tracking (D5). The Hub links platform issues and milestones. The platform keeps its existing operation.
- [x] Decide external-model source classification (D3). Committed platform content is `public`. In-house menus and company data stay excluded. The owner allowed calls only for allowlisted sources classified `public` on 2026-11-25. No key is configured.
- [x] ADR-0003 and v0.3 design alignment. Record the pinned platform, Storybook, API and DB evidence, including the missing OpenAPI source.
- [x] Catalog node, edge, evidence and sensitivity schemas, source bundle, review verdict and usage journal schemas, validator and pinned offline fixtures ([contracts](contracts.md)). Negative fixtures cover fabricated Story IDs and component props, nonexistent endpoints and tables, unresolved refs, revision mismatches and unsupported verified relationships.
- [x] MDX component allowlist, frontmatter contract (`status`, `source_revision`, `verified_at`, `feature_bundle`), repository Markdown link and anchor checks, CI on `docs/**`.
- [x] LikeC4 client embed (generated React component, client-only) and Mermaid render spike on two hand-written sample pages. Light/dark and static export verified locally (`output: 'export'`, D4).
- [x] Add the nine Epic §1 portal entries, light/dark evidence and trace tokens, allowlisted SourceRef and revision components, and automatic page provenance.
- [x] Research and recommend a `platform-api` feature for the P1 slice (D7): **Finding**, screen `/flow/findings` with three endpoints, runner-up Task. [Slice research](research/p1-slice-candidates.md)
- [ ] Serve the static export from the owner's in-house host and verify its access control before serving internal docs (D4, 2026-12-02; replaces the Cloudflare Pages + Access plan). Waiting on the owner's host setup.
- [x] Choose the least-privilege trigger and check its trust separation offline: a pull-based scheduled workflow in this repository ([ADR-0004](decisions/0004-daily-sync-trigger.md)), with `scripts/check_workflows.py` enforcing triggers, per-job permissions, secrets and action pins on synthetic and real workflows. The live run is P1 (D2).

Exit gate — The local preview and offline checks pass, the diagram spike checks static export, and product claims have reviewable evidence. Protected preview waits on owner setup and access checks.

## P1 — One real feature atlas and daily docs sync

- [x] Add the three-level LikeC4 model and Finding atlas with both PATCH branches, DB-to-screen and API-to-screen lookups, and bundled refs (D7).
- [x] Verify the Finding status-change sequence, partial Drizzle ERD and their evidence links with offline gates.
- [x] Choose and document five real Storybook components, verifying props, states and Story IDs. *(`DetailDrawer`, `ObjectRow`, `DetailPanelSectionNav`, `Callout`, and `PermissionBlockedPanel` documented in Korean under `platform-foundation/design-system/components/` using build-time `PropsTable` and `StoryList` from pinned AST `component-props.json` and `storybook-index.json` snapshots, backed by `atlas/bundles/components-pages.json`.)*
- [x] Link Finding issues, PRs, ADRs and its API contract, and list the platform milestones supplied for 2026-11-25 (D5).
- [x] Export the pinned Finding bundle with classified and hashed Git ranges, routes, DB objects and the Storybook locator, with offline resolution.
- [x] Wire schema and pinned-reference checks into the sync job before its first provider call.
- [x] Implement the pull-based workflow of [ADR-0004](decisions/0004-daily-sync-trigger.md). Inspect merged ranges, skip unaffected batches, hold on missing evidence, re-pin changed evidence and publish the proposed tree behind the gates. Exercise same-day refresh, duplicate detection and superseded PR handling locally.
- [x] Verify a live scheduled run and a manual run on the default branch, including one linked docs PR (D2). *(Scheduled run 46490333879 ran live and held on missing evidence, fixed by #103. Manual run 46498316470 opened docs PR #106 at platform `ebc6c01`, merged after CI. Pages the sync demoted were re-verified in #110, #111 and #112.)*
- [x] Build Claude structured drafting, the usage journal and independent OpenAI evidence review with missing evidence reporting. Exercise the path with synthetic SDK fixtures.
- [x] Make the first gated live provider call after the owner configures provider secrets and enablement. Verify reported usage and estimated spend against provider billing and replace synthetic captures with reviewed, sanitized live fixtures. Development remains capped at USD 20. *(Live since scheduled run 45661101191 (2026-11-25 UTC). The `sync-journal` branch holds 71 succeeded calls from 12 runs through manual run 46566750261: USD 11.88 estimated, at most USD 12.45 with OpenAI cache writes priced at 1.25× input. Reviewed live fixtures sit beside the synthetic ones. Owner check 2026-12-01: the two billing consoles show about USD 13 combined for the past week, with no per-day or per-provider split. That window covers all 12 runs. The journal is below billing by about USD 0.55 to 1.1. That fits the cache-write under-pricing fixed in #115, plus any use of the keys outside the sync, which is not measured. This check is approximate. Per-provider reconciliation would reopen it if a gap above 10 % appears.)*
- [x] Implement deterministic JSON-to-MDX rendering with allowlisted components, escaped text, pinned evidence and MDX checks.
- [x] Validate the provider-drafted proposal and independent verdicts end to end with fixture replay and local dry-run publication.
- [ ] Verify protected preview and human-approved publication with a live provider-drafted proposal.
- [x] Verify mobile alternative navigation, light/dark readability and diagram detail views. Checked in a browser at 390 px and 1440 px in both themes on the Finding, atlas, flow, ERD, component, token and project pages; evidence tables become row cards on phones, diagrams show an overview with a full-size view, and the mobile sidebar reaches every section.
- [x] Fit large diagrams in the default frame and retain a full-size detail view. The Finding sequence and partial ERD fit the frame width up to their native size, and tall diagrams scroll with the page. The detailed LikeC4 views on the platform atlas have a fitted overview and zoom controls.
- [x] Build the spare-credit evidence audit and rolling audit PR (D6). Ships disabled. Owner trial 2026-12-06 to 2026-12-27 with the development cap raised to USD 100; evaluated in [#147](https://github.com/hjung3113/knowledge-hub/issues/147).

Exit gate — The verified vertical slice and five component pages are reviewable against pinned evidence, and one daily docs PR passes validation and human review.

## P2 — Expand verified coverage

- [ ] Extend the catalog across major screens, services, APIs and DB objects. Improve direct collectors.
- [ ] Improve diff-driven impact mapping from changed files and symbols to docs and diagrams. Show stale revisions and produce evidence-backed drift reports with a ranked backlog.
- [ ] Normalize DB schema and migration evidence and generate feature onboarding guides. OpenAPI normalization waits for a verified source.
- [ ] Improve feature-to-source navigation, GitHub work links and search.
- [ ] Link real ADRs, runbooks and domain terminology from onboarding paths.
- [ ] Learning handbook ("배우기" section): pilot chapters 2, 4, 8–9 with the practice check, then the rest of Part 1, troubleshooting, the menu track and role pages, and the one-page capability summary. [Design](handbook.md) · [ADR-0005](decisions/0005-learning-handbook.md)
- [ ] Expose model cost and quality, failures, evidence coverage and validation lag in CI reports or a dashboard. Verify quota enforcement.

## P3 — Expand when needed

- [ ] Consider advanced relationship exploration with React Flow and improve DB lineage and runtime tracing across legacy languages or repositories where static evidence is insufficient.
- [ ] Consider approved-doc cross-project search, citation-based Q&A, a pattern gallery with Storybook previews or screenshots, and scenario-based UX recipes.
- [ ] Assess deterministic low-risk doc PR auto-merge only under a separate ADR. The current gate requires human approval.

## Deferred / not implemented

| Item | Reason | Reopen condition |
| --- | --- | --- |
| Deterministic drift and stale-doc reports | Later P2 work | After the first enabled audit run |
| Catalog coverage gaps | Later P2 work | After the first enabled audit run |
| Official AFFiNE read-only MCP `tools/list` test, connector and meeting/decision-to-ADR proposals | AFFiNE is optional and the core atlas uses Git evidence | An approved collaboration-only source is needed and a workspace-scoped read-only credential is available |
| AFFiNE write experiment, unrestricted writes or two-way sync | Reviewed Git PRs govern publication and source ownership | A separately approved use case requires a scoped write, with verified version and permissions. Two-way sync and unrestricted writes would require a new ownership decision |
| Platform-side trigger (`repository_dispatch` workflow or GitHub App) | Pull meets D2 without a platform change or a cross-repo credential ([ADR-0004](decisions/0004-daily-sync-trigger.md)) | The platform repository becomes private, docs must follow a merge within minutes, or measured schedule ticks prove unreliable |
| Hub-only GitHub App token for the docs PR | The workflow token is enough; branch protection and required checks are unavailable on the current plan | Required status checks or a bot identity are needed |
| GitHub Projects access and board | D5 uses existing issues and milestones without a Hub board | The platform owner demonstrates a need for GitHub Projects |
| OpenAPI/Scalar views and OpenAPI normalization | No OpenAPI file was found in the pinned source | A verified OpenAPI snapshot is available |
| Collecting from repositories other than `analytics-platform` | D8 sets the product source for P0 and P1; other local projects (for example the data loader the platform consumes from) are noted as dependencies only ([sources](sources.md#source-scope)) | The owner widens the scope and approves the data classification of the added repository |
| SQL-template extractor for repository queries | Trace one feature by hand using curated catalog edges backed by line-range evidence. An extractor is unproven work | A second feature is traced or the daily sync shows that hand-maintained query edges go stale |
| Screen-reader pass on the atlas pages | The readability review checked layout, contrast and keyboard paths in a browser, not assistive technology | Before the portal is opened to colleagues (D4), or on the first accessibility report |
| Diagram payload size | Measured on the spike: the LikeC4 page loads about 2.6 MB of extra JS (726 kB gzip) and the Mermaid page about 2.4 MB (687 kB gzip), only on pages that use them | A page-weight target is set, or pilot load times on real pages are too slow |
| Vector DB or RAG | Static evidence and direct collection come first | A measured retrieval gap remains after improving search |
| Separate worker/API, queue, DB, multi-agent orchestration, event bus or always-on scheduler | Scheduled Actions are the initial design | A verified P1 run and sustained workload show Actions are insufficient |
| Automatic release of unused sync-journal reservations | An interrupted attempt can leave the send state unknown. The remote reserve remains charged until a valid settlement arrives | Reopen when trusted pre-call proof of no request can be recorded durably and retry semantics can preserve both budget caps |
| Automatic handling of a missing source | Sync holds and identifies the citation for manual re-pin | Repeated missing evidence warrants a deterministic replacement rule with testable identity |
| Daily sync re-pin of Git subranges without an exact spec locator | The page gate accepts subranges, and sync maps exact spec locators | A sync-managed feature needs subranges without individual spec entries |
| Re-verifying Story IDs at head | The deployed index has no revision. Sync carries forward the observed deployment index. | Storybook supplies a revision-bound index that inspection can verify for the selected head |
| Patching curated page prose | Sync re-pins evidence and adds a change summary. A human reconciles the prose during review. | A reviewed structured proposal flow can validate and attribute prose changes |
| Unattended publishing | Approval is the current publication gate | A separate ADR approves narrowly scoped deterministic changes |
| Duplicating components, replacing Storybook or replatforming the frontend | The platform owns executable behavior and stories | The owning team changes that boundary in a separate decision |
| Mixed unresolved `&&` / OR does not mark writes on the skipped side (`_db_routes.mjs` binary) | The proven alternatives still select the side; the gap can only drop a row, and `if` has the same gap. Round-1 review finding 5, not changed in kh-54 | Reopen when a new row depends on a mixed unresolved `&&` or OR |
| OpenAI 12-hour cache writes | Priced at the 30-minute rate in reservation and settlement. The review request never asks for 12-hour retention, and the first capture shows none | A captured OpenAI response (`record_provider_fixtures`) reports `ttl_12h_tokens` above zero |
| Disabling OpenAI prompt caching for review requests | Every review pays the 25% cache-write premium, and no journaled OpenAI call has read from the cache. The saving is unmeasured; estimated at about USD 0.05 per run | Billing reconciliation confirms the premium, or review volume grows |
| `filter` on an unresolved test returns runtime data without an unresolved-branch limit | Ablation changed 0 catalog rows. Round-1 review finding 6, not changed in kh-54 | Reopen when a new row depends on an unresolved `filter` test |

## Owner decisions

See [ADR-0003](decisions/0003-visual-developer-atlas-scope.md).

## Backlog issue templates (after P0 validates)

1. Storybook inventory and source classifier.
2. Fumadocs preview build/lockfile and auth gateway.
3. One verified document generation workflow.
4. Negative test for false claims and leaking source.
