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
  - External / in-house repositories and the private FastAPI analytics server (absent from the public `analytics-platform` repository; only the public skeleton exists in-repo).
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

**Which `endpoints.json` entries belong to `platform-api` vs external/in-house:**

Command (matching `endpoints.json` IDs and dynamic `` `${prefix}.${name}` `` declarations across `apps/platform-api/src/modules`):

```bash
python3.13 -c '
import json, subprocess
from collections import Counter
SHA, REPO = "5f443aeff4ab5bba800ba19374b51366f81b370d", "<clone>"
ep = json.loads(subprocess.check_output(["git","-C",REPO,"show",f"{SHA}:packages/sdk/contract-schemas/endpoints.json"], text=True))
files = [f for f in subprocess.check_output(["git","-C",REPO,"ls-tree","-r","--name-only",SHA,"--","apps/platform-api/src/modules"], text=True).splitlines() if f.endswith(".ts") and "__tests__" not in f and ".test." not in f]
mod_by_pref = {"eqv":"eqv","improvement":"improvement-items","logDataset":"log-datasets","logExplorer":"log-explorer","logKnowledge":"log-knowledge","logLifecycle":"log-lifecycle","logRules":"log-rules","home":"menu-query"}
texts = {m: "\n".join(subprocess.check_output(["git","-C",REPO,"show",f"{SHA}:{f}"], text=True) for f in files if f.split("/")[4]==m) for m in set(mod_by_pref.values())}
in_api = [mod_by_pref[e["id"].split(".")[0]] for e in ep if e["id"].split(".")[0] in mod_by_pref and (e["id"] in texts[mod_by_pref[e["id"].split(".")[0]]] or f"\x27{e[\"id\"].split(\".\",1)[1]}\x27" in texts[mod_by_pref[e["id"].split(".")[0]]] or f"\"{e[\"id\"].split(\".\",1)[1]}\"" in texts[mod_by_pref[e["id"].split(".")[0]]])]
ext = [e["id"].split(".")[0] for e in ep if not (e["id"].split(".")[0] in mod_by_pref and (e["id"] in texts[mod_by_pref[e["id"].split(".")[0]]] or f"\x27{e[\"id\"].split(\".\",1)[1]}\x27" in texts[mod_by_pref[e["id"].split(".")[0]]] or f"\"{e[\"id\"].split(\".\",1)[1]}\"" in texts[mod_by_pref[e["id"].split(".")[0]]]))]
print("platform-api:", len(in_api), Counter(in_api))
print("external:", len(ext), Counter(ext))
'
```

- **`95 / 136` entries** in `endpoints.json` are implemented inside `platform-api` via `MenuDispatchContribution` modules served through `POST /api/v1/menu-query`:
  - `log-lifecycle` (22), `log-knowledge` (21), `eqv` (20), `log-explorer` (10), `log-datasets` (9), `log-rules` (9), `improvement-items` (3), `menu-query` (`home.notices`: 1).
- **`41 / 136` entries** are **not** implemented in `platform-api` (served by the external/in-house analytics server via `MENU_DECLARATIONS_FILE` or unimplemented upstream):
  - `analytics` (12), `hwTime` (10), `configuration` (7), `metrics` (6), `equipment` (3), `improvement` (2: `improvement.quest`, `improvement.questSearch`, see `E51`), `clas` (1).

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
| `findings` | `routes.ts` | 12 / 12 | — | `finding.findings`, `finding.finding_comments`, `finding.evidence_highlights`, `voc.vocs` (+ `core.entity_links_app`) | 11 | `/flow/findings`, `/flow/evidence` (`platform/findings`) |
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

The inventory shows no non-listed module stronger than the five core candidates: `improvement-items` relies on `POST /api/v1/menu-query`/`menu-action` and two of its five `endpoints.json` IDs (`improvement.quest`, `improvement.questSearch`) leave the repo for BRAVO (`E51`), while `managed-systems` is an admin settings module with only one owned table and minimal workflow depth. We evaluate the five required candidates: **VOC**, **Survey**, **Task**, **Finding**, and **Permissions**.

---

### 3.1 Candidate A: Finding (`findings`)

- **End-to-end chain (primary list / detail / status-update flow):**
  1. **FE route:** `/flow/findings` (primary) and `/flow/evidence`, declared in `platform/findings/src/index.ts` (`E1`).
  2. **Component / hook:** `FeatureFindings` (`platform/findings/src/pages/FeatureFindings.tsx`) mounts `@ap/feature-screens/operator-screens/findings` (`FindingsScreen`) and `FindingDetailDrawer` (`E2`, `E3`), which wraps `@ap/components` `DetailDrawer` via `FeatureDetailDrawer` (`E48`) around `FullFindingDetail` (`useFindingDetailController`). Data hooks: `useFindingsPages` (`E4`), `useFindingDetail` (`E5`), `useFindingStatusMutation` (`E6`).
  3. **Client call:** `apiRequest('GET', '/findings?' + params, listFindingsResponseSchema)` (`E4`), `apiRequest('GET', apiPath\`/findings/${id}\`, findingDtoSchema)` (`E5`), and `apiRequest('PATCH', apiPath\`/findings/${findingId}\`, patchFindingResponseSchema)` (`E6`) using `@ap/feature-shared` Zod schemas.
  4. **HTTP route:** `GET /findings` (`E7`), `GET /findings/:id` (`E52`), and `PATCH /findings/:id` (`E53`) registered with `app.route(...)` in `apps/platform-api/src/modules/findings/routes.ts` — **not** in `endpoints.json`.
  5. **Handler → service:** Route handlers validate params/queries/body via `@ap/feature-shared` schemas and invoke `findingsService.listFindings`, `findingsService.getFinding`, and `findingsService.patchFinding` in `apps/platform-api/src/modules/findings/record.ts` (`E8`). Mutations acquire `lockRecoveryCommand`, run `idempotencyService.runIdempotent`, verify `canManageFinding`/`canReadFinding`, and record `auditService` events (`E8`). Cross-module conversion (`createFindingFromVocCluster`, `linkTaskToFinding`) lives in `commands.ts`.
  6. **Repository / query:** `listFindingsByWorkspace` (`E9`), `findFindingById`, and `findCreatedFindingSourceLink` (`E54`) in `repo-read.ts`, plus `updateFindingStatus` and `insertFindingComment` (`E10`) in `repo.ts`, using parameterized `db.execute(sql\`...\`)` / `tx.execute(sql\`...\`)` templates (`sql.join(predicates)`).
  7. **Tables:** `finding.findings`, `finding.finding_comments`, `finding.evidence_highlights` (`apps/platform-api/src/db/schema/finding.ts`, `E11`, `E55`, `E59`), plus reads from `core.entity_links_app` (`E54`, `E12`) and `core.next_display_id(...)` on creation (`repo.ts`).
- **Untraced / dynamic segments:**
  - Queries in `repo-read.ts` and `repo.ts` use `sql\`...\`` tagged templates with `sql.join(predicates)` rather than Drizzle's typed `.select().from()` builder (`E9`, `E10`).
  - `findCreatedFindingSourceLink` reads `core.entity_links_app`, a Postgres `security_barrier` view over `core.entity_links` created in migration `0064` (`E12`, `E54`), not declared as a Drizzle table in `core.ts`.
  - No external analytics server calls, no `pg-boss` background jobs, no embeddings, no Postgres stored functions (beyond `core.next_display_id`).
- **Size:** 12 HTTP routes in 1 route file (`routes.ts`); 3 owned tables in 1 schema file (`finding.ts`); 20 non-test `.ts` files in `apps/platform-api/src/modules/findings/`; 30 non-test `.ts`/`.tsx` files in FE (`packages/feature/screens/src/features/findings`, `operator-screens/{findings,finding-detail,evidence}`, `platform/findings`).
- **Storybook coverage (snapshot verified):** All 33 UI/component symbols imported from `@ap/ui` across Finding FE files match **22 Storybook docs pages**, plus `FeatureDetailDrawer` wrapping `@ap/components` `DetailDrawer` (`E48`) adds `떠 있는 표면/DetailDrawer` (`떠-있는-표면-detaildrawer--docs`) = **23 Storybook docs pages** (`0` unmatched UI symbols), including `셸·패널/셸` (`ListShell`, `E49`), `표 데이터/필터·정렬 버튼` (`ActiveFilterBar`, `E50`), `표 데이터/ObjectRow` (`표-데이터-objectrow--docs`), `셸·패널/DetailPanelSectionNav` (`셸·패널-detailpanelsectionnav--docs`), `표시/Callout` (`표시-callout--docs`), `표시/PermissionBlockedPanel` (`표시-permissionblockedpanel--docs`), `표시/UserChip` (`표시-userchip--docs`), `떠 있는 표면/의사결정 규칙` (`떠-있는-표면-의사결정-규칙--docs`).
- **Tests:** 10 BE tests (3 unit + 7 integration), 28 FE tests, 1 dedicated Playwright spec (`apps/platform-e2e/tests/features-findings.spec.ts`, mock-adapter shell/URL/rail contract, `E14`), plus integration E2E coverage in `features.admin.real.spec.ts` (`/flow/evidence`).
- **Related ADR / design docs:** `docs/architecture/platform-api/api/findings.md` (`E13`), `ADR-0081`, `ADR-0162`, `FO ADR-0020`, `FO ADR-0023`, `FO ADR-0024`, `FO ADR-0043`, `FO ADR-0049`, `FO ADR-0065`.
- **Recent churn (up to pinned SHA):** Command `git rev-list --count --since=2026-10-25 5f443aeff4ab5bba800ba19374b51366f81b370d -- apps/platform-api/src/modules/findings`: **20 commits** (30 days), **4 commits** (7 days since `2026-11-17`).
- **Sensitivity:** `public` repo code only (`0` grep hits for `BRAVO`/`MARS`/`CLAS`/`MENU_DECLARATIONS`/`embedding`/`OPENAI`/`ANTHROPIC`). No company data or in-house menus on the path.

---

### 3.2 Candidate B: Task (`tasks` + `task-requests` + `milestones`)

- **End-to-end chain (primary task list / detail flow):**
  1. **FE route:** `/flow/tasks` (Task board), `/flow/task-list`, `/flow/task-requests`, `/flow/milestones`, `/my-tasks`, declared in `platform/tasks/src/index.ts` (`E32`).
  2. **Component / hook:** `TaskListPage` (`platform/tasks/src/pages/TaskListPage.tsx`) mounts `TaskListScreen` (`packages/feature/screens/src/features/tasks/routes/TaskListScreen.tsx`, `E33`), which uses `@tanstack/react-query` `useInfiniteQuery` and `TaskDetailDrawer` (`DetailDrawer`, `E48`).
  3. **Client call:** `listTasks` in `packages/feature/screens/src/lib/api/tasks.ts` calls `apiClient<ListTasksResponse>('GET', path)` (`E34`), while `getTask` calls `apiRequest('GET', apiPath\`/tasks/${id}\`, withRequestedId(taskDetailDtoSchema, id))`.
  4. **HTTP route:** `GET /tasks`, `GET /tasks/:id`, `PATCH /tasks/:id`, `POST /tasks/:id/responsibility`, `POST /tasks/:id/milestone`, `GET/POST /tasks/:id/comments`, `POST /task-requests/:id/convert`, `POST /task-requests/:id/link-task` in `apps/platform-api/src/modules/tasks/routes.ts` (`E35`), plus 7 routes in `task-requests/routes.ts` and 4 in `milestones/routes.ts`.
  5. **Handler → service:** `tasks/routes.ts` delegates to `tasksService.listTasks` / `tasksService.getTask` in `apps/platform-api/src/modules/tasks/service.ts` (`E36`), checking `hasElevatedFindingRole`, `actorTaskListScope`, and `vocReadService.resolveVocReference`.
  6. **Repository / query:** `listTasksByWorkspace` and `resolveTaskSource` in `apps/platform-api/src/modules/tasks/repo.ts` (`E37`), built with `sql.join(predicates)` and raw `tx.execute(sql\`...\`)`.
  7. **Tables:** `task.tasks`, `task.milestones`, `task.task_comments` (`apps/platform-api/src/db/schema/task.ts`, `E38`), `task_request.task_requests` (`task-request.ts`, `E38`), plus cross-schema SQL reads into `finding.findings`, `voc.vocs`, `voc.voc_public_updates`, and view `core.entity_links_app` (`E37`).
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
  4. **HTTP route:** `GET /permissions/requests` (`E43`) and `POST /permissions/requests/:id/${route.suffix}` (`E43`) plus 22 other registration call sites (33 runtime endpoints total) in `apps/platform-api/src/modules/permissions/routes.ts`.
  5. **Handler → service:** `routes.ts` calls `requestService.listAllActive` (`apps/platform-api/src/modules/permissions/request-service.ts`, `E44`) and `decisionService.{approve|reject|needMoreInfo|deny}Request` (`decision-service.ts`, `E45`).
  6. **Repository / query:** Unlike the other four candidates, `permissions` embeds **Drizzle typed query builder** calls directly inside its services (`db.select({...}).from(permissionRequests).where(...)` in `request-service.ts`, `E44`; `tx.select(...).from(permissionRequests)` in `decision-service.ts`, `E45`).
  7. **Tables:** `permission.permission_requests`, `permission.permission_grants`, `permission.permission_denies`, `permission.permission_groups`, `permission.permission_group_capabilities`, `permission.permission_group_shares` (`apps/platform-api/src/db/schema/permission.ts`, `E46`), plus reads from `core.actors`, `core.audit_log`, and `knowledge.draft`.
- **Untraced / dynamic segments:**
  - Partial unique indexes and `status` CHECK constraints on `permission_requests` / `permission_grants` are maintained in hand-edited SQL migrations rather than Drizzle schema definitions (`E46`).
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
  3. **Client call:** `apiRequest('GET', '/surveys?...', listSurveysResponseSchema)` and `apiRequest('GET', apiPath\`/surveys/${id}\`, surveyDetailDtoSchema)` (`E26`).
  4. **HTTP route:** `GET /surveys` (`E27`), `GET /surveys/:id` (`E56`), plus 27 other runtime endpoints (26 registration call sites, method-shorthand style) in `apps/platform-api/src/modules/surveys/routes.ts`.
  5. **Handler → service:** `routes.ts` calls `opts.surveysService.listSurvey` and `getSurvey` composed in `surveys/service.ts` from `surveys/authoring.ts` (`E28`).
  6. **Repository / query:** `listSurveys` in `apps/platform-api/src/modules/surveys/repo-read.ts` uses `WITH authorized AS MATERIALIZED (...)` + `sql.join(predicates)` + lateral follow-up SQL (`E57`); respondent endpoints (`listMyAnswerableSurveys`, `listMySurveyResponseHistory`) call Postgres **`SECURITY DEFINER` stored functions** (`survey.read_my_answerable_surveys`, `survey.read_my_survey_response_history`, `E29`).
  7. **Tables:** 11 tables across 2 schema files: `survey.ts` (8 tables including `survey.surveys`, `survey.survey_questions`, `E30`, `E58`) and `survey-recovery.ts` (3 tables).
- **Untraced / dynamic segments:**
  - `repo-read.ts` calls Postgres stored functions (`survey.read_my_answerable_surveys`, `survey.read_my_survey_response_history`) defined in migrations, opaque to TypeScript AST tracing (`E29`).
  - `listSurveys` dynamically joins `surveyFollowUpStateLateral(...)` (`follow-up-sql.ts`) when `follow_up=needed` (`E29`).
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
  7. **Tables:** 18 tables in `voc.ts` (`voc.vocs`, `voc.voc_embeddings` with `pgvector` custom type, etc., `E21`) + 2 tables in `voc-cluster.ts` (`voc_cluster.voc_clusters`, `voc_cluster.voc_cluster_members`), plus `core.entity_links_app`, `permission.permission_grants`, `task.tasks`.
- **Untraced / dynamic segments:**
  - **Async jobs & external AI provider:** `createVocService` wires `createVocEmbeddingEnqueuer` (`pg-boss` job when `isEmbeddingEnabled(config)`, `E22`), plus `voc/jobs/` (`embed-voc.ts`, `embedding-backfill.ts`, `cluster-suggestions.ts`, `cluster-autogen-shadow.ts`, `released-review-candidates.ts`) and `similarity-preview/` calling `EmbeddingProvider`.
  - **Dynamic SQL & reporter-arm projection:** Composite `triage_pinned` cursor SQL (`E20`) and runtime field omission for `isReporterArm` (`E23`).
- **Size:** 38 route call sites / 42 runtime routes (`voc` 25/29 + `voc-clusters` 13/13); 20 owned tables across 2 schema files; 93 backend non-test `.ts` files (`voc` 85 + `voc-clusters` 8); 143 FE non-test files.
- **Storybook coverage:** 62 of 77 imported UI/component symbols match **37 Storybook docs pages** (`폼/RichEditor`, `표시/RichContentRenderer`, `폼/AttachButton`, `떠 있는 표면/PreviewModal`, `표 데이터/ListTabs`, etc.).
- **Tests:** 74 BE `__tests__` / test files across `voc` + `voc-clusters` (`14` unit + `57` integration + `3` test helpers), 191 FE tests, **0** dedicated `features-voc.spec.ts` E2E file (covered partially in `features-navigation.spec.ts` and `features.admin.real.spec.ts`).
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
| Size (routes / tables / BE files) | **12 / 3 / 20** (smallest domain feature) | **20 / 4 / 19** (split across 3 modules) | **33 runtime / 6 / 24** | **29 runtime / 11 / 21** | **42 runtime / 20 / 93** |
| Storybook coverage | **23 docs pages** (33/33 `@ap/ui` symbols + `DetailDrawer`, 0 unmatched) | **29 docs pages** (49/59 symbols matched) | **19 docs pages** (29/34 symbols matched) | **22 docs pages** (37/41 symbols matched) | **37 docs pages** (62/77 symbols matched) |
| Tests (BE / FE / E2E) | 10 BE / 28 FE / `features-findings.spec.ts` | 28 BE / 61 FE / `features-tasks.spec.ts` | 36 BE / 28 FE / `features-admin.spec.ts` | 18 BE / 40 FE / `features-surveys.spec.ts` | 71 BE / 191 FE / no dedicated mock spec |
| Docs & ADRs | `api/findings.md` + 6+ ADRs | `api/tasks.md`, `milestones.md` + 11 ADRs | `05-permission-policy.md`, `api/permissions.md` + 7 ADRs | `api/surveys.md` + 6 ADRs | `api/voc.md`, `voc-clusters.md` + 7 ADRs |
| 30d / 7d churn | **20 / 4** | **16 / 3** | **56 / 6** | **14 / 2** | **28 / 3** |
| Sensitivity / external deps | **None** (`public`, no jobs/AI) | **None** (`public`, `selfApprovalPool`) | **None** (`public`) | **None** (`public`, strict anonymity rules) | **Low-Med** (`EmbeddingProvider` + `pg-boss`) |

### 4.3 Recommendation: **Finding (`findings`)**

**Verified facts supporting Finding:**
- It is the **smallest self-contained product domain** in `platform-api`: 12 routes in a single `routes.ts` (`E7`), 3 owned tables in `finding.ts` (`E11`), and 20 backend non-test files.
- Every hop from `/flow/findings` to `finding.*` tables resolves completely inside the public repository (`E1`–`E12`), with no `pg-boss` jobs, no external AI/embedding calls, and no Postgres `SECURITY DEFINER` stored functions.
- Every `@ap/ui` symbol imported by Finding FE screens (33/33) plus `FeatureDetailDrawer` → `DetailDrawer` (`E48`) maps cleanly to **23 Storybook docs pages** in `tests/fixtures/snapshots/analytics-platform/storybook-index.json`.
- It has dedicated backend unit/integration tests, 28 FE tests, a dedicated Playwright E2E spec (`features-findings.spec.ts`, `E14`), a normative API contract (`docs/architecture/platform-api/api/findings.md`, `E13`), and clear ADRs (`FO ADR-0020`, `0024`, `0043`, `0049`, `0065`, `ADR-0081`).

**Inferred judgment:**
- Finding's `PATCH /findings/:id` mutation (`E8`, `E10`) exercises `lockRecoveryCommand`, `idempotencyService.runIdempotent`, `canManageFinding`/`canReadFinding` read-projection filtering, `updateFindingStatus`, `insertFindingComment`, and `auditService.record` in one transaction — giving the Hub P1 slice a realistic vertical tracer without the multi-module sprawl of Task or the 56-commit churn of Permissions.
- Because `findings/repo-read.ts` and `repo.ts` use `sql\`...\`` templates and `core.entity_links_app` (`E9`, `E10`, `E12`), building the P1 extractor on Finding will also prove our static-analysis/citation strategy for the rest of `platform-api` (since `tasks`, `surveys`, and `voc` likewise use `sql\`...\`` repositories).

**Unknowns / risks to track in P1:**
- Whether the Knowledge Hub collector needs a lightweight SQL-template extractor (to parse `FROM ${findings}` / `UPDATE finding.findings` / `core.entity_links_app`) or relies on curated/verified catalog edges backed by line-range locators (`E9`, `E10`, `E12`).
- Finding creation happens via `POST /vocs/:id/create-finding`, `POST /voc-clusters/:id/create-finding`, or `POST /survey-responses/:id/create-finding` rather than `POST /findings` (`E13`); the first slice leaves cross-module creation routes as outbound/inbound references rather than pulling all of `voc` and `surveys` into P1.

#### Recommended First User Flow (1 Screen + 3 Endpoints)

- **Screen:** `/flow/findings` (`FeatureFindings` → `FindingsScreen` + `FindingDetailDrawer` → `FullFindingDetail`, `E1`, `E2`, `E3`, `E48`)
- **Endpoints to trace first:**
  1. `GET /findings` — list & filter Findings (`useFindingsPages` [`E4`] → `findingsService.listFindings` [`E8`] → `listFindingsByWorkspace` / `countListRows` [`E9`] → `finding.findings` [`E11`]).
  2. `GET /findings/:id` — open Finding detail drawer (`useFindingDetail` [`E5`] → `findingsService.getFinding` [`E8`] → `findFindingById` + `findCreatedFindingSourceLink` [`E54`] → `finding.findings` [`E11`] + `core.entity_links_app` [`E12`]).
  3. `PATCH /findings/:id` — transition status (`draft → active | not_actionable`, `active ↔ not_actionable`) or assign owner (`useFindingStatusMutation` [`E6`] → `findingsService.patchFinding` [`E8`] → `lockFindingById` + `updateFindingStatus`/`updateFindingOwner` + `insertFindingComment` [`E10`] → `finding.findings`, `finding.finding_comments` [`E11`, `E55`], plus `core.audit_log` & `core.idempotency_keys`).

#### Runner-Up and Flip Conditions

- **Runner-up:** **Task (`tasks` + `task-requests`)**. It has slightly lower 30-day churn (16 vs 20), strong Storybook coverage (29 docs pages), and `features-tasks.spec.ts` (`E39`), making it the most comparable product-workflow candidate. It loses to Finding because its domain spans 3 backend modules (`tasks`, `task-requests`, `milestones`) and its list predicates cross-join `voc.vocs`, `voc.voc_public_updates`, and `core.entity_links_app` (`E37`).
- **What would change the choice:**
  - Choose **Task** if P1 specifically wants to demonstrate cross-module workflow handoff (`task-requests` → `tasks`) in the very first slice.
  - Choose **Permissions** if P1's catalog extractor strictly requires AST-parseable Drizzle typed query builder calls (`.select().from(table)`) and cannot support `sql\`...\`` template queries yet — noting the trade-off of 33 runtime endpoints, 56 commits/30d churn, and no dedicated single-feature mock E2E spec.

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
   - Tracing `FindingsScreen` (`GET /findings`) → `FindingDetailDrawer` (`GET /findings/:id`) → status transition (`PATCH /findings/:id`, including `lockRecoveryCommand`, `runIdempotent`, `canManageFinding`/`canReadFinding`, `finding_comments` insert, and `audit_log` write).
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
| E3 | `FindingsScreen` renders `ListShell`, `ObjectRow`, and `useFindingsPages` | `packages/feature/screens/src/features/findings/routes/FindingsScreen.tsx` | L6-L20 | `import { useFindingsPages, useFindingsTotal } from '../hooks/useFindingsList';` |
| E4 | `useFindingsPages` requests `GET /findings` with `listFindingsResponseSchema` | `packages/feature/screens/src/features/findings/hooks/useFindingsList.ts` | L68-L82 | `await apiRequest('GET', '/findings?' + params, listFindingsResponseSchema, { signal })` |
| E5 | `useFindingDetail` requests `GET /findings/:id` with `findingDtoSchema` | `packages/feature/screens/src/features/findings/hooks/useFindingDetail.ts` | L8-L20 | `findingDtoSchema,` |
| E6 | `useFindingStatusMutation` sends `PATCH /findings/:id` with `patchFindingResponseSchema` | `packages/feature/screens/src/features/findings/hooks/useFindingStatusMutation.ts` | L23-L31 | `const res = await apiRequest('PATCH',` |
| E7 | `findings/routes.ts` registers `GET /findings` | `apps/platform-api/src/modules/findings/routes.ts` | L88-L105 | `url: '/findings',` |
| E8 | `findings/record.ts` implements `getFinding`, `listFindings`, and `patchFinding` with recovery lock & idempotency | `apps/platform-api/src/modules/findings/record.ts` | L168-L190 | `await lockRecoveryCommand(tx, actor.workspace_id);` |
| E9 | `findings/repo-read.ts` queries `${findings}` via `sql` template in `listFindingsByWorkspace` | `apps/platform-api/src/modules/findings/repo-read.ts` | L158-L185 | `FROM ${findings} f` |
| E10 | `findings/repo.ts` updates `finding.findings` and inserts `finding.finding_comments` via `tx.execute` | `apps/platform-api/src/modules/findings/repo.ts` | L202-L238 | `INSERT INTO finding.finding_comments (` |
| E11 | `finding.ts` defines `finding.findings` | `apps/platform-api/src/db/schema/finding.ts` | L19-L35 | `export const findings = findingSchema.table(` |
| E12 | `core.entity_links_app` is a `security_barrier` view created in migration `0064` | `apps/platform-api/migrations/0064_canonical_read_boundary.sql` | L20-L35 | `CREATE VIEW "core"."entity_links_app" WITH (check_option = cascaded, security_barrier = true)` |
| E13 | Finding API contract notes 12 Finding routes plus `/evidence-highlights` and source-conversion creation | `docs/architecture/platform-api/api/findings.md` | L23-L27 | `Creation happens only through source conversion routes:` |
| E14 | Finding has dedicated Playwright E2E spec `features-findings.spec.ts` | `apps/platform-e2e/tests/features-findings.spec.ts` | L1-L25 | `test.describe('기능 Findings 그룹(#762 p1)', () => {` |
| E15 | VOC FE routes `/flow/inbox`, `/flow/triage`, `/flow/clusters` declared | `platform/voc/src/index.ts` | L16-L46 | `path: '/flow/inbox', icon: Inbox, permission: 'features:access'` |
| E16 | `FeatureInbox` mounts `InboxScreen` and `VocDetailDrawer` | `platform/voc/src/pages/FeatureInbox.tsx` | L14-L22 | `<InboxScreen view="inbox" renderDetail={noDetail} />` |
| E17 | `fetchVocListPage` requests `GET /vocs` via `apiClient` | `packages/feature/screens/src/features/voc/hooks/useVocList.ts` | L47-L84 | `const res = await apiClient<VocListPage>('GET', '/vocs?' + qs.toString(), { signal });` |
| E18 | `voc/routes/crud.ts` registers `GET /vocs` | `apps/platform-api/src/modules/voc/routes/crud.ts` | L300-L325 | `const result = await vocReadService.listVocs({ actor, query: parsed.data });` |
| E19 | `voc/read/list.ts` delegates `listVocs` to `repoRead.listVocsForRead` | `apps/platform-api/src/modules/voc/read/list.ts` | L210-L230 | `} = await repoRead.listVocsForRead(deps.db, repoArgs);` |
| E20 | `voc/read/repository-list.ts` builds dynamic `sql.join(wheres)` and `triage_pinned` keyset SQL | `apps/platform-api/src/modules/voc/read/repository-list.ts` | L249-L280 | `const whereClause = sql.join(wheres, sql` |
| E21 | `voc.ts` defines `vocSchema` and custom `vector` type for embeddings | `apps/platform-api/src/db/schema/voc.ts` | L38-L56 | `export const vocs = vocSchema.table(` |
| E22 | `server.ts` wires `createVocEmbeddingEnqueuer` with `boss` and `isEmbeddingEnabled` | `apps/platform-api/src/server.ts` | L876-L883 | `embeddingEnqueuer: createVocEmbeddingEnqueuer({` |
| E23 | VOC contract defines reporter-arm wire field omission | `docs/architecture/platform-api/api/voc.md` | L7-L13 | `A VOC is in the reporter arm when its Reporter is the caller` |
| E24 | Survey FE routes `/flow/survey-management` and sub-routes declared | `platform/surveys/src/index.ts` | L17-L54 | `path: '/flow/survey-management', icon: ClipboardList, permission: 'features:access'` |
| E25 | `SurveysScreen` calls `useSurveys` and `useSurvey` | `packages/feature/screens/src/features/surveys/routes/SurveysScreen.tsx` | L38-L60 | `const query = useSurveys(managedSystemId, filters);` |
| E26 | `useSurveys` requests `GET /surveys` with `listSurveysResponseSchema` | `packages/feature/screens/src/features/surveys/hooks/useSurveys.ts` | L140-L169 | `query.size > 0 ? '/surveys?' + query.toString() : '/surveys',` |
| E27 | `surveys/routes.ts` registers `GET /surveys` via shorthand | `apps/platform-api/src/modules/surveys/routes.ts` | L146-L159 | `await opts.surveysService.listSurvey(` |
| E28 | `surveys/authoring.ts` implements `listSurvey` with `actorSurveyReadScope` | `apps/platform-api/src/modules/surveys/authoring.ts` | L1183-L1193 | `return (await listSurveys(deps.db, actor.workspace_id, scope, managedSystemId, filters)).map(` |
| E29 | `surveys/repo-read.ts` calls `survey.read_my_answerable_surveys` stored function | `apps/platform-api/src/modules/surveys/repo-read.ts` | L210-L243 | `from survey.read_my_answerable_surveys(` |
| E30 | `survey.ts` defines `surveys` in `surveySchema` | `apps/platform-api/src/db/schema/survey.ts` | L21-L40 | `export const surveys = surveySchema.table(` |
| E31 | Survey has dedicated Playwright E2E spec `features-surveys.spec.ts` | `apps/platform-e2e/tests/features-surveys.spec.ts` | L1-L25 | `test.describe('업무 흐름 설문 운영 그룹(#764 p1, #1099c)', () => {` |
| E32 | Task FE routes `/flow/task-requests`, `/flow/tasks`, `/my-tasks`, `/flow/milestones` declared | `platform/tasks/src/index.ts` | L20-L56 | `path: '/flow/tasks', icon: ListTodo, permission: 'features:access'` |
| E33 | `TaskListScreen` calls `listTasks` in `useInfiniteQuery` | `packages/feature/screens/src/features/tasks/routes/TaskListScreen.tsx` | L186-L204 | `const tasksQuery = useInfiniteQuery({` |
| E34 | `listTasks` client calls `apiClient<ListTasksResponse>('GET', path)` | `packages/feature/screens/src/lib/api/tasks.ts` | L45-L64 | `const res = await apiClient<ListTasksResponse>('GET', path, {` |
| E35 | `tasks/routes.ts` registers `GET /tasks` and `GET /tasks/:id` | `apps/platform-api/src/modules/tasks/routes.ts` | L80-L105 | `url: '/tasks',` |
| E36 | `tasks/service.ts` implements `listTasks` calling `listTasksByWorkspace` | `apps/platform-api/src/modules/tasks/service.ts` | L1155-L1185 | `: await listTasksByWorkspace(deps.db, {` |
| E37 | `tasks/repo.ts` queries `task.tasks` and cross-joins `core.entity_links_app` and `voc.vocs` | `apps/platform-api/src/modules/tasks/repo.ts` | L342-L360 | `FROM core.entity_links_app link` |
| E38 | `task.ts` and `task-request.ts` define `milestones`, `tasks`, and `task_requests` | `apps/platform-api/src/db/schema/task-request.ts` | L6-L20 | `export const taskRequests = taskRequestSchema.table(` |
| E39 | Task has dedicated Playwright E2E spec `features-tasks.spec.ts` | `apps/platform-e2e/tests/features-tasks.spec.ts` | L1-L25 | `test.describe('업무 흐름 Task 그룹(#763, #1099c)', () => {` |
| E40 | Permissions FE routes under `/operations/permission-*` declared | `platform/access/src/index.ts` | L18-L42 | `path: '/operations/permission-request-review', icon: FileCheck2, permission: 'console:access'` |
| E41 | `PermissionRequestsScreen` calls `usePermissionRequestsConsole` | `packages/feature/screens/src/features/admin/permissions/permission-requests-screen.tsx` | L34-L54 | `} = usePermissionRequestsConsole({ autoSelect });` |
| E42 | `fetchPermissionRequestsAllViaClient` calls `GET /permissions/requests` | `packages/feature/screens/src/lib/api/permission-reads.ts` | L121-L134 | `const response = await apiClient<{ requests: AdminPermissionRequestRow[]; count: number }>(` |
| E43 | `permissions/routes.ts` registers `GET /permissions/requests` and decision loop routes | `apps/platform-api/src/modules/permissions/routes.ts` | L574-L605 | `url: '/permissions/requests',` |
| E44 | `permissions/request-service.ts` queries `permissionRequests` via Drizzle typed builder | `apps/platform-api/src/modules/permissions/request-service.ts` | L808-L834 | `.from(permissionRequests)` |
| E45 | `permissions/decision-service.ts` checks `workspace.admin` and selects from `permissionRequests` | `apps/platform-api/src/modules/permissions/decision-service.ts` | L98-L120 | `.from(permissionRequests)` |
| E46 | `permission.ts` notes hand-edited migration SQL constraints and defines `permission_requests` | `apps/platform-api/src/db/schema/permission.ts` | L163-L198 | `// in hand-edited migration SQL; constraint kept out of Drizzle to avoid` |
| E47 | Permissions admin screens are tested inside `features-admin.spec.ts` | `apps/platform-e2e/tests/features-admin.spec.ts` | L1-L25 | `const ACCESS_MENUS = ['권한 요청 검토', '부여 목록'];` |
| E48 | `FeatureDetailDrawer` wraps `@ap/components` `DetailDrawer` | `packages/feature/bridge/src/feature/FeatureDetailDrawer.tsx` | L1-L20 | `import { DetailDrawer } from '@ap/components';` |
| E49 | `ListShell` is documented in Storybook (`셸·패널/셸`) | `tooling/storybook/src/shell/Shells.stories.tsx` | L1-L35 | `import { Button, ListShell, ListTabs, PageShell, WorkbenchShell } from '@ap/ui';` |
| E50 | `ActiveFilterBar` is documented in Storybook (`표 데이터/필터·정렬 버튼`) | `tooling/storybook/src/table/ListFilters.stories.tsx` | L1-L35 | `import { ActiveFilterBar, ListFilterButton, ListSortButton } from '@ap/ui';` |
| E51 | `improvement-items` leaves repo for BRAVO Quest endpoints | `docs/architecture/platform-api/api/improvement-items.md` | L5-L9 | `a platform-api read cannot reach BRAVO, so it declares neither` |
| E52 | `findings/routes.ts` registers `GET /findings/:id` | `apps/platform-api/src/modules/findings/routes.ts` | L131-L155 | `url: '/findings/:id',` |
| E53 | `findings/routes.ts` registers `PATCH /findings/:id` | `apps/platform-api/src/modules/findings/routes.ts` | L229-L245 | `method: 'PATCH',` |
| E54 | `findings/repo-read.ts` reads `core.entity_links_app` in `findCreatedFindingSourceLink` | `apps/platform-api/src/modules/findings/repo-read.ts` | L207-L225 | `FROM core.entity_links_app` |
| E55 | `finding.ts` defines `finding.finding_comments` | `apps/platform-api/src/db/schema/finding.ts` | L94-L115 | `export const findingComments = findingSchema.table(` |
| E56 | `surveys/routes.ts` registers `GET /surveys/:id` | `apps/platform-api/src/modules/surveys/routes.ts` | L205-L210 | `return reply.send(await opts.surveysService.getSurvey(actor(req), id));` |
| E57 | `surveys/repo-read.ts` queries `survey.surveys` with `WITH authorized AS MATERIALIZED` and lateral SQL | `apps/platform-api/src/modules/surveys/repo-read.ts` | L336-L359 | `WITH authorized AS MATERIALIZED (` |
| E58 | `survey.ts` defines `surveyQuestions` in `surveySchema` | `apps/platform-api/src/db/schema/survey.ts` | L75-L90 | `export const surveyQuestions = surveySchema.table(` |
| E59 | `finding.ts` defines `finding.evidence_highlights` | `apps/platform-api/src/db/schema/finding.ts` | L134-L160 | `export const evidenceHighlights = findingSchema.table(` |
