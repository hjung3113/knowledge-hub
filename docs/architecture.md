# Architecture — Visual Developer Atlas

Status: **Draft v0.3** · Updated: 2026-11-25 · Audience: implementers.

## 1. Objective

A new developer should be able to understand the platform without a verbal walkthrough and follow a feature visually from frontend to API, backend logic and SQL/DB, then find its tests, operational guidance and design decisions. Merged product changes should drive validated, linked documentation PRs through the daily sync (D2). [ADR-0003](decisions/0003-visual-developer-atlas-scope.md) records the accepted scope and decisions.

## 2. System boundaries

| System | Owns | Hub use |
| --- | --- | --- |
| `hjung3113/analytics-platform` (D8) | Product code, tests, Storybook and Korean platform docs, including contracts, ADRs and guides (D1) | Verify against immutable evidence and publish or link platform docs pinned by SHA |
| GitHub Issues and Milestones (D5) | Product work and its current status. GitHub Projects is optional if needed | Link to issues and milestones. The Hub has no board and the platform keeps its existing `.planning` and `board.py` operation |
| Knowledge Hub (D1) | Official atlas MDX, C4 models, trace catalog, flows, ERDs and onboarding guidance | Review and publish via Git. Public repositories receive only approved one-way mirrors or summaries |
| AFFiNE (optional) | Collaboration notes and whiteboards. Platform document snapshots are copies | Use Git for the original documents. Consider read-only access to approved discussion evidence if a need arises |
| Documentation automation | Evidence collection, proposals, validation and a separate usage journal | Propose changes on a docs PR for human review |

Use code, tests, schema and Storybook for executable behavior, and accepted platform ADRs and contracts for design intent. Cite Git originals at a SHA. Label inference and surface unresolved contradictions during review. [Source inventory](sources.md)

## 3. Target data flow

The Hub's scheduled workflow pulls the platform's public `main` twice daily. Both ticks use the date in Asia/Seoul, with one rolling docs PR for that date. The base comes from the committed snapshots, and a manual head must already be on the platform's merged history. [ADR-0004](decisions/0004-daily-sync-trigger.md)

~~~mermaid
flowchart TD
    MAIN["Platform main and committed snapshots"] --> INSPECT["Inspect cited evidence at the merged head"]
    INSPECT -->|All cited bytes or entries unchanged| SKIP["Skip and report"]
    INSPECT -->|Missing citation| HOLD["Hold and report citations for manual re-pin"]
    INSPECT -->|Changed citation| REPIN["Re-pin evidence and render a Korean change summary"]
    REPIN --> RESERVE["Check eligibility and reserve usage on sync-journal"]
    RESERVE --> DRAFT["Confirm inspected evidence and remote reservations, then draft and review"]
    DRAFT --> JOURNAL["Validate the handoff and append usage settlements"]
    JOURNAL --> GATES["Render model JSON and validate contracts, docs, workflows, tests and static build"]
    SKIP --> RECONCILE["Close superseded proposals"]
    HOLD --> RECONCILE
    GATES -->|Pass| PR["Create or update the daily docs PR"]
    GATES -->|Fail| FAIL["Keep the journal and stop before docs push"]
    PR --> REVIEW["Human review and merge"]
~~~

On publish, inspection regenerates the Git-derived snapshots, exports bundles at head, and re-pins catalog items and MDX SourceRefs. Changed citations mark catalog evidence unknown and move affected pages to draft. The sync log records what changed and which commits touched the cited paths. A maintainer reviews the curated prose against the new evidence.

The publication job uses source SHAs to reconcile open PRs from this repository's daily sync branches to the default branch. It validates any proposed tree and applies it to the day's branch. A matching branch tip needs no new commit. A skip, a hold, or a projected tree equal to Hub default closes proposals at the same platform SHA or an ancestor and keeps their branches. The publisher compares the live Hub default-branch head with the inspected Hub SHA before closing a proposal. The workflow still needs a live schedule and manual run after merging to the default branch.

## 4. Design choices

- Host one Fumadocs portal. Render LikeC4 inside it at build time or on the client, and integrate Mermaid, ERDs and API views in the portal. Use the existing Storybook build for verified links or previews. A separate visualization server is out of scope.
- Store the catalog as JSON in Git and build a static index as needed. Graph and vector databases are out of scope for the initial design.
- Use shared tokens and allowlisted MDX components. Render structured proposals deterministically. Human approval and a merged docs PR are the only publication path.
- Deploy a static export to Cloudflare Pages behind Cloudflare Access with an email allowlist (D4). The owner sets up the account, and the diagram spike checks static export. The design assumes no search endpoint or server-side auth in the portal.
- Keep OpenAPI/Scalar rendering contingent on a verified OpenAPI source. The pinned source snapshot currently supplies the platform endpoint catalog.

## 5. Page and navigation model

| Entry point | Current route | Current and planned content |
| --- | --- | --- |
| Overview | `/docs` | Section map, work links and evidence legend |
| System Atlas | `/docs/system-atlas` | Architecture overview at `/docs/system-atlas/architecture` and three LikeC4 views at `/docs/system-atlas/platform`. Deployment view is planned |
| Features & Screens | `/docs/features` | Finding forward and reverse traces, Storybook evidence and work links at `/docs/features/finding` |
| Data & APIs | `/docs/data-apis` | Pinned sources and a partial Finding ERD at `/docs/data-apis/finding-erd` |
| Flows & UML | `/docs/flows` | Finding status-change sequence and numbered evidence at `/docs/flows/finding-status-change`. State and activity diagrams are planned |
| Design System | `/docs/design-system` | Live legend at `/docs/design-system/tokens`, reference index at `/docs/design-system/components`, and authoring and UX guidance. Verified component references, charts, layouts and patterns are planned |
| Developer Guide | `/docs/developer-guide` | Onboarding at `/docs/developer-guide/getting-started`. Setup, extension, tests, deployment and domain terms are planned |
| Decisions & Operations | `/docs/decisions-operations` | Scope link. ADR, runbook, recovery and release links are planned |
| Projects | `/docs/projects` | Direct platform issue and milestone links. Finding links to issues, PRs, ADRs and its API contract (D5) |

The diagram samples retain their `/docs/atlas-samples/` routes and sample status. Every page shows its status from frontmatter, with source revision metadata when available. Evidence and trace layer chips pair colors with labels and shapes. Search stays disabled for the static export (D4). Each platform diagram has a static element list with pinned references for mobile and no-JavaScript use.

## 6. Trace Catalog

The Feature Traceability Catalog indexes evidence-backed nodes and relationships. Its schema is [`trace_catalog.schema.json`](../apps/agent/contracts/trace_catalog.schema.json), described in [contracts](contracts.md). The offline validator checks structure, ref resolution and revisions, and accepts `verified` only with evidence that resolves against a committed snapshot (`git` paths/line ranges/whole-file hashes, `route`, `db_view`, `storybook`, `endpoint` and `db_table`).

- Nodes cover systems, services, modules, features, screens/routes, components/stories, API operations, handlers/use cases, DB schemas/tables/views/columns/stored procedures, domain concepts, flows, tests, ADRs, runbooks, documents and issues/PRs/releases.
- Edges include `contains`, `implements`, `renders`, `calls`, `reads`, `writes`, `depends_on`, `produces`, `consumes`, `documented_by`, `tested_by`, `decided_by`, `tracked_by` and `changed_by`.
- Each node and edge needs a stable ID, kind and description, owning repository or party, evidence refs, source revision or hash, sensitivity, `verified_at` for the verification timestamp, and status: `verified`, `inferred`, `unknown` or `blocked`. A verified relationship requires supporting evidence.
- Dynamic SQL, dynamically registered routes, reflection and inaccessible processes may leave untraced segments. Record partial coverage at the gap. Full traces are limited to evidence-backed `platform-api` paths.
- The P1 slice (D7) links feature screen → component → API → handler/service → SQL/DB and supports reverse lookup from an API or DB object to the calling screen. Show source revision, supporting tests, decisions and operating context beside the trace.

## 7. Source provenance

- Git evidence uses repository, commit SHA and file path, with a line range when relevant.
- Storybook uses repository, commit SHA, Story ID and manifest revision. The daily sync carries forward the deployed index and records its observed deployment revision separately from the batch revision. It does not re-verify Story IDs.
- API and DB objects use a stable object ID and verified source snapshot. Issue, PR and ADR references use canonical locators. Optional AFFiNE evidence uses a workspace, document locator and revision when available.
- Generated content carries the document ID, source revision, evidence refs and unknowns. Record provider usage separately in the usage journal.
- Validate locators and claims before publication. Evidence gaps stay visible as explicit unknowns or block publication when required by the gate. [Contracts and evidence rules](contracts.md)

## 8. Trust and deployment boundaries

- Inspect only allowlisted repositories and require the supplied SHA to be reachable from the fetched platform `origin/main`. The publisher receives the inspection and a separate commit-only graph for reconciliation.
- Run trusted base-branch tooling and parse source snapshots as untrusted data. Never execute untrusted PR scripts, builds or dependencies in a privileged workflow. Unauthorized fork events cannot invoke model or write credentials.
- Use short-lived, least-privilege credentials. `inspect` reads merged platform Git as data. `key-check` reports only whether keys are configured. `reserve` holds no provider keys and writes reservations before any request. `draft` holds provider keys and Hub read access and confirms the inspected evidence and each remote reservation. `publish` holds Hub branch and PR write access and settles valid usage before documentation gates. [Workflow policy gate](../scripts/check_workflows.py) · [ADR-0004](decisions/0004-daily-sync-trigger.md)
- Validate settlement amounts against pinned prices using reconstructable per-call usage. A settlement without reconstructable usage must cover at least the reservation. Journal history retains the reservation when a settlement amount fails validation. [Usage journal contract](contracts.md#5-usage-journal)
- External calls are off by default. When enabled, the draft job may transmit only allowlisted evidence classified `public`. Committed platform content is `public` (D3). In-house menus and company data outside Git remain excluded. The first live provider call remains pending.
- Gate docs PRs on schema, evidence, diagrams, allowlisted MDX, links, build and leak checks. Keep internal metadata out of public issues and mirrors. Verify Cloudflare Access before serving internal material (D4).

## 9. Spare-credit recurring job

**Planned (D6). Implementation and enablement are pending.**

- After the first verified doc-sync run, use scheduled GitHub Actions for bounded evidence reviews against the current SHA, drift or stale reports, and catalog coverage gaps. Submit changes as proposals through the same docs PR checks and human approval. No always-on service is needed.
- Restrict input to allowlisted sources classified `public` (D3). Require working collectors, validators, a usage journal and `EXTERNAL_LLM_ENABLED=true`.
- Credits renew on each billing date and expire. Read per-cycle limits from `MONTHLY_ANTHROPIC_BUDGET_USD` (200) and `MONTHLY_OPENAI_BUDGET_USD` (100). Use the daily sync journal on `sync-journal` as the record of spend across doc-sync and future scheduled runs. Calendar months are the default while provider billing dates remain unverified. Stop before a call would exceed the provider's remaining budget and bound retries. Record provider, model, tokens, estimated cost, result and failure reason without sensitive source content.
- The billing dates and API visibility of unused credit are unverified.

## 10. Acceptance sequence

| Phase | Target |
| --- | --- |
| P0 | Verify the scaffold and source inventory. Align scope, implement offline contracts and MDX gates, test LikeC4/Mermaid and static export, and research the P1 feature. Protected preview awaits owner setup (D4) |
| P1 | Verify one feature trace with reverse links, a sequence, partial ERD and five real Storybook examples. Add the pull-based daily sync and prove a daily docs PR from merged SHAs under CI and human review (D2, D7) |
| P2 | Expand catalog and collection, improve impact and drift reporting, and connect onboarding, runbooks, evidence search and usage reporting |
| P3 | Consider advanced views, broader tracing and optional integrations when evidence of need exists |

See the [roadmap](roadmap.md) for phase gates and deferred work.
