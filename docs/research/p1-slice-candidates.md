# P1 Vertical-Slice Candidate Research (`analytics-platform`)

> **Status:** Research deliverable for Epic #2 §3 (ADR-0003 D7, [roadmap](../roadmap.md)). Read-only analysis; no slice catalog, diagram, or MDX artifacts were created.

## 1. Method and Pin

- **Target repository:** `hjung3113/analytics-platform`
- **Pinned commit SHA:** `5f443aeff4ab5bba800ba19374b51366f81b370d` (commit timestamp `2026-11-24 23:15:21 +0900`)
- **Local read-only clone:** `<clone>` (a local checkout of the repository; every read used the pinned SHA)
- **Analysis date:** `2026-11-25`
- **Commands used:** `git -C <clone> show <sha>:<path>`, `git -C <clone> ls-tree -r --name-only <sha> -- <dir>`, `git -C <clone> grep -n <pattern> <sha> -- <path>`, `git -C <clone> rev-list --count`, `git -C <clone> log`, plus local Python 3.13 scripts over those outputs and over the pre-extracted snapshots in `tests/fixtures/snapshots/analytics-platform/` (`endpoints.json`, `db-tables.json`, `storybook-index.json`).
- **What was not examined:**
  - Runtime behavior (no Fastify boot, no PostgreSQL database connection, no Vitest or Playwright execution inside `analytics-platform`).
  - External / in-house repositories and the private FastAPI analytics server. At the pinned SHA, the `apps/` tree contains only `platform-api`, `platform-e2e`, and `platform-web` (`git -C <clone> ls-tree --name-only <sha>:apps`). Platform ADR-0095 places the proposed public FastAPI skeleton in the public repository (`E60`). The pinned tree has no FastAPI or Python app.
  - Full SQL bodies of all 141 migration files under `apps/platform-api/migrations/` (only file/extension counts and `0064_canonical_read_boundary.sql` for `core.entity_links_app` were inspected).
  - Individual JSON Schema files under `packages/sdk/contract-schemas/schemas/*.json` beyond file listing.
  - Deep internal call graphs of non-candidate `MenuDispatch` modules (`eqv`, `log-datasets`, `log-explorer`, `log-knowledge`, `log-lifecycle`, `log-rules`) beyond route/endpoint declarations, schema references, and test file counts.

---

## 2. Inventory

### 2.1 `endpoints.json` and Where `platform-api` Declares HTTP Routes

Command (run against `tests/fixtures/snapshots/analytics-platform/endpoints.json` and `git show 5f443aeff4ab5bba800ba19374b51366f81b370d:packages/sdk/contract-schemas/endpoints.json`):

```bash
python3.13 -c '
import json
from collections import Counter
ep = json.load(open("tests/fixtures/snapshots/analytics-platform/endpoints.json"))["endpoints"]
print("total:", len(ep))
print("by prefix:", Counter(e["id"].split(".")[0] for e in ep))
print("by permission:", Counter(e["permission"] for e in ep))
print("by menuId:", Counter(e["menuId"] for e in ep))
'
```

**Counts (`136` total entries in `packages/sdk/contract-schemas/endpoints.json`):**

| Grouping | Breakdown |
|---|---|
| By `id` prefix | `logLifecycle`: 22, `logKnowledge`: 21, `eqv`: 20, `analytics`: 12, `hwTime`: 10, `logExplorer`: 10, `logDataset`: 9, `logRules`: 9, `configuration`: 7, `metrics`: 6, `improvement`: 5, `equipment`: 3, `clas`: 1, `home`: 1 |
| By `permission` | `platform:view`: 71, `analytics:view`: 30, `eqv:view`: 20, `metrics:view`: 6, `explorer:handoff`: 4, `equipment:view`: 3, `knowledge:spec-publish`: 1, `notice:view`: 1 |
| By `menuId` | `log-knowledge-models`: 12, `log-models`: 12, `eqv-onboarding`: 11, `hw-time`: 10, `log-explorer`: 10, `log-validation-requests`: 10, `log-datasets`: 9, `log-rules`: 9, `configuration`: 7, `eqv-studio`: 6, `cycle-time`: 5, `improvement-items`: 5, `log-knowledge-catalog`: 5, `productivity-overview`: 5, `metric-catalog`: 4, `equipment-master`: 3, `eqv:focus`: 3, `log-knowledge-items`: 2, `log-knowledge-search`: 2, `metric-detail`: 2, `chart-catalog`: 1, `execution-detail`: 1, `home`: 1, `operation-time`: 1 |

**Static matches for `endpoints.json` IDs in `platform-api`:**

Command (matching a full endpoint ID or a quoted ID suffix in the selected non-test TypeScript modules):

```bash
python3.13 -c '
import json, subprocess
from collections import Counter
SHA, REPO = "5f443aeff4ab5bba800ba19374b51366f81b370d", "<clone>"
ep = json.loads(subprocess.check_output(["git","-C",REPO,"show",f"{SHA}:packages/sdk/contract-schemas/endpoints.json"], text=True))
files = [f for f in subprocess.check_output(["git","-C",REPO,"ls-tree","-r","--name-only",SHA,"--","apps/platform-api/src/modules"], text=True).splitlines() if f.endswith(".ts") and "__tests__" not in f and ".test." not in f]
mod_by_pref = {"eqv":"eqv","improvement":"improvement-items","logDataset":"log-datasets","logExplorer":"log-explorer","logKnowledge":"log-knowledge","logLifecycle":"log-lifecycle","logRules":"log-rules","home":"menu-query"}
texts = {m: "\n".join(subprocess.check_output(["git","-C",REPO,"show",f"{SHA}:{f}"], text=True) for f in files if f.split("/")[4]==m) for m in set(mod_by_pref.values())}
matched, unmatched = Counter(), Counter()
for endpoint in ep:
    prefix, suffix = endpoint["id"].split(".", 1)
    module = mod_by_pref.get(prefix)
    if module and any(token in texts[module] for token in (endpoint["id"], repr(suffix), json.dumps(suffix))):
        matched[module] += 1
    else:
        unmatched[prefix] += 1
print("static match:", sum(matched.values()), matched)
print("no static match:", sum(unmatched.values()), unmatched)
'
```

- **`95 / 136` entries** matched MenuDispatch declarations by the static string check above at the pinned SHA. The check uses a fixed prefix-to-module map and does not resolve runtime registration or routing.
  - `log-lifecycle` (22), `log-knowledge` (21), `eqv` (20), `log-explorer` (10), `log-datasets` (9), `log-rules` (9), `improvement-items` (3), `menu-query` (`home.notices`: 1).
- **`41 / 136` entries** had no static match. Their serving implementation is unknown from this check and generally cannot be determined from the public tree alone. A deployment can supply menu declarations via `MENU_DECLARATIONS_FILE` and its snapshot, which the server loads at startup (`E61`, `E62`). The API contract identifies `improvement.quest` (`E51`) and `improvement.questSearch` (`E112`) as implemented by the in-house server.
  - `analytics` (12), `hwTime` (10), `configuration` (7), `metrics` (6), `equipment` (3), `improvement` (2), `clas` (1).

**Crucial finding for P1 API evidence:**
`endpoints.json` describes **only** `menu-query` RPC endpoints (`POST /api/v1/menu-query`). **None** of `platform-api`'s direct Fastify REST features (`voc`, `voc-clusters`, `surveys`, `tasks`, `task-requests`, `milestones`, `findings`, `permissions`, `entity-links`, `attachments`, `dashboard`, `nav`, `notifications`, `managed-systems`, `analytics-areas`, `workspace-settings`, `api-tokens`, `auth`, `saved-views`, `platform-port`, `platform-notices`, `platform-saved-views`, `core/health`) appear in `endpoints.json`. Their HTTP surface is declared in:
1. Fastify route registrations (`app.route({ method, url })` or `app.get`/`post`/`patch`/`delete(...)`) inside `apps/platform-api/src/modules/<module>/*routes*.ts` (and `voc/routes/*.ts`), mounted in `apps/platform-api/src/server.ts`.
2. Request/response Zod schemas and inferred DTO types in `packages/feature/shared/src/**`.
3. Normative markdown endpoint contracts in `docs/architecture/platform-api/api/*.md`.

Therefore, a P1 catalog covering a direct REST `platform-api` feature **must use Fastify route declarations + `@ap/feature-shared` Zod schemas + `docs/architecture/platform-api/api/*.md` as its `operation` evidence**, not `endpoints.json`.

---

### 2.2 Drizzle Schema Inventory

Commands:

```bash
# Schema declarations and table counts
git -C <clone> grep -n "pgSchema(" 5f443aeff4ab5bba800ba19374b51366f81b370d -- apps/platform-api/src/db/schema
python3.13 -c '
import json
from collections import Counter
db = json.load(open("tests/fixtures/snapshots/analytics-platform/db-tables.json"))["tables"]
print("tables:", len(db), "schemas:", len(set(t["schema"] for t in db)))
print("by schema:", Counter(t["schema"] for t in db))
print("by file:", Counter(t["locator"].split("#")[0].split("/")[-1] for t in db))
'
# Migration counts
git -C <clone> ls-tree -r --name-only 5f443aeff4ab5bba800ba19374b51366f81b370d -- apps/platform-api/migrations | wc -l
git -C <clone> ls-tree -r --name-only 5f443aeff4ab5bba800ba19374b51366f81b370d -- apps/platform-api/migrations | grep -c '\.sql$'
```

At `5f443aeff4ab5bba800ba19374b51366f81b370d`, `apps/platform-api/src/db/schema/` has **22 `.ts` files** (21 table-defining files + `index.ts`), containing **18 `pgSchema(...)` declarations** across **17 distinct Postgres schema names** (`survey.ts` and `survey-recovery.ts` both call `pgSchema('survey')`, while `space-links.ts`, `platform-preferences.ts`, and `platform-saved-views.ts` import `coreSchema` or `platformSchema`), declaring **158 tables**. `apps/platform-api/migrations/` holds **243 files** total (**141 `.sql`** migration files and **102 `.json`** files under `migrations/meta/`).

| Postgres Schema | Tables | Schema File(s) | Feature / Domain |
|---|---:|---|---|
| `knowledge` | 33 | `knowledge.ts` (33) | Log Knowledge (models, specs, items, drafts, search, topview links) |
| `log_lifecycle` | 22 | `log-lifecycle.ts` (22) | Log Lifecycle validation projects, rounds, queue, issues |
| `voc` | 18 | `voc.ts` (18) | VOC records, conversation, attachments, embeddings, suggestions, previews |
| `core` | 17 | `core.ts` (16), `space-links.ts` (1) | Workspaces, actors, sessions, tokens, audit, notifications, entity_links, systems, areas |
| `platform` | 11 | `platform.ts` (3), `platform-saved-views.ts` (7), `platform-preferences.ts` (1) | Platform usage, errors, notices, preferences, saved views v2 |
| `survey` | 11 | `survey.ts` (8), `survey-recovery.ts` (3) | Surveys, questions, responses, excerpt approvals, outcome recovery |
| `eqv` | 10 | `eqv.ts` (10) | Equipment Visualization layouts, templates, bindings, onboarding |
| `log_datasets` | 9 | `log-datasets.ts` (9) | Regression datasets, baselines, suite runs, review labels |
| `permission` | 6 | `permission.ts` (6) | Permission groups, capabilities, shares, grants, denies, requests |
| `improvement` | 4 | `improvement.ts` (4) | Improvement items, counters, targets, events |
| `log_rules` | 4 | `log-rules.ts` (4) | Log rule catalog reports, rule sets, rules, targets |
| `dashboard` | 3 | `dashboard.ts` (3) | Owner recovery identities, history, presentations |
| `finding` | 3 | `finding.ts` (3) | `findings`, `finding_comments`, `evidence_highlights` |
| `task` | 3 | `task.ts` (3) | `milestones`, `tasks`, `task_comments` |
| `voc_cluster` | 2 | `voc-cluster.ts` (2) | `voc_clusters`, `voc_cluster_members` |
| `log_explorer` | 1 | `log-explorer.ts` (1) | `investigation` |
| `task_request` | 1 | `task-request.ts` (1) | `task_requests` |
| **Total** | **158** | **21 table files (+ `index.ts`)** | |

---

### 2.3 `platform-api` Modules Inventory

Command used to extract module counts, route registrations, Drizzle/SQL table references, and test file counts across `apps/platform-api/src/modules`:

```bash
git -C <clone> ls-tree -r --name-only 5f443aeff4ab5bba800ba19374b51366f81b370d -- apps/platform-api/src/modules
```

Plus the Python static scanner over `apps/platform-api/src/modules/<mod>/**/*.ts`, `platform/*/src/index.ts`, and `menus/*/*/src/index.ts` (run on 2026-11-25 at the pinned SHA). For modules using `for`-loops or helper wrappers (`permissions`, `surveys`, `voc`, `platform-notices`), both static call sites and expanded runtime HTTP routes are listed.

| Module | Route File(s) | HTTP Routes (static / runtime) | MenuDispatch (queries / actions) | Tables Read/Written (static Drizzle + SQL literals) | Test Files | Web Routes / Screens Calling It |
|---|---|---:|---:|---|---:|---|
| `analytics-areas` | `routes.ts` | 4 / 4 | — | `core.analytics_areas`, `core.managed_systems` | 3 | `/flow/analytics-areas` (`platform/feature-admin`) |
| `api-tokens` | `routes.ts` | 6 / 6 | — | `core.actors`, `core.api_tokens` | 4 | `/tokens` (`platform/my-activity`), `/operations/service-tokens` (`platform/access`) |
| `attachments` | `routes.ts` | 2 / 2 | — | `voc.voc_attachments` | 14 | Shared upload/download (`voc`, `log-lifecycle`, `eqv`) |
| `auth` | `routes.ts`, `list-actors-routes.ts` | 8 / 8 | — | `core.actors`, `core.sessions`, `core.teams` | 7 | Login/session + actor pickers across screens |
| `core` | `health/routes.ts` | 3 / 3 | — | `core.actors`, `core.audit_log`, `core.idempotency_keys`, `core.rate_limits`, `core.sessions`, `core.teams`, `voc.voc_attachments` | 12 | Infrastructure (`/health*`, shared audit/idempotency/purge jobs) |
| `dashboard` | `routes.ts` | 4 / 4 | — | `dashboard.recovery_*` (3), `finding.findings`, `task.tasks`, `task_request.task_requests`, `voc.vocs` | 7 | `/flow/dashboard`, `/flow/integration` (`platform/dashboard`, `platform/integration`) |
| `entity-links` | `routes.ts` | 3 / 3 | — | `core.entity_links` (and `core.entity_links_app` view), `voc.vocs` | 7 | `/flow/entity-links` (`platform/integration`), cross-entity drawers |
| `eqv` | — | 0 / 0 | 20 / 6 | `core.audit_log`, `eqv.*` (all 10) | 11 | `/tools/eqv-studio`, `/tools/eqv-onboarding`, `/tools/eqv-topview`, `/tools/eqv-focus` (`menus/tools/*`) |
| `findings` | `routes.ts` | 12 / 12 (`E77`–`E88`) | — | `finding.findings`, `finding.finding_comments`, `finding.evidence_highlights`, `voc.vocs` (+ `core.entity_links_app`) | 11 | `/flow/findings`, `/flow/evidence` (`platform/findings`) |
| `improvement-items` | — | 0 / 0 | 3 / actions (`item-actions.ts`) | `core.actors`, `improvement.*` (all 4) | 8 | `/improvement-items`, `/improvement-items/:itemId` (`platform/improvement-items`) |
| `log-datasets` | — | 0 / 0 | 9 / actions | `core.actors`, `log_datasets.*` (all 9) | 11 | `/log/datasets`, `/log/datasets/:datasetId`, `/log/datasets/:datasetId/regression-runs/:suiteRunId` (`menus/log-dev/log-rules`) |
| `log-explorer` | `export-routes.ts` | 1 / 1 | 10 / actions | `core.audit_log`, `core.rate_limits`, `log_explorer.investigation` | 27 | `/log/explorer`, `/log/explorer/:investigationId` (`menus/log-dev/log-analysis`) |
| `log-knowledge` | `import-routes.ts` | 3 / 3 | 21 / actions | `core.workspaces`, `knowledge.*` (33 tables; 29 imported directly) | 83 | `/log/knowledge/*` (`menus/log-dev/log-knowledge`) |
| `log-lifecycle` | `worker-routes.ts` | 6 / 6 | 22 / actions | `core.actors`, `core.audit_log`, `knowledge.*` (5), `log_lifecycle.*` (all 22) | 35 | `/log/models*`, `/log/validation-requests` (`menus/log-dev/log-models`) |
| `log-rules` | `report-route.ts` | 1 / 1 | 9 / 0 | `log_rules.*` (all 4) | 12 | `/log/rules`, `/log/rules/:ruleSetKey/:ruleKey` (`menus/log-dev/log-rules`) |
| `managed-systems` | `routes.ts` | 7 / 7 | — | `core.actors`, `core.audit_log`, `core.managed_systems`, `core.responsibility_default_failures`, `core.space_links`, `core.teams`, `core.workspaces` | 5 | `/flow/managed-systems` (`platform/feature-admin`), `/operations/systems` (`platform/systems`) |
| `menu-dispatch` | `routes.ts` | 2 / 2 | — (dispatcher) | `core.idempotency_keys` | 52 | `POST /api/v1/menu-query`, `POST /api/v1/menu-action` (all `menus/*` & `platform/home`, `platform/improvement-items`) |
| `menu-query` | — | 0 / 0 | 1 / 0 | — (delegates to `platform-notices`) | 1 | `/home` (`platform/home`) |
| `milestones` | `routes.ts` | 4 / 4 | — | `finding.findings`, `task.milestones` | 8 | `/flow/milestones` (`platform/tasks`) |
| `nav` | `routes.ts` | 2 / 2 | — | — (aggregates `vocReadService`, `findingsService`, `surveysService`, `vocClustersService`, `tasksService`, `taskRequestsService`) | 2 | Rail badge counts & display-ID deep-link resolution |
| `notifications` | `routes.ts` | 3 / 3 | — | `core.actors`, `core.notifications` | 7 | `/notifications` (`platform/my-activity`) + top-bar bell |
| `permissions` | `routes.ts` | 24 / 33 | — | `core.actors`, `knowledge.draft`, `permission.*` (all 6) | 36 | `/operations/permission-request-review`, `/operations/permission-grants`, `/operations/permission-groups` (`platform/access`), `/permission-requests` (`platform/my-activity`) |
| `platform-notices` | `routes.ts` | 2 / 3 | — | `platform.notices` | 4 | `/notices` (`platform/notice-voc`), `/home` (`platform/home`) |
| `platform-port` | `routes.ts`, `files-routes.ts` | 15 / 15 | — | `core.audit_log`, `core.sessions`, `eqv.*` (5), `improvement.item`, `knowledge.draft`, `platform.*` (3) | 31 | `/admin/roles`, `/admin/audit`, `/admin/usage`, `/admin/registry` (`platform/admin`), shell bootstrap/preferences |
| `platform-saved-views` | `routes.ts` | 2 / 2 | — | `core.actors`, `platform.saved_view*` (7) | 6 | Shell saved-view bar across menu pages |
| `saved-views` | `routes.ts` | 5 / 5 | — | `core.saved_views` | 1 | Legacy feature saved views |
| `surveys` | `routes.ts` | 26 / 29 | — | `core.actors`, `core.audit_log`, `survey.*` (8 tables + 3 recovery/follow-up) | 18 | `/flow/survey-management`, `/flow/survey-builder/:surveyId`, `/flow/survey-results/:surveyId`, `/flow/survey-follow-up/:surveyId` (`platform/surveys`), `/survey`, `/survey/:surveyId/respond` (`platform/my-activity`) |
| `task-requests` | `routes.ts` | 7 / 7 | — | `finding.findings`, `task_request.task_requests`, `voc.vocs`, `voc_cluster.voc_clusters` | 6 | `/flow/task-requests` (`platform/tasks`) |
| `tasks` | `routes.ts` | 9 / 9 | — | `finding.findings`, `task.task_comments`, `task.tasks`, `task_request.task_requests`, `voc.voc_public_updates`, `voc.vocs` (+ `core.entity_links_app`) | 16 | `/flow/tasks`, `/flow/task-list`, `/my-tasks` (`platform/tasks`) |
| `voc` | 10 route files (`routes/*.ts` + 4 sub-dirs) | 25 / 29 | — | `permission.permission_grants`, `task.tasks`, `voc.*` (18), `voc_cluster.*` (2) (+ `core.entity_links_app`) | 61 | `/flow/inbox`, `/flow/triage` (`platform/voc`), `/voc`, `/voc/:vocId` (`platform/my-activity`) |
| `voc-clusters` | `routes.ts` | 13 / 13 | — | `core.actors`, `finding.findings`, `voc.vocs`, `voc_cluster.*` (2) | 13 | `/flow/clusters` (`platform/voc`) |
| `workspace-settings` | `routes.ts` | 2 / 2 | — | `core.workspace_settings` | 1 | `/flow/settings` (`platform/feature-admin`) |

*(Note on `auth` vs `server.ts`: `auth/routes.ts` has 6 `app.route` calls [`/auth/login`, `/auth/callback`, `GET /auth/mock-login`, `POST /auth/mock-login`, `/auth/logout`, `/me`] and `auth/list-actors-routes.ts` has 2 [`/actors`, `/actors/resolve`]; `managed-systems/routes.ts` has 7 `app.route` calls; `workspace-settings/routes.ts` has 2 `app.route` calls.)*

---

## 3. Candidate Analysis

The inventory shows no non-listed module stronger than the five core candidates: `improvement-items` relies on `POST /api/v1/menu-query`/`menu-action` and two of its five `endpoints.json` IDs (`improvement.quest`, `improvement.questSearch`) are served by the in-house server (`E51`, `E112`), while `managed-systems` is an admin settings module with only one owned table and minimal workflow depth. We evaluate the five required candidates: **VOC**, **Survey**, **Task**, **Finding**, and **Permissions**.

---

### 3.1 Candidate A: Finding (`findings`)

- **End-to-end chain (primary list / detail / PATCH flow):**
  1. **FE route:** `/flow/findings` (primary) and `/flow/evidence`, declared in `platform/findings/src/index.ts` (`E1`).
  2. **Component / hook:** `FeatureFindings` mounts `FindingsScreen` and opens `FindingDetailDrawer` for the focused Finding (`E2`). The screen calls `useFindingsPages` (`E3`). The drawer passes the parts from `useFindingDetailParts` to `FeatureDetailDrawer` (`E90`), which renders `@ap/components` `DetailDrawer` (`E48`). The detail parts fetch via `useFindingDetail` and render `FullFindingDetail` (`E91`, `E92`).
  3. **Client call:** `useFindingsPages` sends `GET /findings` (`E4`) and `useFindingDetail` sends `GET /findings/:id` (`E5`). For `PATCH /findings/:id`, `FullFindingDetail` calls `useFindingDetailController` (`E113`), which wires `useFindingStatusMutation` for status changes (`E63`, `E6`), and `FindingOwnerField`, rendered by `FullFindingDetail`, sends owner changes through its own mutation (`E111`, `E64`).
  4. **HTTP route:** `GET /findings` (`E7`), `GET /findings/:id` (`E52`), and `PATCH /findings/:id` (`E53`) registered with `app.route(...)` in `apps/platform-api/src/modules/findings/routes.ts` — **not** in `endpoints.json`.
  5. **Handler → service:**
     - List: the route validates the query and calls `findingsService.listFindings` (`E7`). The service calls `listFindingsByWorkspace` when the scope can contain results and counts rows on the first page (`E65`).
     - Detail: the route checks the UUID and calls `findingsService.getFinding` (`E52`). The service reads the row, checks `canReadFinding`, and looks up its source link (`E66`).
     - PATCH: the route validates the UUID and body and calls `findingsService.patchFinding` (`E53`). The service starts a transaction, acquires the recovery lock, enters `runIdempotent`, and calls `lockFindingById` (`E8`). The mutation requires `canManageFinding`; `canReadFinding` controls whether the response contains a DTO or only `id` and `updated_at` (`E68`).
       - **Status transition:** after validation, a changed status calls `updateFindingStatus` and inserts a `status_change` comment (`E71`), then records `finding_status_changed` (`E72`). A same-status request returns before those writes (`E93`).
       - **Owner change:** a changed owner pair calls `updateFindingOwner` and records `finding_owner_assigned` (`E69`). When `status` is omitted, the service returns before the status-transition comment insert (`E70`, `E71`).
  6. **Repository / query:** `listFindingsByWorkspace` and `countListRows` read `finding.findings` (`E9`, `E11`). `findFindingById` reads the Finding row by ID and workspace (`E67`), and `findCreatedFindingSourceLink` reads the active creation link from `core.entity_links_app` (`E54`). PATCH locks the Finding row (`E73`). The status branch writes the status and comment (`E10`), and the owner branch writes the owner columns (`E74`).
  7. **Tables and view:** `finding.findings`, `finding.finding_comments`, and `finding.evidence_highlights` (`E11`, `E55`, `E59`), plus the `core.entity_links_app` view (`E12`).
- **Untraced / dynamic segments:**
  - The list query composes predicates with `sql.join` in a tagged SQL template (`E9`).
  - `findCreatedFindingSourceLink` reads `core.entity_links_app`, a Postgres `security_barrier` view over `core.entity_links` created in migration `0064` (`E12`, `E54`), not declared as a Drizzle table in `core.ts`.
  - No external analytics server calls, no `pg-boss` background jobs, no embeddings, no Postgres stored functions (beyond `core.next_display_id`).
- **Size:** 12 routes registered by `findings/routes.ts`, including both standalone `/evidence-highlights` reads (`E77`–`E88`). The contract lists 13 operations (`E76`), including `POST /findings/:id/request-task` registered by `task-requests/routes.ts` (`E89`). Finding has 3 owned tables in 1 schema file (`finding.ts`); 20 non-test `.ts` files in `apps/platform-api/src/modules/findings/`; 30 non-test `.ts`/`.tsx` files in FE (`packages/feature/screens/src/features/findings`, `operator-screens/{findings,finding-detail,evidence}`, `platform/findings`).
- **Storybook coverage (snapshot verified):** All 33 UI/component symbols imported from `@ap/ui` across Finding FE files match **22 Storybook docs pages**, plus `FeatureDetailDrawer` wrapping `@ap/components` `DetailDrawer` (`E48`) adds `떠 있는 표면/DetailDrawer` (`떠-있는-표면-detaildrawer--docs`) = **23 Storybook docs pages** (`0` unmatched UI symbols), including `셸·패널/셸` (`ListShell`, `E49`), `표 데이터/필터·정렬 버튼` (`ActiveFilterBar`, `E50`), `표 데이터/ObjectRow` (`표-데이터-objectrow--docs`), `셸·패널/DetailPanelSectionNav` (`셸·패널-detailpanelsectionnav--docs`), `표시/Callout` (`표시-callout--docs`), `표시/PermissionBlockedPanel` (`표시-permissionblockedpanel--docs`), `표시/UserChip` (`표시-userchip--docs`), `떠 있는 표면/의사결정 규칙` (`떠-있는-표면-의사결정-규칙--docs`).
- **Tests:** 10 BE tests (3 unit + 7 integration), 28 FE tests, and a dedicated Playwright spec (`apps/platform-e2e/tests/features-findings.spec.ts`, `E14`). `apps/platform-e2e/tests/features-integration.spec.ts` checks Evidence menu navigation to `/flow/evidence` and focus persistence after reload (`E75`).
- **Related ADR / design docs:** `docs/architecture/platform-api/api/findings.md` (`E76`, `E97`), `ADR-0081`, `ADR-0162`, `FO ADR-0020`, `FO ADR-0023`, `FO ADR-0024`, `FO ADR-0043`, `FO ADR-0049`, `FO ADR-0065`.
- **Recent churn (up to pinned SHA):** Command `git rev-list --count --since=2026-10-25 5f443aeff4ab5bba800ba19374b51366f81b370d -- apps/platform-api/src/modules/findings`: **20 commits** (30 days), **4 commits** (7 days since `2026-11-17`).
- **Sensitivity:** `public` repo code only (`0` grep hits for `BRAVO`/`MARS`/`CLAS`/`MENU_DECLARATIONS`/`embedding`/`OPENAI`/`ANTHROPIC`). No company data or in-house menus on the path.

---

### 3.2 Candidate B: Task (`tasks` + `task-requests` + `milestones`)

- **End-to-end chain (primary task list / detail flow):**
  1. **FE route:** `/flow/tasks` (Task board), `/flow/task-list`, `/flow/task-requests`, `/flow/milestones`, `/my-tasks`, declared in `platform/tasks/src/index.ts` (`E32`).
  2. **Component / hook:** `TaskListPage` (`platform/tasks/src/pages/TaskListPage.tsx`) mounts `TaskListScreen` (`packages/feature/screens/src/features/tasks/routes/TaskListScreen.tsx`, `E33`), which uses `@tanstack/react-query` `useInfiniteQuery` and `TaskDetailDrawer` (`DetailDrawer`, `E48`).
  3. **Client call:** `listTasks` in `packages/feature/screens/src/lib/api/tasks.ts` calls `apiClient<ListTasksResponse>('GET', path)` (`E34`), while `getTask` calls `apiRequest('GET', apiPath\`/tasks/${id}\`, withRequestedId(taskDetailDtoSchema, id))`.
  4. **HTTP route:** `GET /tasks`, `GET /tasks/:id`, `PATCH /tasks/:id`, `POST /tasks/:id/responsibility`, `POST /tasks/:id/milestone`, `GET/POST /tasks/:id/comments`, `POST /task-requests/:id/convert`, `POST /task-requests/:id/link-task` in `apps/platform-api/src/modules/tasks/routes.ts` (list and detail in `E35` and `E98`), plus 7 routes in `task-requests/routes.ts` and 4 in `milestones/routes.ts`.
  5. **Handler → service:** `tasks/routes.ts` delegates to `tasksService.listTasks` / `tasksService.getTask` in `apps/platform-api/src/modules/tasks/service.ts` (`E36`), checking `hasElevatedFindingRole`, `actorTaskListScope`, and `vocReadService.resolveVocReference`.
  6. **Repository / query:** `listTasksByWorkspace` reads `task.tasks` with `sql.join(predicates)` (`E99`).
  7. **Tables:** `task.tasks`, `task.milestones`, `task.task_comments`, and `task_request.task_requests` (`E100`–`E102`, `E38`). The released-task predicate joins `core.entity_links_app`, `voc.vocs`, and `voc.voc_public_updates` (`E37`).
- **Untraced / dynamic segments:**
  - Dynamic `sql.join(predicates)` and raw SQL strings across 3 separate modules (`tasks`, `task-requests`, `milestones`), including `EXISTS` subqueries over `core.entity_links_app`, `voc.vocs`, and `voc.voc_public_updates` (`E37`).
  - `server.ts` creates a dedicated 2-connection `selfApprovalPool` for `taskRequestsService` (`consumeSelfApprovalRateLimit`).
  - `tasks` imports `releasedTaskUnresolvedVocPredicate` from `voc` (`repo.ts`), coupling list filtering (`reporter_update=needed`) to `voc` SQL predicates.
- **Size:** 20 HTTP routes across 3 modules (`tasks` 9, `task-requests` 7, `milestones` 4); 4 owned tables across 2 schema files (`task.ts` 3, `task-request.ts` 1); 19 backend non-test `.ts` files (`9 + 6 + 4`); 66 FE non-test files.
- **Storybook coverage:** 49 of 59 imported `@ap/ui`/`@ap/components` symbols match **29 Storybook docs pages** (e.g., `떠-있는-표면-detaildrawer--docs`, `폼-datepicker--docs`, `표시-progressmeter--docs`, `표시-statusbadgeframe--docs`, `표-데이터-objectrow--docs`).
- **Tests:** 30 BE `__tests__` / test files across `tasks` + `task-requests` + `milestones` (`2` unit + `26` integration + `2` `_seed-helpers.ts`), 61 FE tests, and 1 E2E spec (`apps/platform-e2e/tests/features-tasks.spec.ts`, `E39`).
- **Related ADR / design docs:** `docs/architecture/platform-api/api/tasks.md`, `milestones.md`, `FO ADR-0003`, `FO ADR-0025`, `FO ADR-0026`, `FO ADR-0027`, `FO ADR-0028`, `FO ADR-0030`, `FO ADR-0032`, `FO ADR-0043`, `FO ADR-0049`, `FO ADR-0050`, `ADR-0173`.
- **Recent churn:** `tasks` + `task-requests`: **16 commits** (30d), **3 commits** (7d).
- **Sensitivity:** `public` repo code only (`0` in-house/embedding hits).

---

### 3.3 Candidate C: Permissions (`permissions`)

- **End-to-end chain (primary permission-request review / decision flow):**
  1. **FE route:** `/operations/permission-request-review`, `/operations/permission-grants`, `/operations/permission-groups` (`platform/access/src/index.ts`, `E40`), plus `/permission-requests` (`platform/my-activity`).
  2. **Component / hook:** `FeaturePermissionRequests` mounts `PermissionRequestsScreen` (`packages/feature/screens/src/features/admin/permissions/permission-requests-screen.tsx`, `E41`), backed by `usePermissionRequestsConsole` and `useDecidePermissionRequest`.
  3. **Client call:** `fetchPermissionRequestsAllViaClient` calls `apiClient(..., '/permissions/requests...')` (`packages/feature/screens/src/lib/api/permission-reads.ts`, `E42`); `decidePermissionRequest` calls `POST /permissions/requests/:id/{approve|reject|need-more-info|deny}`.
  4. **HTTP route:** `GET /permissions/requests` (`E43`) and `POST /permissions/requests/:id/${route.suffix}` (`E103`) plus 22 other registration call sites (33 runtime endpoints total) in `apps/platform-api/src/modules/permissions/routes.ts`.
  5. **Handler → service:** `routes.ts` calls `requestService.listAllActive` (`apps/platform-api/src/modules/permissions/request-service.ts`, `E43`, `E44`) and `decisionService.{approve|reject|needMoreInfo|deny}Request` (`decision-service.ts`, `E103`, `E45`).
  6. **Repository / query:** Unlike the other four candidates, `permissions` embeds **Drizzle typed query builder** calls directly inside its services (`db.select({...}).from(permissionRequests).where(...)` in `request-service.ts`, `E44`; `tx.select(...).from(permissionRequests)` in `decision-service.ts`, `E45`).
  7. **Tables:** `permission.permission_requests`, `permission.permission_grants`, `permission.permission_denies`, `permission.permission_groups`, `permission.permission_group_capabilities`, `permission.permission_group_shares` (`apps/platform-api/src/db/schema/permission.ts`, `E46`), plus reads from `core.actors`, `core.audit_log`, and `knowledge.draft`.
- **Untraced / dynamic segments:**
  - The `permission_requests` status CHECK is maintained in SQL migrations (`E46`).
  - `check-service.ts`, `grant-table-scope-resolver.ts`, and `declared-capabilities-sync.ts` compute dynamic runtime capability registries (`MenuDispatchContribution.permissions` + static capabilities) across the entire server (`server.ts`).
  - `routes.ts` registers 14 of its 33 runtime routes dynamically inside five `for` loops.
- **Size:** 24 route call sites (33 runtime endpoints) in `routes.ts`; 6 tables in 1 schema file (`permission.ts`); 24 backend non-test `.ts` files; 29 FE non-test files.
- **Storybook coverage:** 29 of 34 imported UI/component symbols match **19 Storybook docs pages** (including `폼/GroupedSelectionList`, `폼/DatePicker`, `표 데이터/ListTabs`, `표시/FieldList`, `떠 있는 표면/의사결정 규칙`).
- **Tests:** 36 BE tests (16 unit + 20 integration), 28 FE tests, no dedicated single-feature E2E spec (covered as part of `apps/platform-e2e/tests/features-admin.spec.ts`, `E47`, and real-server `access.user.real.spec.ts` / `console.admin.real.spec.ts`).
- **Related ADR / design docs:** `docs/architecture/platform-api/05-permission-policy.md`, `docs/architecture/platform-api/api/permissions.md`, `ADR-0068`, `ADR-0154`, `ADR-0157`, `ADR-0163`, `FO ADR-0019`, `FO ADR-0041`, `FO ADR-0066`.
- **Recent churn:** **56 commits** (30d), **6 commits** (7d) — highest churn among all five candidates.
- **Sensitivity:** `public` repo code only (1 test-only hit for `MENU_DECLARATIONS_FILE` in `declared-capabilities.integration.test.ts`).

---

### 3.4 Candidate D: Survey (`surveys`)

- **End-to-end chain (primary survey management / detail flow):**
  1. **FE route:** `/flow/survey-management`, `/flow/survey-builder/:surveyId`, `/flow/survey-results/:surveyId`, `/flow/survey-follow-up/:surveyId` (`platform/surveys/src/index.ts`, `E24`), plus `/survey`, `/survey/:surveyId/respond` (`platform/my-activity`).
  2. **Component / hook:** `FeatureSurveys` mounts `SurveysScreen` (`packages/feature/screens/src/features/surveys/routes/SurveysScreen.tsx`, `E25`), calling `useSurveys` and `useSurvey` (`packages/feature/screens/src/features/surveys/hooks/useSurveys.ts`, `E26`).
  3. **Client call:** `apiRequest('GET', '/surveys?...', listSurveysResponseSchema)` and `apiRequest('GET', apiPath\`/surveys/${id}\`, surveyDetailDtoSchema)` (`E26`, `E104`).
  4. **HTTP route:** `GET /surveys` (`E27`), `GET /surveys/:id` (`E56`), plus 27 other runtime endpoints (26 registration call sites, method-shorthand style) in `apps/platform-api/src/modules/surveys/routes.ts`.
  5. **Handler → service:** `routes.ts` calls `opts.surveysService.listSurvey` and `getSurvey` composed in `surveys/service.ts` from `surveys/authoring.ts` (`E28`).
  6. **Repository / query:** `listSurveys` in `apps/platform-api/src/modules/surveys/repo-read.ts` uses `WITH authorized AS MATERIALIZED (...)` + `sql.join(predicates)` + lateral follow-up SQL (`E57`); respondent endpoints (`listMyAnswerableSurveys`, `listMySurveyResponseHistory`) call Postgres **`SECURITY DEFINER` stored functions** (`survey.read_my_answerable_surveys`, `survey.read_my_survey_response_history`, `E29`, `E105`).
  7. **Tables:** 11 tables across 2 schema files: `survey.ts` (8 tables including `survey.surveys`, `survey.survey_questions`, `E30`, `E58`) and `survey-recovery.ts` (3 tables).
- **Untraced / dynamic segments:**
  - `repo-read.ts` calls Postgres stored functions (`survey.read_my_answerable_surveys`, `survey.read_my_survey_response_history`) defined in migrations, opaque to TypeScript AST tracing (`E29`, `E105`).
  - `listSurveys` dynamically joins `surveyFollowUpStateLateral(...)` (`follow-up-sql.ts`) when `follow_up=needed` (`E57`).
  - Anonymity/suppression boundaries (`responses_identity_protected`, threshold 5, no Admin bypass on personal responses) add branching across `results.ts` and `evidence-candidates.ts`.
- **Size:** 26 route call sites (29 runtime endpoints) in `routes.ts`; 11 tables across 2 schema files; 21 backend non-test `.ts` files; 52 FE non-test files.
- **Storybook coverage:** 37 of 41 imported UI/component symbols match **22 Storybook docs pages** (`셸·패널/DetailPanelHeader`, `표시/StateMessage`, `템플릿/Management`, `폼/폼 필드`, etc.).
- **Tests:** 18 BE integration tests (0 unit), 40 FE tests, 1 E2E spec (`apps/platform-e2e/tests/features-surveys.spec.ts`, `E31`).
- **Related ADR / design docs:** `docs/architecture/platform-api/api/surveys.md`, `ADR-0173`, `FO ADR-0033`, `FO ADR-0039`, `FO ADR-0053`, `FO ADR-0055`, `FO ADR-0064`.
- **Recent churn:** **14 commits** (30d), **2 commits** (7d).
- **Sensitivity:** `public` repo code only (`0` in-house/embedding hits).

---

### 3.5 Candidate E: VOC (`voc` + `voc-clusters`)

- **End-to-end chain (primary inbox list flow):**
  1. **FE route:** `/flow/inbox`, `/flow/triage`, `/flow/clusters` (`platform/voc/src/index.ts`, `E15`), plus `/voc`, `/voc/:vocId` (`platform/my-activity`).
  2. **Component / hook:** `FeatureInbox` (`platform/voc/src/pages/FeatureInbox.tsx`, `E16`) mounts `InboxScreen`, which uses `useVocListPages` / `useVocList` (`packages/feature/screens/src/features/voc/hooks/useVocList.ts`, `E17`).
  3. **Client call:** `fetchVocListPage` calls `apiClient<VocListPage>('GET', '/vocs?' + qs.toString())` (`E17`).
  4. **HTTP route:** `GET /vocs` in `apps/platform-api/src/modules/voc/routes/crud.ts` (`E18`), among 25 route registration call sites (29 runtime routes) in `voc` across 10 route files plus 13 routes in `voc-clusters/routes.ts`.
  5. **Handler → service:** `crud.ts` calls `vocReadService.listVocs` in `apps/platform-api/src/modules/voc/read/list.ts` (`E19`), applying reporter-arm wire projection rules (`E23`).
  6. **Repository / query:** `listVocsForRead` in `apps/platform-api/src/modules/voc/read/repository-list.ts` builds multi-mode keyset cursors (`triage_pinned` vs `SORT_CONFIG`) with dynamic `sql.join(wheres)` (`E20`).
  7. **Tables:** 18 tables in `voc.ts` (`voc.vocs`, `voc.voc_embeddings` with `pgvector` custom type, etc., `E21`, `E106`) + 2 tables in `voc-cluster.ts` (`voc_cluster.voc_clusters`, `voc_cluster.voc_cluster_members`), plus `core.entity_links_app`, `permission.permission_grants`, `task.tasks`.
- **Untraced / dynamic segments:**
  - **Async jobs & external AI provider:** `createVocService` wires `createVocEmbeddingEnqueuer` (`pg-boss` job when `isEmbeddingEnabled(config)`, `E22`), plus `voc/jobs/` (`embed-voc.ts`, `embedding-backfill.ts`, `cluster-suggestions.ts`, `cluster-autogen-shadow.ts`, `released-review-candidates.ts`) and `similarity-preview/` calling `EmbeddingProvider`.
  - **Dynamic SQL & reporter-arm projection:** Composite `triage_pinned` cursor SQL (`E20`) and runtime field omission for `isReporterArm` (`E23`).
- **Size:** 38 route call sites / 42 runtime routes (`voc` 25/29 + `voc-clusters` 13/13); 20 owned tables across 2 schema files; 93 backend non-test `.ts` files (`voc` 85 + `voc-clusters` 8); 143 FE non-test files.
- **Storybook coverage:** 62 of 77 imported UI/component symbols match **37 Storybook docs pages** (`폼/RichEditor`, `표시/RichContentRenderer`, `폼/AttachButton`, `떠 있는 표면/PreviewModal`, `표 데이터/ListTabs`, etc.).
- **Tests:** 74 BE `__tests__` / test files across `voc` + `voc-clusters` (14 unit + 57 integration + 3 helpers) and 191 FE tests. Playwright checks the scope picker on `/flow/inbox` in `apps/platform-e2e/tests/features-navigation.spec.ts` (`E94`), and docked and expanded VOC detail layouts in `apps/platform-e2e/tests-real/features.admin.real.spec.ts` (`E95`, `E96`).
- **Related ADR / design docs:** `docs/architecture/platform-api/api/voc.md`, `voc-clusters.md`, `FO ADR-0011`, `FO ADR-0034`, `FO ADR-0040`, `FO ADR-0068`, `ADR-0045`, `ADR-0070`, `ADR-0081`.
- **Recent churn:** **28 commits** (30d), **3 commits** (7d).
- **Sensitivity:** `public` repo code only (`voc/embedding/` integrates with an external `EmbeddingProvider` at runtime when configured, `E22`).

---

## 4. Comparison and Recommendation

### 4.1 Evaluation Criteria

1. **End-to-end traceability inside the repo:** Every hop from FE route to DB table resolves within `analytics-platform` without calling the external FastAPI server or in-house menus.
2. **Static resolvability:** How cleanly a P1 collector/parser can extract routes, schemas, services, and table edges without executing code or parsing opaque SQL/stored functions.
3. **Slice size vs hop coverage:** Small enough to document and verify in one P1 slice while still exercising FE screen, Storybook UI, React Query hook, Zod contract, Fastify route, authz/idempotency/audit service, repo/SQL, and multi-table persistence.
4. **Storybook coverage:** Percentage/clarity of UI components backed by real Story IDs in `tests/fixtures/snapshots/analytics-platform/storybook-index.json`.
5. **Test & ADR evidence:** Dedicated unit, integration, FE, and Playwright E2E coverage plus normative API docs/ADRs to validate claims against.
6. **Churn:** Lower 30-day commit churn reduces moving-target drift during P1 build-out.
7. **Sensitivity:** Zero company-internal menus or external provider dependencies.

### 4.2 Comparison Table

| Criterion | **Finding (`findings`)** ★ | **Task (`tasks`+`task-requests`)** | **Permissions (`permissions`)** | **Survey (`surveys`)** | **VOC (`voc`+`voc-clusters`)** |
|---|---|---|---|---|---|
| In-repo end-to-end chain | **Yes** (100% `platform-api`) | **Yes** (100% `platform-api`) | **Yes** (100% `platform-api`) | **Yes** (100% `platform-api`) | **Yes** (except optional embedding API) |
| Static resolvability | **Medium-High** (`sql\`...\`` templates + 1 view `entity_links_app`, no stored procs, no jobs) | **Medium** (3 modules, cross-schema SQL into `voc`/`finding`, `voc` predicate import) | **High** at query layer (Drizzle `.select().from()`), **Medium** at routes (5 loops) & dynamic capability registry | **Low-Medium** (calls `SECURITY DEFINER` Postgres functions + lateral SQL) | **Low** (dynamic `sql.join`, `pg-boss` jobs, `EmbeddingProvider` + `pgvector`) |
| Size (routes / tables / BE files) | **12 module registrations / 3 / 20** (`E77`–`E88`); 13 contract operations (`E76`, `E89`) | **20 / 4 / 19** (split across 3 modules) | **33 runtime / 6 / 24** | **29 runtime / 11 / 21** | **42 runtime / 20 / 93** |
| Storybook coverage | **23 docs pages** (33/33 `@ap/ui` symbols + `DetailDrawer`, 0 unmatched) | **29 docs pages** (49/59 symbols matched) | **19 docs pages** (29/34 symbols matched) | **22 docs pages** (37/41 symbols matched) | **37 docs pages** (62/77 symbols matched) |
| Tests (BE / FE / E2E) | 10 BE / 28 FE / `features-findings.spec.ts` | 28 BE / 61 FE / `features-tasks.spec.ts` | 36 BE / 28 FE / `features-admin.spec.ts` | 18 BE / 40 FE / `features-surveys.spec.ts` | 71 BE / 191 FE / no dedicated mock spec |
| Docs & ADRs | `api/findings.md` + 6+ ADRs | `api/tasks.md`, `milestones.md` + 11 ADRs | `05-permission-policy.md`, `api/permissions.md` + 7 ADRs | `api/surveys.md` + 6 ADRs | `api/voc.md`, `voc-clusters.md` + 7 ADRs |
| 30d / 7d churn | **20 / 4** | **16 / 3** | **56 / 6** | **14 / 2** | **28 / 3** |
| Sensitivity / external deps | **None** (`public`, no jobs/AI) | **None** (`public`, `selfApprovalPool`) | **None** (`public`) | **None** (`public`, strict anonymity rules) | **Low-Med** (`EmbeddingProvider` + `pg-boss`) |

### 4.3 Recommendation: **Finding (`findings`)**

**Verified facts supporting Finding:**
- Finding is the smallest self-contained product domain in the comparison by module route and owned-table count. Its module registers 12 routes (`E77`–`E88`), the contract lists 13 operations (`E76`, `E89`), and it owns 3 tables (`E11`, `E55`, `E59`) across a domain with 20 backend non-test files.
- The list, detail and PATCH paths below resolve to query and write sites in the pinned public repository.
- Every `@ap/ui` symbol imported by Finding FE screens (33/33) plus `FeatureDetailDrawer` → `DetailDrawer` (`E48`) maps cleanly to **23 Storybook docs pages** in `tests/fixtures/snapshots/analytics-platform/storybook-index.json`.
- It has dedicated backend unit/integration tests, 28 FE tests, a dedicated Playwright E2E spec (`features-findings.spec.ts`, `E14`), a normative API contract (`docs/architecture/platform-api/api/findings.md`, `E76`, `E97`), and clear ADRs (`FO ADR-0020`, `0024`, `0043`, `0049`, `0065`, `ADR-0081`).

**Inferred judgment:**
- The status-transition branch of `PATCH /findings/:id` provides a compact trace of a transaction with a recovery lock and idempotency (`E8`), authorization and read-filtered response (`E68`), a status write and comment (`E71`, `E10`), and a status audit (`E72`). The owner-change branch provides a second path on the same operation. It writes the changed owner and audits the assignment, then returns when the request omits status (`E69`, `E70`, `E74`).
- Finding gives P1 a concrete starting set of curated catalog edges backed by line-range evidence for the list query, status writes, and source-link view (`E9`, `E10`, `E12`, `E54`).

**P1 scope and deferred work:**

- The SQL-template extractor is deferred. The [roadmap](../roadmap.md#deferred--not-implemented) records when to revisit it.
- Finding creation happens via `POST /vocs/:id/create-finding`, `POST /voc-clusters/:id/create-finding`, or `POST /survey-responses/:id/create-finding` rather than `POST /findings` (`E13`); the first slice leaves cross-module creation routes as outbound/inbound references rather than pulling all of `voc` and `surveys` into P1.

#### Recommended First User Flow (1 Screen + 3 Endpoints)

- **Screen:** `/flow/findings` (`E1`) → `FeatureFindings` and `FindingsScreen` (`E2`, `E3`) → `FindingDetailDrawer` and `FullFindingDetail` (`E90`, `E92`, `E48`).
- **Endpoints to trace first:**
  1. `GET /findings` — list and filter Findings (`useFindingsPages` [`E4`] → route [`E7`] → `findingsService.listFindings` [`E65`] → `listFindingsByWorkspace` / `countListRows` [`E9`] → `finding.findings` [`E11`]).
  2. `GET /findings/:id` — open Finding detail (`useFindingDetail` [`E5`, `E91`] → route [`E52`] → `findingsService.getFinding` [`E66`] → `findFindingById` [`E67`] reads `finding.findings` [`E11`], and `findCreatedFindingSourceLink` [`E54`] reads `core.entity_links_app` [`E12`]).
  3. `PATCH /findings/:id` — route [`E53`] → shared transaction, recovery lock, idempotency, row lock, and authorization [`E8`, `E73`, `E68`]. On a cache miss, idempotency runs the handler and records its response in `core.idempotency_keys` [`E114`, `E109`, `E110`]. Both audit events go to `core.audit_log` [`E107`, `E108`].
     - **Status transition:** controller → `useFindingStatusMutation` [`E63`, `E6`] → `updateFindingStatus` and `insertFindingComment` [`E71`, `E10`] → `finding.findings` and `finding.finding_comments` [`E11`, `E55`], with `finding_status_changed` audit [`E72`]. The supported transitions are `draft → active | not_actionable` and `active ↔ not_actionable` [`E97`].
     - **Owner change:** `FindingOwnerField` mutation [`E64`] → `updateFindingOwner` [`E69`, `E74`] → `finding.findings` [`E11`], with `finding_owner_assigned` audit for a changed owner pair [`E69`]. When status is omitted, the service returns before the comment insert [`E70`, `E71`].

#### Runner-Up and Flip Conditions

- **Runner-up:** **Task (`tasks` + `task-requests`)**. It has slightly lower 30-day churn (16 vs 20), strong Storybook coverage (29 docs pages), and `features-tasks.spec.ts` (`E39`), making it the most comparable product-workflow candidate. It loses to Finding because its domain spans 3 backend modules (`tasks`, `task-requests`, `milestones`) and its list predicates join `voc.vocs`, `voc.voc_public_updates`, and `core.entity_links_app` (`E37`).
- **What would change the choice:**
  - Choose **Task** if P1 specifically wants to demonstrate cross-module workflow handoff (`task-requests` → `tasks`) in the very first slice.
  - Choose **Permissions** if the first slice needs to demonstrate Drizzle typed query builder calls (`.select().from(table)`, `E44`, `E45`). Its routes and churn are higher and its E2E coverage is shared (`E47`).

---

## 5. Planned P1 Slice Artifacts (Plan Only — Do Not Create Yet)

If P1 proceeds with **Finding (`/flow/findings`)**, the slice would add:

1. **Atlas Catalog (one trace catalog document validated by `apps/agent/contracts/trace_catalog.schema.json`; path to be chosen in P1):**
   - **Estimated nodes (~22–28):**
     - 1 screen (`screen:findings.list` = `/flow/findings`)
     - 4–6 UI/hook nodes (`FeatureFindings`, `FindingsScreen`, `FindingDetailDrawer`, `FullFindingDetail`, `useFindingsList`, `useFindingDetail`, `useFindingStatusMutation`)
     - 5–8 representative Storybook component nodes (`ListShell`, `ActiveFilterBar`, `ObjectRow`, `DetailDrawer`, `DetailPanelSectionNav`, `Callout`, `PermissionBlockedPanel`, `UserChip`)
     - 3 API operations (`GET /findings`, `GET /findings/:id`, `PATCH /findings/:id`)
     - 3 service/repo modules (`findings/record.ts`, `findings/repo-read.ts`, `findings/repo.ts`)
     - 4 DB objects (`finding.findings`, `finding.finding_comments`, `finding.evidence_highlights`, plus read-only view `core.entity_links_app`)
   - **Estimated edges (~28–36):** forward, using the edge kinds of the trace catalog contract (`renders`, `calls`, `implements`, `reads`, `writes`, `depends_on`, `tested_by`, `documented_by`, `decided_by`), and reverse indexes (`table → repos → endpoints → screens`).
2. **Sequence diagram (1 Mermaid `sequenceDiagram`):**
   - Trace `FindingsScreen` (`GET /findings`, `E2`, `E4`, `E7`) → `FindingDetailDrawer` (`GET /findings/:id`, `E5`, `E52`, `E90`, `E91`) → the **status-transition branch** of `PATCH /findings/:id` (`E63`, `E6`, `E53`), including the transaction, recovery lock, idempotency, authorization, status write, comment insert, and audit (`E8`, `E68`, `E71`, `E10`, `E72`).
3. **Partial ERD (1 Mermaid `erDiagram`):**
   - Owned tables: `finding.findings`, `finding.finding_comments`, `finding.evidence_highlights`.
   - Referenced boundary tables/views (stubbed for FK/link context): `core.workspaces`, `core.managed_systems`, `core.actors`, `core.teams`, `core.analytics_areas`, `core.entity_links` (`core.entity_links_app` view), `task.milestones`.
4. **Fumadocs MDX pages (under `apps/docs/content/docs/`):**
   - Feature vertical-slice overview page (Korean copy, explaining `/flow/findings` architecture, sequence, partial ERD, and reverse navigation).
   - 3–5 Storybook-backed component pattern notes for Finding's core UI (`ListShell`, `DetailDrawer`, `ObjectRow`, `ActiveFilterBar`, `DetailPanelSectionNav`) linking to deployed Story IDs (`E48`–`E50`).

---

## 6. Evidence Table

Every non-count factual claim and every candidate-chain hop in Sections 3–4 cites an ID below, verified verbatim at `5f443aeff4ab5bba800ba19374b51366f81b370d`:

| id | claim | path | lines | quote |
|---|---|---|---|---|
| E1 | Finding FE routes `/flow/findings` and `/flow/evidence` declared | `platform/findings/src/index.ts` | L24-L41 | `path: '/flow/findings', icon: ListChecks, permission: 'features:access'` |
| E2 | `FeatureFindings` mounts `FindingsScreen` and `FindingDetailDrawer` | `platform/findings/src/pages/FeatureFindings.tsx` | L11-L20 | `return <FindingDetailDrawer key={id} findingId={id}` |
| E3 | `FindingsScreen` calls `useFindingsPages` | `packages/feature/screens/src/features/findings/routes/FindingsScreen.tsx` | L211-L232 | `const listQuery = useFindingsPages(` |
| E4 | `useFindingsPages` requests `GET /findings` with `listFindingsResponseSchema` | `packages/feature/screens/src/features/findings/hooks/useFindingsList.ts` | L68-L82 | `await apiRequest('GET', '/findings?' + params, listFindingsResponseSchema, { signal })` |
| E5 | `useFindingDetail` requests `GET /findings/:id` with `findingDtoSchema` | `packages/feature/screens/src/features/findings/hooks/useFindingDetail.ts` | L8-L20 | `findingDtoSchema,` |
| E6 | `useFindingStatusMutation` sends `PATCH /findings/:id` with `patchFindingResponseSchema` | `packages/feature/screens/src/features/findings/hooks/useFindingStatusMutation.ts` | L23-L31 | `const res = await apiRequest('PATCH',` |
| E7 | `findings/routes.ts` registers `GET /findings` | `apps/platform-api/src/modules/findings/routes.ts` | L88-L129 | `url: '/findings',` |
| E8 | `patchFinding` starts a transaction, acquires the recovery lock, starts idempotent execution and calls `lockFindingById` | `apps/platform-api/src/modules/findings/record.ts` | L168-L190 | `await lockRecoveryCommand(tx, actor.workspace_id);` |
| E9 | `listFindingsByWorkspace` and `countListRows` query Findings with SQL predicates | `apps/platform-api/src/modules/findings/repo-read.ts` | L158-L186 | `SELECT count(*)::int AS total FROM finding.findings f` |
| E10 | `repo.ts` writes status to `finding.findings` and inserts into `finding.finding_comments` | `apps/platform-api/src/modules/findings/repo.ts` | L194-L245 | `INSERT INTO finding.finding_comments (` |
| E11 | `finding.ts` defines `finding.findings` | `apps/platform-api/src/db/schema/finding.ts` | L15-L92 | `export const findings = findingSchema.table(` |
| E12 | `core.entity_links_app` is a `security_barrier` view created in migration `0064` | `apps/platform-api/migrations/0064_canonical_read_boundary.sql` | L20-L35 | `CREATE VIEW "core"."entity_links_app" WITH (check_option = cascaded, security_barrier = true)` |
| E13 | The Finding contract limits creation to source conversion routes | `docs/architecture/platform-api/api/findings.md` | L23-L27 | `Creation happens only through source conversion routes:` |
| E14 | Finding has dedicated Playwright E2E spec `features-findings.spec.ts` | `apps/platform-e2e/tests/features-findings.spec.ts` | L1-L25 | `test.describe('기능 Findings 그룹(#762 p1)', () => {` |
| E15 | VOC FE routes `/flow/inbox`, `/flow/triage`, `/flow/clusters` declared | `platform/voc/src/index.ts` | L16-L46 | `path: '/flow/inbox', icon: Inbox, permission: 'features:access'` |
| E16 | `FeatureInbox` mounts `InboxScreen` and `VocDetailDrawer` | `platform/voc/src/pages/FeatureInbox.tsx` | L14-L22 | `<InboxScreen view="inbox" renderDetail={noDetail} />` |
| E17 | `fetchVocListPage` requests `GET /vocs` via `apiClient` | `packages/feature/screens/src/features/voc/hooks/useVocList.ts` | L47-L84 | `const res = await apiClient<VocListPage>('GET', '/vocs?' + qs.toString(), { signal });` |
| E18 | `voc/routes/crud.ts` registers `GET /vocs` | `apps/platform-api/src/modules/voc/routes/crud.ts` | L300-L325 | `const result = await vocReadService.listVocs({ actor, query: parsed.data });` |
| E19 | `voc/read/list.ts` delegates `listVocs` to `repoRead.listVocsForRead` | `apps/platform-api/src/modules/voc/read/list.ts` | L210-L230 | `} = await repoRead.listVocsForRead(deps.db, repoArgs);` |
| E20 | `voc/read/repository-list.ts` builds dynamic `sql.join(wheres)` and `triage_pinned` keyset SQL | `apps/platform-api/src/modules/voc/read/repository-list.ts` | L249-L280 | `const whereClause = sql.join(wheres, sql` |
| E21 | `voc.ts` defines `vocSchema`, a custom `vector` type, and the `vocs` table | `apps/platform-api/src/db/schema/voc.ts` | L38-L56 | `export const vocs = vocSchema.table(` |
| E22 | `server.ts` wires `createVocEmbeddingEnqueuer` with `boss` and `isEmbeddingEnabled` | `apps/platform-api/src/server.ts` | L876-L883 | `embeddingEnqueuer: createVocEmbeddingEnqueuer({` |
| E23 | VOC contract defines reporter-arm wire field omission | `docs/architecture/platform-api/api/voc.md` | L7-L13 | `A VOC is in the reporter arm when its Reporter is the caller` |
| E24 | Survey FE routes `/flow/survey-management` and sub-routes declared | `platform/surveys/src/index.ts` | L17-L54 | `path: '/flow/survey-management', icon: ClipboardList, permission: 'features:access'` |
| E25 | `SurveysScreen` calls `useSurveys` and `useSurvey` | `packages/feature/screens/src/features/surveys/routes/SurveysScreen.tsx` | L38-L60 | `const query = useSurveys(managedSystemId, filters);` |
| E26 | `useSurveys` requests `GET /surveys` with `listSurveysResponseSchema` | `packages/feature/screens/src/features/surveys/hooks/useSurveys.ts` | L140-L169 | `query.size > 0 ? '/surveys?' + query.toString() : '/surveys',` |
| E27 | `surveys/routes.ts` registers `GET /surveys` via shorthand | `apps/platform-api/src/modules/surveys/routes.ts` | L146-L159 | `await opts.surveysService.listSurvey(` |
| E28 | `surveys/authoring.ts` implements `listSurvey` with `actorSurveyReadScope` | `apps/platform-api/src/modules/surveys/authoring.ts` | L1183-L1193 | `return (await listSurveys(deps.db, actor.workspace_id, scope, managedSystemId, filters)).map(` |
| E29 | `listMyAnswerableSurveys` calls the `survey.read_my_answerable_surveys` stored function | `apps/platform-api/src/modules/surveys/repo-read.ts` | L228-L266 | `from survey.read_my_answerable_surveys(` |
| E30 | `survey.ts` defines `surveys` in `surveySchema` | `apps/platform-api/src/db/schema/survey.ts` | L21-L40 | `export const surveys = surveySchema.table(` |
| E31 | Survey has dedicated Playwright E2E spec `features-surveys.spec.ts` | `apps/platform-e2e/tests/features-surveys.spec.ts` | L1-L25 | `test.describe('업무 흐름 설문 운영 그룹(#764 p1, #1099c)', () => {` |
| E32 | Task FE routes `/flow/task-requests`, `/flow/tasks`, `/my-tasks`, `/flow/milestones` declared | `platform/tasks/src/index.ts` | L20-L56 | `path: '/flow/tasks', icon: ListTodo, permission: 'features:access'` |
| E33 | `TaskListScreen` calls `listTasks` in `useInfiniteQuery` | `packages/feature/screens/src/features/tasks/routes/TaskListScreen.tsx` | L186-L204 | `const tasksQuery = useInfiniteQuery({` |
| E34 | `listTasks` client calls `apiClient<ListTasksResponse>('GET', path)` | `packages/feature/screens/src/lib/api/tasks.ts` | L45-L64 | `const res = await apiClient<ListTasksResponse>('GET', path, {` |
| E35 | `tasks/routes.ts` registers `GET /tasks` and calls `tasksService.listTasks` | `apps/platform-api/src/modules/tasks/routes.ts` | L80-L105 | `const result = await tasksService.listTasks({` |
| E36 | `tasks/service.ts` implements `listTasks` calling `listTasksByWorkspace` | `apps/platform-api/src/modules/tasks/service.ts` | L1155-L1185 | `: await listTasksByWorkspace(deps.db, {` |
| E37 | The released Task predicate joins `core.entity_links_app`, `voc.vocs`, and `voc.voc_public_updates` | `apps/platform-api/src/modules/tasks/repo.ts` | L342-L360 | `FROM core.entity_links_app link` |
| E38 | `task-request.ts` defines `task_request.task_requests` | `apps/platform-api/src/db/schema/task-request.ts` | L6-L20 | `export const taskRequests = taskRequestSchema.table(` |
| E39 | Task has dedicated Playwright E2E spec `features-tasks.spec.ts` | `apps/platform-e2e/tests/features-tasks.spec.ts` | L1-L25 | `test.describe('업무 흐름 Task 그룹(#763, #1099c)', () => {` |
| E40 | Permissions FE routes under `/operations/permission-*` declared | `platform/access/src/index.ts` | L18-L42 | `path: '/operations/permission-request-review', icon: FileCheck2, permission: 'console:access'` |
| E41 | `PermissionRequestsScreen` calls `usePermissionRequestsConsole` | `packages/feature/screens/src/features/admin/permissions/permission-requests-screen.tsx` | L34-L54 | `} = usePermissionRequestsConsole({ autoSelect });` |
| E42 | `fetchPermissionRequestsAllViaClient` calls `GET /permissions/requests` | `packages/feature/screens/src/lib/api/permission-reads.ts` | L121-L134 | `const response = await apiClient<{ requests: AdminPermissionRequestRow[]; count: number }>(` |
| E43 | `permissions/routes.ts` registers `GET /permissions/requests` and calls `requestService.listAllActive` | `apps/platform-api/src/modules/permissions/routes.ts` | L574-L605 | `url: '/permissions/requests',` |
| E44 | `permissions/request-service.ts` queries `permissionRequests` via Drizzle typed builder | `apps/platform-api/src/modules/permissions/request-service.ts` | L808-L834 | `.from(permissionRequests)` |
| E45 | `permissions/decision-service.ts` checks `workspace.admin` and selects from `permissionRequests` | `apps/platform-api/src/modules/permissions/decision-service.ts` | L98-L120 | `.from(permissionRequests)` |
| E46 | `permission.ts` defines `permission_requests` and documents its migration-managed status check | `apps/platform-api/src/db/schema/permission.ts` | L138-L169 | `in hand-edited migration SQL; constraint kept out of Drizzle to avoid` |
| E47 | The mock Playwright spec checks the Permissions rail menus | `apps/platform-e2e/tests/features-admin.spec.ts` | L12-L31 | `const ACCESS_MENUS = ['권한 요청 검토', '부여 목록'];` |
| E48 | `FeatureDetailDrawer` wraps `@ap/components` `DetailDrawer` | `packages/feature/bridge/src/feature/FeatureDetailDrawer.tsx` | L1-L20 | `import { DetailDrawer } from '@ap/components';` |
| E49 | Storybook renders a `ListShell` example on the `셸·패널/셸` page | `tooling/storybook/src/shell/Shells.stories.tsx` | L17-L41 | `export const List: Story = {` |
| E50 | `ActiveFilterBar` is documented in Storybook (`표 데이터/필터·정렬 버튼`) | `tooling/storybook/src/table/ListFilters.stories.tsx` | L1-L35 | `import { ActiveFilterBar, ListFilterButton, ListSortButton } from '@ap/ui';` |
| E51 | The API contract identifies the in-house server as the implementation of `improvement.quest` | `docs/architecture/platform-api/api/improvement-items.md` | L5-L9 | `The in-house server implements both` |
| E52 | `findings/routes.ts` registers `GET /findings/:id` | `apps/platform-api/src/modules/findings/routes.ts` | L131-L155 | `url: '/findings/:id',` |
| E53 | `findings/routes.ts` registers PATCH, validates the UUID and body, and calls `findingsService.patchFinding` | `apps/platform-api/src/modules/findings/routes.ts` | L229-L265 | `method: 'PATCH',` |
| E54 | `findCreatedFindingSourceLink` looks up the latest active creation link in `core.entity_links_app` | `apps/platform-api/src/modules/findings/repo-read.ts` | L207-L231 | `FROM core.entity_links_app` |
| E55 | `finding.ts` defines `finding.finding_comments` | `apps/platform-api/src/db/schema/finding.ts` | L94-L132 | `export const findingComments = findingSchema.table(` |
| E56 | `surveys/routes.ts` registers `GET /surveys/:id` | `apps/platform-api/src/modules/surveys/routes.ts` | L205-L210 | `return reply.send(await opts.surveysService.getSurvey(actor(req), id));` |
| E57 | `surveys/repo-read.ts` queries `survey.surveys` with `WITH authorized AS MATERIALIZED` and lateral SQL | `apps/platform-api/src/modules/surveys/repo-read.ts` | L336-L359 | `WITH authorized AS MATERIALIZED (` |
| E58 | `survey.ts` defines `surveyQuestions` in `surveySchema` | `apps/platform-api/src/db/schema/survey.ts` | L75-L90 | `export const surveyQuestions = surveySchema.table(` |
| E59 | `finding.ts` defines `finding.evidence_highlights` | `apps/platform-api/src/db/schema/finding.ts` | L134-L184 | `export const evidenceHighlights = findingSchema.table(` |
| E60 | Platform ADR-0095 assigns the analytics skeleton, synthetic handlers and conformance checks to the public repository | `docs/adr/0095-dual-backend-fastify-core-fastapi-analytics.md` | L6-L9 | `골격·합성 핸들러·적합성 검사는 공개 저장소` |
| E61 | `loadMenuDeclarationSetup` reads menu declarations and their snapshot from deployment-configured files | `apps/platform-api/src/menu-declarations.ts` | L62-L76 | `const file = config.MENU_DECLARATIONS_FILE;` |
| E62 | Startup calls the declaration loader and passes any returned contributions to `buildServer` | `apps/platform-api/src/index.ts` | L171-L185 | `const menuDeclarations = await loadMenuDeclarationSetup(config, {` |
| E63 | The detail controller wires the status mutation and uses it to mark a Finding not actionable | `packages/feature/screens/src/features/findings/components/FindingDetail/useFindingDetailController.ts` | L137-L153 | `const statusMutation = useFindingStatusMutation({` |
| E64 | The owner field uses its own PATCH mutation with actor and team owner keys | `packages/feature/screens/src/features/findings/components/FindingDetail/FindingOwnerField.tsx` | L81-L91 | `owner_actor_id: value.startsWith('actor:') ? value.slice(6) : null,` |
| E65 | The list service calls `listFindingsByWorkspace` and returns a total on the first page | `apps/platform-api/src/modules/findings/record.ts` | L127-L165 | `: await listFindingsByWorkspace(deps.db, {` |
| E66 | The detail service reads a Finding, checks read authorization, and looks up the creation link | `apps/platform-api/src/modules/findings/record.ts` | L65-L81 | `const source = await findCreatedFindingSourceLink(deps.db, {` |
| E67 | `findFindingById` selects the row by Finding ID and workspace | `apps/platform-api/src/modules/findings/repo-read.ts` | L66-L82 | `export async function findFindingById(` |
| E68 | PATCH requires manage permission and uses read permission to project the response | `apps/platform-api/src/modules/findings/record.ts` | L199-L212 | `throw new HttpError('permission.denied', 'finding.manage capability required');` |
| E69 | When the owner pair changes the service updates it and records `finding_owner_assigned` | `apps/platform-api/src/modules/findings/record.ts` | L233-L256 | `event_type: 'finding_owner_assigned',` |
| E70 | PATCH looks up the source and returns when status is omitted | `apps/platform-api/src/modules/findings/record.ts` | L257-L272 | `if (input.status === undefined) {` |
| E71 | After transition validation the service updates status and inserts a status-change comment | `apps/platform-api/src/modules/findings/record.ts` | L300-L329 | `kind: 'status_change',` |
| E72 | The status transition records `finding_status_changed` in the transaction | `apps/platform-api/src/modules/findings/record.ts` | L331-L347 | `event_type: 'finding_status_changed',` |
| E73 | `lockFindingById` selects the Finding row with a row lock | `apps/platform-api/src/modules/findings/repo.ts` | L123-L139 | `FROM finding.findings` |
| E74 | `updateFindingOwner` updates both owner columns in `finding.findings` | `apps/platform-api/src/modules/findings/repo.ts` | L364-L381 | `UPDATE finding.findings` |
| E75 | The integration spec checks the Evidence menu route and focus persistence after reload | `apps/platform-e2e/tests/features-integration.spec.ts` | L23-L49 | `test('근거의 focus 주소는 근거를 현재로 표시하고 새로고침해도 focus가 남는다', async ({ page }) => {` |
| E76 | The Finding contract lists 13 method/path pairs | `docs/architecture/platform-api/api/findings.md` | L8-L20 | `POST /findings/:id/request-task` |
| E77 | Finding route registration for `GET /evidence-highlights` | `apps/platform-api/src/modules/findings/routes.ts` | L34-L36 | `url: '/evidence-highlights',` |
| E78 | Finding route registration for `GET /evidence-highlights/:id` | `apps/platform-api/src/modules/findings/routes.ts` | L58-L60 | `url: '/evidence-highlights/:id',` |
| E79 | Finding route registration for `GET /findings` | `apps/platform-api/src/modules/findings/routes.ts` | L88-L90 | `url: '/findings',` |
| E80 | Finding route registration for `GET /findings/:id` | `apps/platform-api/src/modules/findings/routes.ts` | L131-L133 | `url: '/findings/:id',` |
| E81 | Finding route registration for `GET /findings/:id/comments` | `apps/platform-api/src/modules/findings/routes.ts` | L157-L159 | `url: '/findings/:id/comments',` |
| E82 | Finding route registration for `POST /findings/:id/comments` | `apps/platform-api/src/modules/findings/routes.ts` | L190-L192 | `url: '/findings/:id/comments',` |
| E83 | Finding route registration for `PATCH /findings/:id` | `apps/platform-api/src/modules/findings/routes.ts` | L229-L231 | `url: '/findings/:id',` |
| E84 | Finding route registration for `POST /findings/:id/survey-evidence` | `apps/platform-api/src/modules/findings/routes.ts` | L269-L271 | `url: '/findings/:id/survey-evidence',` |
| E85 | Finding route registration for `POST /findings/:id/evidence-highlights` | `apps/platform-api/src/modules/findings/routes.ts` | L308-L310 | `url: '/findings/:id/evidence-highlights',` |
| E86 | Finding route registration for `GET /findings/:id/evidence-highlights` | `apps/platform-api/src/modules/findings/routes.ts` | L346-L348 | `url: '/findings/:id/evidence-highlights',` |
| E87 | Finding route registration for `POST /findings/:id/link-evidence` | `apps/platform-api/src/modules/findings/routes.ts` | L372-L374 | `url: '/findings/:id/link-evidence',` |
| E88 | Finding route registration for `POST /findings/:id/link-task` | `apps/platform-api/src/modules/findings/routes.ts` | L407-L409 | `url: '/findings/:id/link-task',` |
| E89 | Task Requests registers `POST /findings/:id/request-task` | `apps/platform-api/src/modules/task-requests/routes.ts` | L132-L135 | `url: '/findings/:id/request-task',` |
| E90 | `FindingDetailDrawer` passes detail parts into `FeatureDetailDrawer` | `platform/findings/src/pages/FindingDrawer.tsx` | L8-L13 | `return <FeatureDetailDrawer parts={parts} onClose={onClose} isInList={isInList} />;` |
| E91 | `useFindingDetailParts` loads the Finding via `useFindingDetail` | `packages/feature/screens/src/features/findings/components/FindingDetail/FindingDetailParts.tsx` | L92-L101 | `const { data, isLoading, isError, isSuccess, isFetching, error } = useFindingDetail(findingId);` |
| E92 | The Finding detail parts render `FullFindingDetail` | `packages/feature/screens/src/features/findings/components/FindingDetail/FindingDetailParts.tsx` | L151-L164 | `<FullFindingDetail` |
| E93 | A same-status PATCH returns before performing the status-transition writes | `apps/platform-api/src/modules/findings/record.ts` | L287-L298 | `if (input.status === finding.status) {` |
| E94 | The navigation spec checks scope picker visibility on the VOC inbox | `apps/platform-e2e/tests/features-navigation.spec.ts` | L49-L56 | `await expect(page.getByTestId('scope-label')).toBeVisible();` |
| E95 | The real-server VOC test opens focused inbox detail and checks the docked layout | `apps/platform-e2e/tests-real/features.admin.real.spec.ts` | L106-L128 | `voc-regions-docked-` |
| E96 | The real-server VOC test checks the expanded detail layout | `apps/platform-e2e/tests-real/features.admin.real.spec.ts` | L129-L150 | `voc-regions-expanded-` |
| E97 | The Finding contract lists the supported user-directed status transitions | `docs/architecture/platform-api/api/findings.md` | L40-L44 | `Slice 6 supports only` |
| E98 | `GET /tasks/:id` invokes `tasksService.getTask` | `apps/platform-api/src/modules/tasks/routes.ts` | L198-L222 | `const result = await tasksService.getTask({` |
| E99 | `listTasksByWorkspace` reads `task.tasks` with joined predicates | `apps/platform-api/src/modules/tasks/repo.ts` | L428-L442 | `export async function listTasksByWorkspace` |
| E100 | The Task schema declares `task.milestones` | `apps/platform-api/src/db/schema/task.ts` | L17-L22 | `export const milestones = taskSchema.table(` |
| E101 | The Task schema declares `task.tasks` | `apps/platform-api/src/db/schema/task.ts` | L63-L66 | `export const tasks = taskSchema.table(` |
| E102 | The Task schema declares `task.task_comments` | `apps/platform-api/src/db/schema/task.ts` | L130-L134 | `export const taskComments = taskSchema.table(` |
| E103 | The decision table defines four suffixes and the loop registers one POST for each | `apps/platform-api/src/modules/permissions/routes.ts` | L783-L821 | `for (const route of decisionRoutes) {` |
| E104 | `useSurvey` requests `GET /surveys/:id` with `surveyDetailDtoSchema` | `packages/feature/screens/src/features/surveys/hooks/useSurveys.ts` | L183-L191 | `surveyDetailDtoSchema, { signal }` |
| E105 | The response-history query calls `survey.read_my_survey_response_history` | `apps/platform-api/src/modules/surveys/repo-read.ts` | L153-L172 | `from survey.read_my_survey_response_history(` |
| E106 | The VOC schema declares `voc.voc_embeddings` with a vector column | `apps/platform-api/src/db/schema/voc.ts` | L134-L155 | `export const vocEmbeddings = vocSchema.table(` |
| E107 | The audit service inserts an audit event using the supplied transaction | `apps/platform-api/src/modules/core/audit/audit-service.ts` | L43-L61 | `await tx.insert(auditLog).values({` |
| E108 | The core schema declares `core.audit_log` | `apps/platform-api/src/db/schema/core.ts` | L249-L255 | `export const auditLog = coreSchema.table(` |
| E109 | The idempotency service inserts a prepared response and ignores a conflicting key | `apps/platform-api/src/modules/core/idempotency/idempotency-service.ts` | L128-L141 | `.insert(idempotencyKeys)` |
| E110 | The core schema declares `core.idempotency_keys` | `apps/platform-api/src/db/schema/core.ts` | L591-L602 | `export const idempotencyKeys = coreSchema.table(` |
| E111 | `FullFindingDetail` renders `FindingOwnerField` | `packages/feature/screens/src/features/findings/components/FindingDetail/FullFindingDetail.tsx` | L150-L170 | `<FindingOwnerField` |
| E112 | The API contract identifies the in-house server as the implementation of `improvement.questSearch` | `docs/architecture/platform-api/api/improvement-items.md` | L5-L9 | `The in-house server implements both` |
| E113 | `FullFindingDetail` calls `useFindingDetailController` | `packages/feature/screens/src/features/findings/components/FindingDetail/FullFindingDetail.tsx` | L55-L81 | `useFindingDetailController(finding);` |
| E114 | On a cache miss, `runIdempotent` runs the handler and records the response | `apps/platform-api/src/modules/core/idempotency/idempotency-service.ts` | L144-L175 | `await record(tx, actorId, key, requestHash, response.status, response.body);` |
