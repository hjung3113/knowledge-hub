# Learning handbook — design

Status: Candidate (owner discussion 2026-12-02; confirmed after the pilot chapters in [§10](#10-order-of-work) are read). Decision record: [ADR-0005](decisions/0005-learning-handbook.md).

## 1. Why

The platform is already fully documented. `hjung3113/analytics-platform` holds the contracts, about 180 ADRs, per-folder `AGENTS.md` files and the task reading-path table (`docs/INDEX.md`). This Hub holds the atlas: the platform map, feature traces, flows, ERDs and component references. These documents suit a developer who already knows the platform and is stuck mid-task. They do not suit someone reading from zero:

- The index is a table. It says which file to open, not what the thing is.
- Contracts are rule sentences. They are exact, but they do not show why a rule exists or how things flow.
- One feature is spread across contracts, ADRs, design docs and folder guides.
- The atlas shows detail per feature, but a newcomer does not yet know which feature matters or in what order to look.

The handbook creates no new knowledge. It presents the same knowledge the way a senior explains the platform to a junior sitting beside them: in order, with diagrams, screen captures and hands-on practice.

### Learning documents and lookup documents

| | Lookup (atlas and platform docs) | Learning (handbook) |
| --- | --- | --- |
| When | Stuck mid-task | First weeks, or when taking on a new area |
| How | Pick the page you need | Read in order |
| Starts from | A feature or folder name | What the reader needs to learn next, in order |
| Form | Maps, traces, tables, rule sentences | Diagrams, captures, practice, one running example |
| Where | Hub atlas sections, platform `docs/`, folder `AGENTS.md` | Hub "배우기" section |

The atlas is the detailed map; the handbook is the route through it. The handbook never replaces the atlas or the platform docs. Its goal is that a reader who finishes it can use the lookup documents alone. So the handbook has no feature-by-feature catalog; the atlas does that job.

Links go both ways. Every handbook chapter ends with "더 읽을거리" pointing to atlas pages and platform docs. Atlas pages that a chapter teaches link back to that chapter ("처음이면 먼저").

### Goals

A junior who finishes the handbook can:

1. Explain what the platform is, who uses it and why.
2. Run it locally and build one menu screen with a table, a detail drawer, a chart and a link to another menu.
3. Say what the platform does for a menu (permissions and Scope, analysis Context, URLs, audit, saved views) and why each exists.
4. Decide which layer to inspect first when something breaks.
5. Move on to the deep-dive track of their role (menu, platform feature, SDK, backend, DB, operations).
6. Find and read the lookup documents (atlas, INDEX, contracts, folder guides) without help.

## 2. Writing principles

1. **Read like a textbook.** Write the way a book that teaches a programming language reads, not like a chat. Chapter titles name the subject ("4장. 화면의 구성"); sections are numbered (4.1, 4.2); figures, examples and tables are numbered (그림 4-1, 예제 4-1, 표 4-1) and the text refers to them by number. The first paragraph says what the chapter covers.
2. **Plain register, one ending.** Body text uses the 한다체 plain written form throughout ("~한다", "~이다"), never conversational endings ("~요", "~거예요", "~했죠?"). Practice steps are written as instructions in the same form ("메뉴를 연다").
3. **Words anyone understands.** Use full, ordinary words a reader from outside this team understands. Do not abbreviate, compress several ideas into one coined phrase, or use team shorthand ("칸", "조각", "선언 한 장"). When the code or the docs use another name, give the plain name first and the code name once in parentheses: "메뉴 목록(코드에서는 사이드바, sidebar)". After that, use the plain name.
4. **Show, then explain.** A capture or diagram comes first; the text walks through it. Every chapter has at least one.
5. **One running example.** The Part 1 practice grows one practice menu from start to finish; no new example per chapter.
6. **Define every term.** Each chapter opens with a short "먼저 알아 둘 용어" list (three to five terms the chapter relies on). A term new to this chapter is defined in one sentence where it first appears. Abbreviations (ADR, SSO, VOC) are spelled out on first use in each chapter.
7. **Why first.** Before a rule, show what goes wrong without it. Link the decision's ADR for the reason.
8. **Goals up front, practice at the end.** Each chapter opens with two to four "학습 목표" lines ("~을 설명할 수 있다") and ends with a numbered "실습" task.
9. **Own no rule.** Rules and contracts are linked to their source, pinned by SHA, as everywhere in the Hub. A copied rule drifts.
10. **Hand over to lookup.** Each chapter's "더 읽을거리" gives one or two atlas pages or platform docs, so the reader gets used to the lookup layer.

## 3. Structure

Three parts. Everyone reads Part 1 in order; Part 2 by role; Part 3 when stuck.

### Part 1 — everyone, in order (14 chapters, first one to two weeks)

| Ch | The junior's question | What it shows | After it the reader can |
| --- | --- | --- | --- |
| 1 | What happens in a fab? | One picture of a fab with equipment, Lot, Recipe and site on it | Use the four domain terms correctly |
| 2 | Who uses this platform, and for what decisions? | Two or three users and the decision each makes from a screen; a tour of real screens | Explain the platform in one paragraph |
| 3 | Can I just run it? | Install and run steps with captures; the first mock screen | Start it locally and click through a few menus |
| 4 | What is one screen made of? | A real capture marked with shell, Context bar, body, detail drawer; one line naming the analysis Context and Scope ("more in ch 11") | Tell which parts are platform and which are menu |
| 5 | How do platform and menu differ? | Menus sitting on the platform; the five areas (LikeC4 view); the work systems (MARS, CLAS, BRAVO, log development) in one paragraph | Say why a menu need not handle permissions, URLs or Context |
| 6 | How does a screen get its data? | Screen → query declaration → adapter → mock or real server, one request step by step (Mermaid) | Name the layers one request passes, in order |
| 7 | Where is what in the code, and where do I actually work? | Folder map (where you work, where you rarely go, where you must not touch); what `AGENTS.md` files are and how agents work here; this repository vs the in-house assembly repository with the start kit | Know which folder to open first and where real menus get built |
| 8 | Practice: my first menu | Create the practice menu with `pnpm gen:menu` as a `management` page; a capture per step | Create an empty menu and see it on screen |
| 9 | Practice: a query and mock data | Declare a page query, write the menu's own mock rows | Serve rows from mock through a declared query |
| 10 | Practice: table, detail drawer, chart, link | Table and detail drawer on the same screen, a chart above it, a link that opens another menu with the selected equipment | Build a working management screen with a cross-menu link |
| 11 | What did the platform do behind the scenes? | The practice menu revisited with the dev tools (role switch, response scenarios, denied Scope link): permissions and Scope, Context, URLs, then audit and saved views | Know why each platform service exists |
| 12 | Where does the data really come from? | Parser → DB → `platform-api` → adapter; what changes when mock becomes the real server | Place mock, server and DB in one picture |
| 13 | Something does not work. Where do I start? | The layer-by-layer diagnosis order; three failures produced with the dev-tool scenarios, traced | Pick the layer to inspect from a symptom |
| 14 | What should I read next? | Choosing a role; a guided walk through the atlas, INDEX and one contract section; the question → lookup document table; how work flows today (issues and PRs are run by agents; human contribution rules do not exist yet) | Move on to a Part 2 track and open lookup documents alone |

Chapters 8–10 grow one practice menu. Chapters 11 and 13 look at that same menu again.

Practice rules, stated at the top of chapter 8:

- The practice menu is a `management` page. The generator fixes one archetype per menu; a management page holds the table and detail drawer, and the chart sits above the table on the same screen. `overview` is owned by `platform/home` and is not used.
- Practice is never committed. Real screens start from an issue; the practice menu is removed with `pnpm gen:menu --remove <group>`.
- Mock rows use fake equipment IDs that follow the platform rule (letters and digits, 1–10 characters).
- Each practice chapter's finished files live in the Hub (`apps/docs/content/docs/learn/practice/<chapter>/`). Chapter text quotes those files, so the text stays short and the files are what gets checked.
- Whether the practice trips `repo-invariants` (for example the CODEOWNERS line a new group folder needs) is checked when chapter 8 is written; if it does, chapter 8 says what to do.

### Part 2 — role tracks

Only the menu development track is written as chapters (4–6, practice: grow the Part 1 practice menu into an analysis screen with filter bar, drill, workspace panels and saved views).

Every other role gets one page until a person takes the role: platform features, SDK, backend, DB, operations. The page shows who the role exchanges what with (menu ↔ SDK public API, query declaration ↔ server decision, adapter port, migrations) as a diagram, one change that crosses roles (for example, adding one query field), and the reading path into existing documents (atlas, platform `docs/`, `ops/platform-api/docs/release/`). A role page grows into chapters when someone is assigned to that role. Reason: a track nobody follows has no reader to validate it.

### Part 3 — when stuck

- Troubleshooting: the chapter 13 diagnosis order, re-entered by symptom (empty screen, menu missing, permission denied, no data or a wrong time range, broken deep link, red `main`, flaky E2E, failed migration).
- Examples come first from where validation readers ([§5](#5-depth)) actually got stuck. Mining past fixes comes later and classifies by issue body and `area:*` labels, not commit scope: of 789 `fix` commits since 2026-08, 464 carry an issue number in the scope slot. Only causes that recurred three or more times become examples.
- Terms: a short list with the chapter where each first appears. The meaning's source is the platform `GLOSSARY.md`.

The question → lookup document table lives in chapter 14, not here.

### Separate — one-page platform capability summary

Research what platforms and frameworks usually provide, and state in one table what this platform provides or will build. The owner asked for it as its own page; it serves deciding scope and explaining the platform to others more than it serves a junior, so it sits outside the Part 1 flow and chapter 5 only links it.

- Rows: start from the platform's five areas and the groups in `docs/product/platform-requirements.md` §1.1, then add industry rows the platform lacks (i18n, search, feature flags, background jobs, server observability, …). Ordering by a generic framework list alone would hide the platform's distinctive parts (cross-menu links, global Context, time contract, data trust).
- Comparison set: extensible analytics platforms (Superset, Kibana), a micro-frontend shell (single-spa), an internal developer platform (Backstage), enterprise UI (SAP Fiori), an admin framework (Ant Design Pro), one low-code builder (Retool).
- Viewpoints: the platform is both a product people use and a framework (the SDK is part of it) that menus are built on, run on servers. Cover four viewpoints, not only user-facing features: screen features (users), framework (menu developers: registration, extension points, the server API contract that any database or server implementation can meet, data access, permission checks, API tokens for scripts, automation and agents, tools, contract checks, versioning), operations and observability (operators: permissions, audit, usage records, error reports, server observability), deployment and infrastructure (server run configurations, the release unit built outside the company, login integration, edge server, backup and upgrade, CI, network isolation). Data ingestion belongs to the data pipeline, not the framework, and stays out of this page. Work that only the in-house environment can do (company login, deploying to company servers) is marked 사내 몫, separate from what is already built and tested outside.
- Shape: brief, not an explanation. Top: one diagram of what the platform contains, in words or short noun phrases only (menus on top, then screen features, framework, and operations and infrastructure as blocks). Below it: one table grouped by the four viewpoints, with columns item, general meaning (what the item usually means on any platform), on this platform (one short line), who uses it (사용자 / 메뉴 개발자 / 운영자 / 인프라 담당), status (제공 / 일부 제공 / 계획 / 결정 대기 / 사내 몫 / 정하지 않음). An item with no decision yet (for example server observability) stays in the table as 정하지 않음; the gap is part of what the page shows. Then a short "하지 않는 것" table with the reason. Features found in none of the compared products are marked in both the diagram and the table, with a note that "not found" is not "confirmed absent".
- Status follows the platform-requirements wording and links to it.

## 4. Shape of one chapter

1. Title and opening paragraph: the subject and what the chapter covers
2. 학습 목표: two to four lines
3. 먼저 알아 둘 용어: three to five terms
4. Figure or capture, numbered: the shape of the answer first
5. Numbered sections that explain the figure; new terms defined where they appear
6. Why: what breaks without it; the decision's reason (ADR link, abbreviation spelled out)
7. 정리: a numbered summary table
8. 실습: numbered steps
9. 더 읽을거리: one or two lookup documents (atlas first)

A chapter fits in three screens. Split it when longer.

## 5. Depth

### Reader

A junior web developer who has built screens with React and TypeScript and used Node, APIs and SQL, but knows neither this platform nor the semiconductor domain.

- Not explained: React, SQL, Git and other general technology; link out when needed.
- Explained: the basics of a fab and this work (equipment, Lot, Recipe, site), the platform's own concepts (Scope, analysis Context, menu declaration, Page Archetypes) and why they were chosen.

### Where to stop

Write only what survives a refactor: concepts, reasons, flow, responsibility boundaries, folder-level locations. No function-by-function detail, type fields, line-level logic or settings.

Practice chapters are the exception: they give exact commands and files, because a junior must be able to follow them literally. That is why practice is checked automatically ([§8](#8-staying-current)).

### Validation

1. Follow-through: give an agent that has never seen the platform only Part 1 and have it carry out chapters 8–10 literally. Where it gets stuck is what to fix.
2. Explain-back: test a Part 1 reader on chapter 2's goal (explain the platform) and chapter 13's goal (pick a layer from a symptom). For chapter 13, use past fix PRs as the answer key: give only the symptom, ask which layer and folder to inspect first, and compare with what the PR changed.

An agent passes more easily than a person, because it searches the code to fill gaps. During validation it may not open files outside the handbook and the files a chapter tells it to open; it reports the list of files it opened, and any extra file counts as a gap.

Repeat both with the first real new hire.

## 6. Relation to existing documents

- Hub atlas sections stay as they are: the detailed map. Handbook chapters link into them; taught atlas pages link back.
- Hub `guides/` (menu development guide pages) is the closest existing material. Chapter 8–10 practice reuses it; when the chapters exist, decide per page whether the guide stays as lookup or merges into the chapter.
- Platform `docs/guides/first-menu-screen.md` is the source of the chapter 8 command steps and stays in the platform repo; chapter 8 links it pinned by SHA. Its example uses `--page-type overview`, which `menus/AGENTS.md` reserves for `platform/home`; the platform fixes the guide's example when chapter 8 is written.
- Platform `docs/design/guide-doc-map.md` (#1603) first mapped reader paths. When Part 1 exists, the platform moves it to `history/` and points its new-joiner rows (README, `docs/INDEX.md`) at chapter 1.
- Contracts, ADRs, design docs and folder `AGENTS.md` in the platform stay the source of rules.

## 7. Format and publication

- Source: MDX in this repository under a new top-level portal section "배우기" (`apps/docs/content/docs/learn/`), listed first in `meta.json`. Same frontmatter contract, allowlisted components and checks as other pages.
- Diagrams: system and layer pictures (Part 1 chapters 5, 6, 12) reuse views of the LikeC4 platform model (`atlas/models/platform`); the same structure is not drawn twice. Request flow and diagnosis order are Mermaid. Chapter 4's marked-up screen is a raw capture plus a separate SVG annotation layer, so the capture can be retaken without redrawing the marks.
- Captures: stored with the script that retakes them. A capture without a script is not added. Part 1 keeps to about ten captures.
- Evidence: platform documents and code are linked by repository + SHA, as Hub rules require.

## 8. Staying current

| What | When | How |
| --- | --- | --- |
| Explanation still matches the source | Daily | The Hub's daily sync ([ADR-0004](decisions/0004-daily-sync-trigger.md)) lists chapters whose pinned source files changed, as a reference list for the re-verification PR. It is not a gate: contract files change often, and a gate on every change would be ignored |
| Practice still works | Per release | Generate the practice menu at the pinned platform SHA, overlay each chapter's finished files, and run that package's typecheck, lint and test plus the `platform-web` typecheck. No browser run. Same shape as the platform's start-kit `addSecondMenu` check (`tooling/sdk/sdk-kit-check.mjs`) |
| Captures still match the screens | Per release | Rerun the capture scripts and show changed captures |
| Links resolve | Every Hub PR | The Hub's existing link and anchor checks |

The gates are the practice check and the link check. The practice check is built with the pilot chapters.

## 9. Decisions and open items

- Publication: a separate "배우기" section of the Hub portal. Owner decision, 2026-12-02.
- Source location: this repository (MDX). Owner decision, 2026-12-02. Reason: Fumadocs, LikeC4, Mermaid, evidence pinning and daily sync already live here.
- Role of the atlas: the detailed map; the handbook is the learning route through it. Owner decision, 2026-12-02.
- Readers: new developers and future hires, including in-house menu developers in a separate repository. External package-only consumers stay out of scope (platform `guide-doc-map.md` R2/R3 remain deferred).
- Human team contribution rules (issue → PR → review): **Deferred.** The platform's workflow source (`.agents/conductor/`) is written for agent lanes; no human-facing source exists, and the handbook would own a rule by writing one. Reopen when human developers start sending PRs to the platform; create the owning document there first, then explain it here.
- Practice menu archetype: `management`, with the chart on the same screen (from the review of the generator, 2026-12-02). Topic: Open, chosen when chapter 8 is written.
- Chapter 8 reference: this repository with `pnpm gen:menu`. Chapter 7 explains that real in-house menus are built in the in-house assembly repository with the start kit; a start-kit variant of the practice waits until an in-house developer reads the handbook.

## 10. Order of work

1. Pilot: write Part 1 chapters 2, 4 and 9, with chapter 8 kept short in front of 9. Explanation (2), picture-led (4) and the hardest practice step (9). Add the practice check and the "배우기" section with them.
2. Run the [§5](#5-depth) validation; the owner reads the pilot in the portal; confirm the chapter shape.
3. Write the rest of Part 1.
4. Write Part 3 troubleshooting from what validation readers got stuck on.
5. Write the menu development track and the one-page role pages.
6. Research and write the one-page capability summary.
