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
- `apps/agent/`: documentation agent interface **specification**; provider calls and GitHub write-back are not implemented yet.
- `docs/`: architecture, contracts, integration boundaries, roadmap.
- `.github/workflows/`: lightweight offline document checks.

The portal includes the Finding atlas and five verified Storybook component reference pages (pinned to `hjung3113/analytics-platform` at `5f443aeff4ab5bba800ba19374b51366f81b370d`), alongside illustrative sample pages under [`apps/docs/content/docs/atlas-samples/`](apps/docs/content/docs/atlas-samples/). The portal has no public deployment yet.

- **Finding atlas:** [Analytics Platform atlas](apps/docs/content/docs/system-atlas/platform.mdx), [Finding trace](apps/docs/content/docs/features/finding/index.mdx), [Finding status change flow](apps/docs/content/docs/flows/finding-status-change.mdx), and [Finding partial ERD](apps/docs/content/docs/data-apis/finding-erd.mdx)
- **Component references:** [`Callout`](apps/docs/content/docs/design-system/components/callout.mdx), [`DetailDrawer`](apps/docs/content/docs/design-system/components/detail-drawer.mdx), [`DetailPanelSectionNav`](apps/docs/content/docs/design-system/components/detail-panel-section-nav.mdx), [`ObjectRow`](apps/docs/content/docs/design-system/components/object-row.mdx), and [`PermissionBlockedPanel`](apps/docs/content/docs/design-system/components/permission-blocked-panel.mdx)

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

Deployment target is decided ([ADR-0003](docs/decisions/0003-visual-developer-atlas-scope.md) D4): a static export on Cloudflare Pages behind Cloudflare Access with an email allowlist. Nothing is deployed yet; the owner's account setup and the Access check come first. The license remains **undecided**; this private repository has no license grant.
