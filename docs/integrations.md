# Integration and Security Plan (Draft)

## Existing React UI platform + Storybook

Keep existing `@ap/ui`, `@ap/components` and Stories in the source repository. Do not migrate or duplicate them here. Inventory: [sources.md](sources.md).

1. The platform runs **Storybook 10.6.7** (`@storybook/react-vite`, `@storybook/addon-docs`) in `tooling/storybook`. It has no `@storybook/addon-mcp` and no component manifest; do not plan on Storybook 11 features until the platform upgrades.
2. Props tables are generated in Storybook from SDK TypeScript (`react-docgen-typescript`). Live props stay in Storybook; the Hub shows a pinned, snapshot-rendered props list for documented components and links to Storybook.
3. For unattended CI: validate Story IDs against the deployed `index.json` (v5) and read source from a Git snapshot at a pinned SHA. No live dev server.
4. Storybook SourceRefs link to the deployed build by Story ID and show the separate source SHA used for verification. The deployed URL follows the live build.

## AFFiNE self-hosted

Current state ([sources](sources.md#affine-self-hosted)): version 0.27.4 pinned on the desktop host, reached over Tailscale; the workspace holds a one-way snapshot of the platform docs and an issue board. Access today is the community `affine-mcp-server` 3.15.0 over stdio with admin credentials kept on the desktop host.

Implications:

1. Repo documents mirrored in AFFiNE are copies. A collector reads them from Git at a SHA, not from AFFiNE.
2. AFFiNE is optional ([ADR-0003](decisions/0003-visual-developer-atlas-scope.md)). It is a source only for material that exists nowhere else (notes, whiteboards). Work status lives in GitHub issues and milestones (D5).
3. The official workspace MCP endpoint (`POST {AFFINE_BASE_URL}/api/workspaces/{workspace-id}/mcp`, `doc_search` and `read_document`) is documented upstream but untested on 0.27.4. Test `tools/list` before designing on it; this is deferred until an approved collaboration-only source is needed ([roadmap](roadmap.md#deferred--not-implemented)).
4. The current access path uses admin credentials. A collector needs a read-only, workspace-scoped credential first; do not reuse the importer's.
5. Do not upgrade AFFiNE for MCP features without checking the community server still syncs.

**Do not use write credentials in P0/P1.**

Official: https://getaffineapp.com/mcp

## Fumadocs

- Use standalone Next.js application under `apps/docs`, not a migration of the existing React/Vite app.
- Build static, versioned content from MDX files within `apps/docs/content/docs`.
- Base route is `/docs`. Search stays disabled: the decided deployment is a static export (D4; nothing is deployed yet), so there is no server search endpoint. A static index is a later option.
- Use the Fumadocs neutral theme with Hub-owned evidence and trace tokens. Mapping compatible `@ap/ui` design tokens depends on an owner decision about a shared look.
- Dependencies are pinned by `apps/docs/package-lock.json`; CI `docs-build` runs `npm ci`, build and typecheck.
- LikeC4 (`likec4` 1.61.1, generated React component loaded client-side) and Mermaid (`mermaid` 12.3.0 through the Fumadocs remark integration) render inside the portal; sample pages under `/docs/atlas-samples/`. Models live in `atlas/models/`. Node 22.23.3 or newer is required by the LikeC4 generator.

Official: https://www.fumadocs.dev/docs/next/manual-installation

## GitHub & publishing

The Hub workflow pulls the platform's public `main` anonymously at 03:10 and 15:10 Asia/Seoul. Manual runs can select a merged SHA and request inspection only. The two ticks use the same day's `docs-sync/<date>` branch and rolling PR. Inspection reads an allowlisted repository as Git data. It skips unaffected evidence, holds on missing evidence, and uploads a re-pinned tree when evidence changes. [ADR-0004](decisions/0004-daily-sync-trigger.md)

The publish job validates the artifact and runs all gates before it can push. It only updates the day's branch and PR and closes superseded sync PRs. If the Actions setting blocks PR creation, the step summary contains the compare link. The owner needs to enable PR creation before the first live run. Manual and scheduled verification require the workflow on the default branch. Human approval gates merge.

## Model routing

- Claude: multi-file code or design comprehension, structured first draft.
- OpenAI: independent evidence challenge, inconsistencies, taxonomy, rewrite quality.
- Never use multi-model agreement as a fact proof.
- Default `EXTERNAL_LLM_ENABLED=false`. Committed `analytics-platform` content is classified `public` (D3); in-house menus and company data stay denied. The owner allowed enabling calls for those sources at the start of P1; each call still needs `EXTERNAL_LLM_ENABLED=true`, a configured key and a passing per-bundle classification gate. Development spend stays under USD 20.
- Budgets per billing cycle: Anthropic USD 200, OpenAI USD 100 (D6); the usage journal is the record of spend.
- Internal/restricted content must stay with on-prem/offline processing, not be redacted after upload.

## Access control before deploying to a team

The scaffold provides **no authentication**. The chosen setup is a static export on Cloudflare Pages behind Cloudflare Access with an email allowlist (D4); the owner sets up the account. Until Access is verified, no internal material is deployed. A private GitHub repo does not make the deployed URL private.

Split personal vs team vs public publication audience. No cross-workspace document fetching by default.

## Current status checklist

| Integration | Implemented in this draft? |
| --- | --- |
| Fumadocs MDX shell | Yes; lockfile committed, static export (`out/`), build and typecheck in CI |
| Offline doc checking | Yes; MDX gates, repository link checks, contract schemas and snapshot checks ([contracts](contracts.md)) |
| Storybook source collector | Projects a captured index into an offline snapshot. Daily sync carries forward the observed deployment index. |
| AFFiNE read-only MCP | No; optional and deferred |
| Claude/OpenAI document jobs | No; classification decided (D3), enablement allowed for `public` sources, keys not configured |
| GitHub documentation PR bot | Deterministic inspect and gated publish implemented. Live schedule and GitHub PR creation await verification on the default branch. |
| Auth / deployment | No; Cloudflare Pages + Access chosen (D4), static export verified locally, owner setup pending |

