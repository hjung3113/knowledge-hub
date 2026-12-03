# ADR-0003: Visual Developer Atlas v0.3 scope and owner decisions D1–D8

Status: Accepted (scope and owner decisions D1–D8, 2026-11-25; P1-start decisions on D2, D3, D4 and D6 added the same day; D4 hosting changed 2026-12-02) · Date: 2026-11-25

## Context

Epic [#2](https://github.com/hjung3113/knowledge-hub/issues/2) (body updated 2026-11-24T15:13Z) turns the v0.2 plan
(Fumadocs shell + Storybook links + evidence-based AI drafting) into a **Visual Developer Atlas**. Success criterion: a
new developer understands the platform structure without a verbal walkthrough and can follow one feature visually
from FE → API → BE → SQL/DB → operational and design rationale. Documentation updates for merged product changes
arrive as validated, linked docs PRs.

The current Epic body incorporates the owner decisions recorded on 2026-11-25 in
[Epic #2 comment 7135514829](https://github.com/hjung3113/knowledge-hub/issues/2#issuecomment-7135514829).
The decisions the owner gave at the start of P1 are recorded in
[Epic #2 comment 7139041987](https://github.com/hjung3113/knowledge-hub/issues/2#issuecomment-7139041987) and in
[P1-start decisions](#p1-start-decisions-2026-11-25) below.

## Decision

Adopt the v0.3 scope below and accept D1–D8. This ADR extends [ADR-0002](0002-p0-scope.md).

## Scope relative to ADR-0002

**Kept:** a small P0; verification against real evidence (repo + SHA + path, Story ID + manifest); staged expansion;
no provider call before a source allowlist and classification exist; a human-approved PR is the only publication
transition. [ADR-0001](0001-source-of-truth.md)'s ownership split stays, except that AFFiNE is no longer a required
source (optional, read-only connector if ever needed).

**Added:**

- One hosted Fumadocs portal with the Epic §1 information architecture (Overview, System Atlas, Features & Screens,
  Data & APIs, Flows & UML, Design System, Developer Guide, Decisions & Operations, Projects, Search).
- LikeC4, Mermaid, ERD and API views rendered inside the portal; no separate visualization server.
- The Feature Traceability Catalog of Epic §3: evidence-backed nodes and edges kept as JSON in Git.
- PR-based documentation sync with the daily cadence (D2) and trust separation of Epic §4.
- GitHub Issues and Milestones as the Hub's project-management links, with GitHub Projects available if needed (D5). AFFiNE is optional.

**Rejected (Epic §9):** a separate PM server (Jira/Plane/Nextcloud); a GitHub Wiki as a second official source;
mandatory AFFiNE or unverified two-way sync; rebuilding Storybook or moving the platform to Next.js; checking out
untrusted PRs in privileged workflows; sending unapproved private sources to external APIs; graph DB, vector DB,
agent server/queue or multi-agent infrastructure up front; unverified bulk generation and unattended publishing.

## Verified platform facts

Verification snapshot from 2026-11-24/25 for `hjung3113/analytics-platform` at
`5f443aeff4ab5bba800ba19374b51366f81b370d` and the deployed Storybook. The full inventory is in [sources.md](../sources.md).

| Area | Fact |
| --- | --- |
| Storybook | 10.6.7, with no MCP or component manifest. The [Story ID index](https://hjung3113.github.io/analytics-platform/storybook/index.json) was v5 with 424 entries. The latest GitHub Pages deployment at fetch time used the SHA above. See the [Storybook inventory](../sources.md#analytics-platform). |
| API catalog | `packages/sdk/contract-schemas/endpoints.json` contains 136 endpoint entries. It describes `POST /api/v1/menu-query` endpoints. At the pinned SHA, 95 IDs statically matched MenuDispatch declarations in `platform-api` and 41 had no static match. A non-match leaves the serving implementation undetermined from the public tree alone. The direct REST routes of `platform-api` features (Finding, Task, VOC, survey, permissions and others) are declared in Fastify route files and shared Zod schemas, not in this file ([slice research](../research/p1-slice-candidates.md) §2.1). Transport contracts are sourced in Zod. **No OpenAPI file was found** at this SHA, so OpenAPI/Scalar views are pending. |
| DB | `apps/platform-api` uses Fastify and Drizzle. `apps/platform-api/migrations` has 142 top-level entries (141 SQL files and the `meta` directory). Under `apps/platform-api/src/db/schema` there are 158 table declarations and 18 `pgSchema` declarations naming 17 distinct Postgres schemas (`survey` is declared twice). See the [platform database guide](https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/docs/04-database-and-migrations.md). |
| Analytics server | Platform ADR-0095 decides that a FastAPI analytics server's skeleton, synthetic handlers and conformance checks belong in the public repository and that real handlers are owned in-house; the ADR itself records no implementation. At the pinned SHA no FastAPI or Python app exists in the tree (`apps/` holds only `platform-api`, `platform-e2e` and `platform-web`). Real handlers and real menus are built in-house outside the repo. Full FE→API→BE→DB tracing is possible only for `platform-api` features such as VOC, survey, Task, Finding and permissions. Record any path through the analytics server as partial coverage with untraced segments. See [platform ADR-0095](https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/docs/adr/0095-dual-backend-fastify-core-fastapi-analytics.md). |
| Written docs | The platform owns the Korean contracts, ADRs, guides, user manual, `GLOSSARY.md` and `DESIGN.md`. See the [document inventory](../sources.md#analytics-platform-documents). |
| Change volume | About 1,200 PRs merge per month in the platform repo (owner figure, 2026-11-24); this bears on D2 and D6 |

## Owner decisions

All answered 2026-11-25 in the comment linked above. The comment records D1 inside its D8 row.

| ID | Topic | Decision | Status |
| --- | --- | --- | --- |
| D1 | Source of truth | Platform docs stay sourced in the platform repo; Hub owns atlas artifacts + onboarding and publishes/links platform docs pinned by SHA | Accepted |
| D2 | Sync cadence | One daily batch after merges to `main`, one rolling docs PR per day; least-privilege trigger, pull-based ([ADR-0004](0004-daily-sync-trigger.md)) | Accepted |
| D3 | External-LLM classification | Committed content of `analytics-platform` is `public`; in-house menus and company data excluded; calls may be enabled for those sources | Accepted |
| D4 | Hosting and auth | Static export on an in-house server run by the owner (was Cloudflare Pages + Access until 2026-12-02) | Accepted; setup by the owner |
| D5 | Board | No Hub board; link GitHub issues and milestones | Accepted |
| D6 | API credit | Anthropic USD 200 + OpenAI USD 100 per billing cycle, use-or-lose; spare-credit evidence audit built and disabled | Accepted |
| D7 | P1 vertical slice | The `platform-api` feature recommended by the slice research: **Finding** | Accepted |
| D8 | Product repository | `hjung3113/analytics-platform` | Accepted |

### D8 — product repository

The product repository for P0 evidence and P1 sync is `hjung3113/analytics-platform`.

### D1 — source of truth

The options were to centralize written docs in Hub MDX or retain their existing platform source. The owner chose
the latter (Epic principle 3 and the boundary table). Platform contracts, ADRs and guides stay in the platform
repository. In P0 and P1 the Hub owns C4 models, the trace catalog, flows, ERDs and onboarding guidance. It publishes
or links SHA-pinned copies of platform docs. Public repositories receive only approved one-way mirrors or summaries.
GitHub Wiki is excluded as a second source.

### D2 — sync cadence

The options were a run per source PR or a post-merge batch. At about 1,200 merged PRs per month, the owner chose
**one daily batch after merges to `main`** and one rolling docs PR per day. In Epic §4's flowchart, the trigger
represents the previous day's merge range. Its trust rules still apply, including separate read-only inspection and
trusted generation, GitHub API revalidation of the allowlist and revision, and short-lived least-privilege tokens.
P0 adds nothing to the platform repository. At the start of P1 the owner allowed a platform-side trigger and asked
for the least-privilege design; [ADR-0004](0004-daily-sync-trigger.md) compares the options and chooses a pull-based
scheduled workflow in the Hub, so nothing is added to the platform repository in P1 either.

### D3 — external-LLM classification

The options were to classify committed content as `public` or leave it `unknown` and default-denied. The owner
classified committed `analytics-platform` content as `public`. In-house menus and company data outside the repo
remain excluded and default-denied under [contracts](../contracts.md) §1. P0 has no provider calls. At the start
of P1 the owner allowed `EXTERNAL_LLM_ENABLED=true` for allowlisted sources classified `public`; every call still
passes the per-bundle allowlist and classification gate first.

### D4 — hosting and auth

The owner considered Tailscale for owner-only access and first chose Cloudflare Pages static deployment with
Cloudflare Access. On 2026-12-02 the owner replaced it: **the owner hosts the static export on an in-house server**,
and Cloudflare is not used. Access control is the host's, outside the portal; it must be verified before internal
docs are served. The P0 diagram-spike PR checks static export for publication. The browser searches a build-time
index served as a static file. The portal has no search server or application-side server auth.

### D5 — board

The options were a GitHub Projects board or links to existing work. Under Epic principle 2, the Hub links GitHub
issues and milestones and leaves the platform's `.planning` and `board.py` operation in place. P0 records the choice
and drops the Projects access check. P1 adds the links. GitHub Projects is added only if a need arises.

### D6 — API credit

The options were to retain the v0.2 soft budgets (USD 90 OpenAI and USD 180 Anthropic) or match the available
credit. The owner set per-cycle budgets of **Anthropic USD 200 and OpenAI USD 100**. Credits renew on each billing
date and expire. The spare-credit job ships disabled. Live audits require the first verified doc-sync run,
`SPARE_CREDIT_ENABLED=true`, `EXTERNAL_LLM_ENABLED=true`, both provider keys and allowlisted public evidence.
Each run defaults to two documents and USD 15. It protects daily sync capacity with budget holdbacks and uses the
shared usage journal. A human reviews and merges the audit PR. The billing dates and API visibility of unused credit
are unverified. [Spare-credit recurring job](../architecture.md#9-spare-credit-recurring-job)

Owner decision 2026-12-03: raise the all-time `DEV_SPEND_CAP_USD` from USD 50 to **USD 100** (workflow fallback USD 20)
and run the audit as a four-week trial (Sundays 2026-12-06 to 2026-12-27). At USD 50 the first dry-run plan was refused:
all-time spend USD 14.17 + run reservation USD 8.69 + worst-case daily-sync holdback USD 30.80. The monthly provider
caps still apply. The trial is evaluated in [#147](https://github.com/hjung3113/knowledge-hub/issues/147) (findings per
doc, false positives, review time, settled spend), which decides whether to keep, shrink or disable the job.

### P1-start decisions (2026-11-25)

Given by the owner to the P1 coordinator and recorded in
[Epic #2 comment 7139041987](https://github.com/hjung3113/knowledge-hub/issues/2#issuecomment-7139041987).

1. **Trigger (D2).** A platform-side trigger is allowed. Choose the least-privilege design and evaluate a pull-based
   daily job in the Hub first: the platform repository is public, so a scheduled workflow here can read merged `main`
   without a token or a platform change. Add a platform-side workflow or GitHub App only if pull cannot meet D2, and
   record the comparison. Outcome: [ADR-0004](0004-daily-sync-trigger.md) chooses pull.
2. **Provider calls (D3, D6).** External model calls may be enabled (`EXTERNAL_LLM_ENABLED=true`) for allowlisted
   sources classified `public`, which is committed `analytics-platform` content. In-house menus and company data stay
   excluded.
   - At this decision no API key existed (both were added later and the first live call was verified in P1). The owner adds
     `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` as repository secrets. The provider path is built and tested with
     recorded fixtures, and a job skips cleanly (no failure, one clear log line) when a key is missing. Keys are never
     requested, printed or committed.
   - Once the secrets exist, the first live call is allowed only after the source checks pass. Total spend during
     development stays under USD 20 and is tracked in the usage journal. The per-cycle budgets of D6 are unchanged.
3. **Hosting (D4).** In-house static hosting (2026-12-02, replacing the deferred Cloudflare setup). The owner sets up the host; P1 does not work on it.

### D7 — P1 vertical slice

Options on the table: the `platform-api` features with a full FE→API→BE→DB trace (Finding, Task, permissions,
survey, VOC). Decided: the feature recommended with evidence in the
[slice research](../research/p1-slice-candidates.md). That recommendation is **Finding**: screen `/flow/findings`
with `GET /findings`, `GET /findings/:id` and `PATCH /findings/:id` traced first. Runner-up: Task. The research
records what would change the choice. The slice was built in P1 (the Finding atlas).

## Consequences

**P0 builds:** this ADR and the v0.3 design docs; catalog/contract schemas and validators with pinned offline fixtures
(including negative fixtures); MDX gates; a LikeC4/Mermaid diagram spike that also checks static export (D4); the P1
slice research (D7).

**Moves to P1:** the pull-based daily batch with one rolling docs PR (D2, [ADR-0004](0004-daily-sync-trigger.md));
the first provider call, only on allowlisted sources classified `public` (D3), within the D6 budgets and the USD 20
development cap; the vertical slice itself (D7).

**Waits for the owner:** the in-house host and its access control (D4); the two provider keys as repository
secrets; the repository setting that lets the workflow token open pull requests (ADR-0004).

**Built and disabled:** the spare-credit recurring job (D6). Enablement follows the first verified doc-sync run and the owner's development cap decision.

Search uses a static index, and access control sits outside the portal (D4). API contract pages wait for an OpenAPI
source or use `endpoints.json` directly. Traces outside `platform-api` stay partial.
