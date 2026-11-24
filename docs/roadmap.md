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
- [x] Catalog node, edge, evidence and sensitivity schemas, source bundle, review verdict and usage journal schemas, validator and pinned offline fixtures ([contracts](contracts.md)). Negative fixtures cover fabricated Story IDs, nonexistent endpoints and tables, unresolved refs, revision mismatches and unsupported verified relationships. Fabricated props are not covered yet (see Deferred).
- [x] MDX component allowlist, frontmatter contract (`status`, `source_revision`, `verified_at`), repository Markdown link and anchor checks, CI on `docs/**`.
- [x] LikeC4 client embed (generated React component, client-only) and Mermaid render spike on two hand-written sample pages. Light/dark and static export verified locally (`output: 'export'`, D4).
- [x] Add the nine Epic §1 portal entries, light/dark evidence and trace tokens, allowlisted SourceRef and revision components, and automatic page provenance.
- [x] Research and recommend a `platform-api` feature for the P1 slice (D7): **Finding**, screen `/flow/findings` with three endpoints, runner-up Task. [Slice research](research/p1-slice-candidates.md)
- [ ] Configure a protected Cloudflare Pages preview with Cloudflare Access email allowlisting before serving internal docs (D4). Waiting on the owner's account setup.
- [x] Choose the least-privilege trigger and check its trust separation offline: a pull-based scheduled workflow in this repository ([ADR-0004](decisions/0004-daily-sync-trigger.md)), with `scripts/check_workflows.py` enforcing triggers, per-job permissions, secrets and action pins on synthetic and real workflows. The live run is P1 (D2).

Exit gate — The local preview and offline checks pass, the diagram spike checks static export, and product claims have reviewable evidence. Protected preview waits on owner setup and access checks.

## P1 — One real feature atlas and daily docs sync

- [ ] Publish a three-level LikeC4 view and trace the Finding feature (`/flow/findings`; `GET /findings`, `GET /findings/:id`, `PATCH /findings/:id`) from FE through API and backend to DB (D7). Verify DB→screen and API→screen routes, source refs and revisions.
- [ ] Verify one sequence diagram, one partial ERD and their evidence links.
- [ ] Choose and document five real Storybook components, verifying props, states and Story IDs.
- [ ] Add feature-level issue, PR and ADR references. The portal already links platform issues and milestones (D5).
- [ ] Export source bundles with Git revision, code, Story IDs, hashes and classification. Run schema checks and resolve pinned refs before the first provider call.
- [ ] Add the pull-based sync workflow of [ADR-0004](decisions/0004-daily-sync-trigger.md) and verify a scheduled and a manual run. Batch merged `main` changes once daily with one rolling Hub docs PR per day (D2). Needs the owner to allow the workflow token to open pull requests.
- [ ] Prove at least one real sync with impact analysis, structured MDX proposals, checks, and automatic creation or update of a linked docs PR. Skip unaffected runs without model cost. Recheck the merged SHA range, refresh the same day's PR on additional merges, suppress duplicate calls and discard superseded proposals.
- [ ] Make the first gated provider call only after the owner adds the two keys as repository secrets and the source checks pass; keep development spend under USD 20 in the usage journal. Implement Claude structured drafting, the usage journal, and independent OpenAI evidence review that reports missing evidence.
- [ ] Implement deterministic JSON-to-MDX rendering with approved components. Require pinned SourceRefs, docs CI/build/link checks, human approval, and protected preview and publication. Verify no unapproved model inputs or direct writes to protected branches.
- [ ] Verify mobile alternative navigation, light/dark readability and diagram detail views.
- [ ] Implement the planned spare-credit recurring job after the first verified doc-sync run (D6). Scheduling and enablement depend on collectors, validators, the usage journal and owner approval.

Exit gate — The verified vertical slice and five component pages are reviewable against pinned evidence, and one daily docs PR passes validation and human review.

## P2 — Expand verified coverage

- [ ] Extend the catalog across major screens, services, APIs and DB objects. Improve direct collectors.
- [ ] Improve diff-driven impact mapping from changed files and symbols to docs and diagrams. Show stale revisions and produce evidence-backed drift reports with a ranked backlog.
- [ ] Normalize DB schema and migration evidence and generate feature onboarding guides. OpenAPI normalization waits for a verified source.
- [ ] Improve feature-to-source navigation, GitHub work links and search.
- [ ] Link real ADRs, runbooks and domain terminology from onboarding paths.
- [ ] Expose model cost and quality, failures, evidence coverage and validation lag in CI reports or a dashboard. Verify quota enforcement.

## P3 — Expand when needed

- [ ] Consider advanced relationship exploration with React Flow and improve DB lineage and runtime tracing across legacy languages or repositories where static evidence is insufficient.
- [ ] Consider approved-doc cross-project search, citation-based Q&A, a pattern gallery with Storybook previews or screenshots, and scenario-based UX recipes.
- [ ] Assess deterministic low-risk doc PR auto-merge only under a separate ADR. The current gate requires human approval.

## Deferred / not implemented

| Item | Reason | Reopen condition |
| --- | --- | --- |
| Official AFFiNE read-only MCP `tools/list` test, connector and meeting/decision-to-ADR proposals | AFFiNE is optional and the core atlas uses Git evidence | An approved collaboration-only source is needed and a workspace-scoped read-only credential is available |
| AFFiNE write experiment, unrestricted writes or two-way sync | Reviewed Git PRs govern publication and source ownership | A separately approved use case requires a scoped write, with verified version and permissions. Two-way sync and unrestricted writes would require a new ownership decision |
| Platform-side trigger (`repository_dispatch` workflow or GitHub App) | Pull meets D2 without a platform change or a cross-repo credential ([ADR-0004](decisions/0004-daily-sync-trigger.md)) | The platform repository becomes private, docs must follow a merge within minutes, or measured schedule ticks prove unreliable |
| Hub-only GitHub App token for the docs PR | The workflow token is enough; branch protection and required checks are unavailable on the current plan | Required status checks or a bot identity are needed |
| GitHub Projects access and board | D5 uses existing issues and milestones without a Hub board | The platform owner demonstrates a need for GitHub Projects |
| OpenAPI/Scalar views and OpenAPI normalization | No OpenAPI file was found in the pinned source | A verified OpenAPI snapshot is available |
| Collecting from repositories other than `analytics-platform` | D8 sets the product source for P0 and P1; other local projects (for example the data loader the platform consumes from) are noted as dependencies only ([sources](sources.md#source-scope)) | The owner widens the scope and approves the data classification of the added repository |
| Offline resolution of Git path and line evidence | The committed snapshots cover Story IDs, endpoint IDs and tables only, so a catalog item whose only evidence is a Git locator cannot be `verified` by the validator | The P1 slice needs handler, service or query edges verified: add a Git tree snapshot (paths, blob hashes, line counts at the pinned SHA) and a resolver |
| API operation snapshot for direct REST routes | `endpoints.json` covers only `menu-query` endpoints; Finding's routes are Fastify registrations, so the endpoint snapshot cannot back its API operation nodes. The Postgres view `core.entity_links_app` is created in a migration and is absent from the table snapshot | The Finding slice starts: add a route snapshot (method + path from the route files at the pinned SHA) and include views in the DB snapshot |
| SQL-template extractor for repository queries | Trace one feature by hand using curated catalog edges backed by line-range evidence. An extractor is unproven work | A second feature is traced or the daily sync shows that hand-maintained query edges go stale |
| Fabricated component prop detection | No props snapshot exists; Storybook 10.6.7 publishes no component manifest | The five-component P1 pilot extracts props from SDK TypeScript at a pinned SHA |
| Diagram syntax checks in CI | `likec4 validate --no-layout --json --max-warnings 0` works offline, but `mermaid.parse` fails in plain Node (it needs a DOM-backed sanitizer), so only LikeC4 could be gated today; the build already fails on an invalid LikeC4 model | Real (non-sample) diagrams are added: gate LikeC4 with the validate command and add a tested Mermaid parsing environment |
| Diagram payload size | Measured on the spike: the LikeC4 page loads about 2.6 MB of extra JS (726 kB gzip) and the Mermaid page about 2.4 MB (687 kB gzip), only on pages that use them | A page-weight target is set, or pilot load times on real pages are too slow |
| Vector DB or RAG | Static evidence and direct collection come first | A measured retrieval gap remains after improving search |
| Separate worker/API, queue, DB, multi-agent orchestration, event bus or always-on scheduler | Scheduled Actions are the initial design | A verified P1 run and sustained workload show Actions are insufficient |
| Unattended publishing | Approval is the current publication gate | A separate ADR approves narrowly scoped deterministic changes |
| Duplicating components, replacing Storybook or replatforming the frontend | The platform owns executable behavior and stories | The owning team changes that boundary in a separate decision |

## Owner decisions

See [ADR-0003](decisions/0003-visual-developer-atlas-scope.md).

## Backlog issue templates (after P0 validates)

1. Storybook inventory and source classifier.
2. Fumadocs preview build/lockfile and auth gateway.
3. One verified document generation workflow.
4. Negative test for false claims and leaking source.
