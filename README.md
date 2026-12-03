# Knowledge Hub

> **Draft / bootstrap (2026-11-24)** — Personal & team knowledge, UI design-system documentation, and evidence-based AI documentation workflows.

This repository is the **documentation/publishing layer**, not a replacement for the existing product repository or AFFiNE.

## Responsibilities

| System | Source of truth | What lives here |
| --- | --- | --- |
| `hjung3113/analytics-platform` + Storybook | Product code, props, stories, tests, platform contracts, ADRs and guides | Verified Storybook references and SHA-pinned platform docs or links |
| GitHub Issues and Milestones | Product work and status | Direct links. GitHub Projects is optional if needed |
| AFFiNE (optional) | Working notes, whiteboards and discussions | Approved collaboration evidence if needed |
| Knowledge Hub / Fumadocs | Atlas artifacts (C4 models, trace catalog, flows and ERDs) and onboarding guidance | Versioned MDX and reviewed publication workflow |
| AI documentation agent (planned) | No independent source of truth | Evidence collection, drafts, validation, proposed PRs |

**Policy:** No bidirectional sync; no unsupervised overwrite of published docs. Model agreement is not evidence.

## Repository status

- `apps/docs/`: Fumadocs/Next.js documentation portal scaffold.
- `apps/agent/`: prompts and JSON contracts for model drafting and review; the sync and credit-audit automation in `automation/` calls the providers and writes back through reviewable PRs.
- `docs/`: architecture, contracts, integration boundaries, roadmap.
- `.github/workflows/`: offline document checks, the twice-daily docs sync ([ADR-0004](docs/decisions/0004-daily-sync-trigger.md)) and the weekly spare-credit evidence audit (ADR-0003 D6).

The portal includes the Finding atlas and five verified Storybook component reference pages (pinned to `hjung3113/analytics-platform` at `5f443aeff4ab5bba800ba19374b51366f81b370d`), alongside illustrative sample pages under [`apps/docs/content/docs/atlas-samples/`](apps/docs/content/docs/atlas-samples/). The portal has no public deployment yet.

- **Portal sections:** [시작하기](apps/docs/content/docs/getting-started/index.mdx), [플랫폼 기반](apps/docs/content/docs/platform-foundation/index.mdx), [서버와 데이터](apps/docs/content/docs/server-data/index.mdx), [메뉴](apps/docs/content/docs/menus/index.mdx), [기능](apps/docs/content/docs/features/index.mdx), [메뉴 개발 가이드](apps/docs/content/docs/guides/index.mdx), [결정과 운영](apps/docs/content/docs/decisions-operations/index.mdx)
- **Platform map:** [전체 지도](apps/docs/content/docs/getting-started/map.mdx)
- **Finding atlas:** [Overview](apps/docs/content/docs/features/finding/overview.mdx), [Finding trace](apps/docs/content/docs/features/finding/trace.mdx), [Finding status change flow](apps/docs/content/docs/features/finding/flow.mdx), [Finding partial ERD](apps/docs/content/docs/features/finding/erd.mdx), and [Finding components](apps/docs/content/docs/features/finding/components.mdx)
- **Component references:** [`Callout`](apps/docs/content/docs/platform-foundation/design-system/components/callout.mdx), [`DetailDrawer`](apps/docs/content/docs/platform-foundation/design-system/components/detail-drawer.mdx), [`DetailPanelSectionNav`](apps/docs/content/docs/platform-foundation/design-system/components/detail-panel-section-nav.mdx), [`ObjectRow`](apps/docs/content/docs/platform-foundation/design-system/components/object-row.mdx), and [`PermissionBlockedPanel`](apps/docs/content/docs/platform-foundation/design-system/components/permission-blocked-panel.mdx)

## Local preview

Clone the repository, then run the development server:

```bash
cd apps/docs
npm ci
npm run dev
# http://localhost:3000/docs
```

To view the static export the deployment uses, build it and serve `out/`:

```bash
cd apps/docs
npm ci
npm run build
python3 -m http.server 4173 --bind 127.0.0.1 --directory out
# http://127.0.0.1:4173/docs/
```

Node.js 22.23.3 or newer, Next.js 16 and Tailwind CSS 4 are the target baseline. Dependencies are pinned in `apps/docs/package-lock.json`; CI runs `npm ci`, the MDX gate and its tests, build and typecheck.

## Start here

1. [System design](docs/architecture.md)
2. [Visual Developer Atlas scope and owner decisions](docs/decisions/0003-visual-developer-atlas-scope.md)
3. [Daily sync trigger and trust separation](docs/decisions/0004-daily-sync-trigger.md)
4. [Contracts and evidence rules](docs/contracts.md)
5. [Integration and security plan](docs/integrations.md)
6. [Source inventory](docs/sources.md)
7. [Implementation roadmap](docs/roadmap.md)
8. [Working rules for coding agents](AGENTS.md)

### Guiding constraints

- External model APIs may receive only allowlisted sources classified `public`. Company-confidential source code, logs, credentials and workspace data stay excluded.
- Keep `@ap/ui` / `@ap/components` and Storybook in their **existing** repository.
- Default AFFiNE MCP integration is read-only; writing is out of initial scope.
- Every generated factual claim must carry a resolvable source locator and version.
- AI-assisted changes become Git pull requests for human approval, not direct changes to protected documentation.

Deployment target is decided ([ADR-0003](docs/decisions/0003-visual-developer-atlas-scope.md) D4): the owner hosts the static export on an in-house server (owner decision 2026-12-02, replacing Cloudflare Pages and Access). Nothing is deployed yet; the owner sets up the host, and access control is checked before internal docs are served. The license remains **undecided**; this private repository has no license grant.
