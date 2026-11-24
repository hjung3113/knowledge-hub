# Source Inventory (snapshot)

Facts below were read from the source, not inferred. Re-check them against the current SHA before relying on them; counts drift as stories are added.

Snapshot: `hjung3113/analytics-platform` @ `0e7e2a4473893969f57fe366bc60d09d9bb79322` (2026-11-24) and the deployed Storybook `index.json` on the same day.

## analytics-platform

| Item | Value |
| --- | --- |
| Repository visibility | **public** on GitHub |
| SDK packages documented in Storybook | `@ap/ui`, `@ap/components` (`packages/sdk/ui`, `packages/sdk/components`) |
| Storybook | 10.6.7, `@storybook/react-vite`, addons: `@storybook/addon-docs` only |
| Storybook location | `tooling/storybook` (`.storybook/main.ts`, stories in `src/**`) |
| Props source | `react-docgen-typescript` over `packages/sdk/{ui,components}/src/**/*.tsx`, Radix and DOM props filtered |
| Deployed build | `https://hjung3113.github.io/analytics-platform/storybook/` (GitHub Pages workflow `pages.yml`) |
| Story ID manifest | `https://hjung3113.github.io/analytics-platform/storybook/index.json` (index v5) |
| MCP / component manifest | none (`@storybook/addon-mcp` not installed) |
| Docs language | Korean titles; Story IDs are derived from Korean titles (e.g. `기초-색--docs`) |

### Coverage (deployed index, 2026-11-24)

424 entries: 305 stories, 119 docs pages. Docs pages by top-level group:

| Group | Docs pages |
| --- | --- |
| 표시 | 25 |
| 폼 | 16 |
| 페이지·작업 영역 | 16 |
| 떠 있는 표면 | 11 |
| 표 데이터 | 8 |
| 조회·필터 | 8 |
| 데이터 시각화 | 8 |
| 저장된 뷰 | 7 |
| 셸·패널 | 7 |
| 기초 | 5 |
| 템플릿 | 5 |
| 행렬 | 3 |

Storybook already has its own coverage page (`기초/문서 범위`, `tooling/storybook/src/foundations/coverage.mdx`) that lists SDK exports without their own page and why. Treat it as the coverage authority; Knowledge Hub does not keep a second list.

### What this means for Knowledge Hub

- Component props, states and live examples are already published in Storybook. Knowledge Hub pages link to them by Story ID and add what Storybook does not hold: when to choose a component, cross-component patterns, and decisions.
- A collector can validate Story IDs offline-friendly by fetching `index.json` once per job and pinning the Git SHA for source excerpts.

## analytics-platform documents

Snapshot: `5f443aeff4ab5bba800ba19374b51366f81b370d` (2026-11-24). The platform repository is already the source of truth for its written documentation, in Korean. Knowledge Hub does not re-author these; it may publish or link them.

| Path | Content | `.md` files |
| --- | --- | --- |
| `docs/INDEX.md` | entry point, reading paths by role and task | 1 |
| `docs/adr/` | decisions (`docs/adr/README.md` index, `history/` for imported projects) | 268 |
| `docs/contract/` | platform UI contract: kernel, components, chart, layout, cross-menu links | 6 |
| `docs/architecture/` | architecture, data contract, backend, `platform-api` | 34 |
| `docs/design/` | screen and feature designs | 38 |
| `docs/product/` | requirements, domain menus, existing systems | 28 |
| `docs/integration/` | in-house rollout, real-server checklist, HTTP adapter | 18 |
| `docs/guides/` | developer guides (`first-menu-screen.md`, `standalone-start-kit.md`) | 2 |
| `docs/user-guide/` | end-user manual (`features/manual.md`, `history/`) | 2 |
| `docs/research/`, `docs/reviews/`, `docs/overview/`, `docs/agents/` | research notes, reviews, overview, agent operations | 26 |
| `GLOSSARY.md`, `DESIGN.md` (root) | domain terms; visual rules with token sources | — |

Existing checks and tooling in the platform repository:

- `pnpm docs:links` checks internal document links and ADR topics (`.github/scripts/check-doc-links.mjs`, `check-adr-topics.mjs`).
- Document ownership and status labels: `docs/AGENTS.md`.
- AI documentation review already runs through subscription coding agents dispatched by Orca, not API keys: the `doc-steward` agent checks new terms against `GLOSSARY.md` and audits release docs; reviewer agents check PRs.
- Design tokens: `packages/sdk/ui/src/styles/` (`platform-tokens.css`, `theme.css`, `themes.css`, `semantic.css`) and `packages/sdk/ui/src/theme/theme-tokens.json`.
- Publishing: one GitHub Pages artifact holds the intro site (`site/`, root, paused by the owner since 2026-11-15) and Storybook (`/storybook/`).
- Mermaid appears in 2 platform documents.

## AFFiNE self-hosted

Source: operator notes of 2026-11-23/24, not re-verified for this inventory.

| Item | Value |
| --- | --- |
| Version | 0.27.4, pinned (0.27.5-beta changed sync and broke the MCP server below) |
| Host | desktop host, WSL Docker; reached over Tailscale HTTPS (`tailscale serve`) |
| Workspace | "Analytics Platform" |
| Content | a **one-way snapshot** of the platform repository documents (folders 00–07) and an open-issue board database. Edits in AFFiNE do not flow back; the repository stays the source of truth |
| MCP access | community `affine-mcp-server` 3.15.0 over stdio, run on the desktop host by the importer; admin credentials stay on that host. The official workspace MCP endpoint has not been tested on 0.27.4 |
| AI | copilot with BYOK enabled server-side; key entered by the owner in workspace settings |

## Source scope

`hjung3113/analytics-platform` is the only product source inventoried and the only one in scope. Another local project, `context_recognized_parser`, loads the data the platform consumes; it is noted here as a data dependency of the platform, not as a collection source. Collecting from any other repository is not implemented and needs an owner decision on scope and on the data classification of that repository first.

## External-model classification (D3)

The owner classified committed `analytics-platform` content as `public`. In-house menus and company data outside the repository are excluded and remain default-denied. P0 has no provider calls. At the start of P1 the owner allowed `EXTERNAL_LLM_ENABLED=true` for these sources; no key is configured yet. [ADR-0003, D3](decisions/0003-visual-developer-atlas-scope.md#d3--external-llm-classification)
