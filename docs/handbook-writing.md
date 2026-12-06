# Writing the handbook

Rules for every page in the learning handbook ("배우기" section, `apps/docs/content/docs/learn/`) and for the one-page platform summary. Why the handbook exists and what it contains: [handbook.md](handbook.md) and [ADR-0005](decisions/0005-learning-handbook.md).

## 1. Stance

Write as if you sat next to a junior developer who knows nothing about this platform and taught it yourself. Before writing a page, ask: what would I show them first, in what order, and what would they need to see on the screen before the words make sense? The atlas and the platform docs answer "where is it"; the handbook answers "what is this and how does it fit", in order.

## 2. Order and showing

1. **One path, in order.** Each chapter builds on the previous one. Do not refer forward except to say "Nth chapter covers this".
2. **Show, then explain.** A capture or diagram comes first. The text then walks through it in order, part by part, using the figure's numbers. Every chapter has at least one figure. Reason: a reader who sees the screen first understands the words; the owner confirmed this as the part that works.
3. **One running example.** Part 1 grows one practice menu from start to finish; no new example per chapter.
4. **Why after what.** After showing how something works, show what breaks without it, then link the decision record (ADR) for the reason.

## 3. Register and words

1. **Textbook register.** Write like a book that teaches a programming language, not like a chat. Chapter titles name the subject ("4장. 화면의 구성"). Sections are numbered (4.1, 4.2). Figures, examples and tables are numbered (그림 4-1, 예제 4-1, 표 4-1) and the text refers to them by number. The first paragraph says what the chapter covers.
2. **One ending.** Body text uses the 한다체 plain written form throughout ("~한다", "~이다"). No conversational endings ("~요", "~거예요", "~했죠?"). Practice steps are instructions in the same form ("메뉴를 연다").
3. **Words anyone understands.** Use full, ordinary words that a reader from outside this team understands. Do not abbreviate, compress several ideas into one coined phrase, or use team shorthand ("칸", "조각", "선언 한 장"). Check domain terms against the platform's `GLOSSARY.md`.
4. **Code names once.** When code or docs use another name, give the plain name first and the code name once in parentheses: "메뉴 목록(코드에서는 사이드바, sidebar)". Then keep the plain name.
5. **Spell out abbreviations** on first use in each chapter (ADR, SSO, VOC, OIDC).

## 4. Shape of one chapter

1. Title and opening paragraph: the subject and what the chapter covers
2. 학습 목표: two to four lines ("~을 설명할 수 있다")
3. 먼저 알아 둘 용어: three to five terms the chapter relies on, one sentence each
4. A numbered figure or capture: the shape of the answer first
5. Numbered sections that walk through the figure; a term new to the chapter is defined where it first appears. A section may end with a folded `<details>` block titled 「코드로 보기: …」 holding the real code for that step, pinned by `SourceRef` ([handbook.md §5](handbook.md#where-to-stop))
6. Why: what breaks without it; the ADR link
7. 정리: a numbered summary table
8. 메뉴 개발자 체크리스트: a `Callout` with what the menu writes (`- [ ]` items) and what the platform does so the menu does not build it
9. 실습: numbered steps (practice rules: [handbook.md §3](handbook.md))
10. 더 읽을거리: one or two lookup documents, atlas first

A chapter's unfolded text fits in three screens. Split it when longer.

## 5. Facts

1. **Own no rule.** Link contracts and rules to their source, pinned by SHA. A copied rule drifts.
2. **Every claim has a source.** Statuses come from the platform's `docs/product/platform-requirements.md` wording; features come from ADRs, code or release notes. When unsure whether something is built, check the code or say it is unconfirmed; never guess.
3. **"Not found" is not "absent".** Research that did not find something says so.

## 6. Captures and diagrams

1. Desktop only, 1440×900, from the real app on mock data. Caption names the menu path and the figure number.
2. Raw capture plus a separate SVG overlay (outlined regions, numbered pins, a legend), so a re-capture keeps the annotations. In MDX this is `<Shot src="/learn/<chapter>/<name>.jpg" width height label alt marks>` with the caption as children. `marks` is `box <plat|menu|slot|hl> x y w h; pin <1-99> cx cy` in the capture's pixels; `check:mdx` rejects marks outside the capture. Legend swatches are `<Mark kind>` followed by visible text.
3. Each capture has an entry in `apps/docs/scripts/handbook-captures.mjs` that retakes it from a running platform (`pnpm dev`): `PLATFORM_ORIGIN=http://127.0.0.1:5173 node scripts/handbook-captures.mjs [name ...]`, with `CHROMIUM_PATH` set when Playwright has no bundled browser. After a retake, look at the image and move any mark whose target moved.
4. Real versus sample menus. HW Time (`menus/mars/hw-time`) is the one menu ported from an existing system; every other menu screen is a sample that verifies platform functions, and real menus are built in-house. Show how people work only on HW Time and on platform functions (VOC, Task, survey, notices, operations console). When a platform function appears only on a sample menu, label that screen 시연용 and describe the function, not the menu's use.
5. Equipment and other IDs in captures and examples are fake and follow the platform's ID rule. Never show a real equipment ID.
6. Diagrams use LikeC4 views already in the hub where one fits, Mermaid otherwise. Layer pictures such as the summary's map use `<Tier tone>` and `<TierGroup title>` around plain lists.

## 7. The one-page platform summary

1. **Brief, not an explanation.** Top: one diagram of what the platform contains, in words or short noun phrases only. Below it: one table, then a short "하지 않는 것" table with the reason for each.
2. **Four viewpoints.** The platform is both a product people use and a framework (the SDK is part of it) that menus are built on and that runs on servers. Cover:
   - screen features (users)
   - framework (menu developers): registration, extension points, the server API contract that any database or server implementation can meet, data access, permission checks, API tokens for scripts, automation and agents, tools, contract checks, versioning
   - operations and observability (operators): permissions, audit, usage records, error reports, server observability
   - deployment and infrastructure: server run configurations, the release unit, login integration, edge server, backup and upgrade, CI, network isolation

   Data ingestion belongs to the data pipeline, not the framework, and stays off this page.
3. **Table columns:** item; general meaning (what the item usually means on any platform, not what this platform does); on this platform (one short line); who uses it (사용자 / 메뉴 개발자 / 운영자 / 인프라 담당); status (제공 / 일부 제공 / 계획 / 결정 대기 / 사내 몫 / 정하지 않음).
4. **Separate in-house work.** "제공" means built and tested outside the company. "사내 몫" is work only the in-house environment can do (company login, deploying to company servers). An item with no decision stays in the table as "정하지 않음"; showing the gap is part of the page's job.
5. **Mark what others lack.** Features not found in the compared products' official docs (Superset, Kibana, single-spa, Backstage, SAP Fiori, Ant Design Pro, Retool) are marked in the diagram and the table, with the research date and the "not found is not absent" note.

## 8. Review

Before writing a batch of pages, publish one sample page as an Artifact link and get the owner's confirmation (the owner often reads on mobile). A change to these rules goes into this file in the same PR as the pages that needed it.
