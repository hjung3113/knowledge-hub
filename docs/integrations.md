# Integration and Security Plan (Draft)

## Existing React UI platform + Storybook

Keep existing `@ap/ui`, `@ap/components` and Stories in the source repository. Do not migrate or duplicate them here. Inventory: [sources.md](sources.md).

1. The platform runs **Storybook 10.6.7** (`@storybook/react-vite`, `@storybook/addon-docs`) in `tooling/storybook`. It has no `@storybook/addon-mcp` and no component manifest; do not plan on Storybook 11 features until the platform upgrades.
2. Props tables are generated in Storybook from SDK TypeScript (`react-docgen-typescript`). Knowledge Hub links to those pages instead of re-rendering props.
3. For unattended CI: validate Story IDs against the deployed `index.json` (v5) and read source from a Git snapshot at a pinned SHA. No live dev server.
4. Link to the deployed Storybook build (`https://hjung3113.github.io/analytics-platform/storybook/`); the URL includes the Story ID.

## AFFiNE self-hosted

Current state ([sources](sources.md#affine-self-hosted)): version 0.27.4 pinned on the desktop host, reached over Tailscale; the workspace holds a one-way snapshot of the platform docs and an issue board. Access today is the community `affine-mcp-server` 3.15.0 over stdio with admin credentials kept on the desktop host.

Implications:

1. Repo documents mirrored in AFFiNE are copies. A collector reads them from Git at a SHA, not from AFFiNE.
2. AFFiNE is a source only for material that exists nowhere else (notes, whiteboards, the issue board if it diverges from GitHub).
3. The official workspace MCP endpoint (`POST {AFFINE_BASE_URL}/api/workspaces/{workspace-id}/mcp`, `doc_search` and `read_document`) is documented upstream but untested on 0.27.4. Test `tools/list` before designing on it.
4. The current access path uses admin credentials. A collector needs a read-only, workspace-scoped credential first; do not reuse the importer's.
5. Do not upgrade AFFiNE for MCP features without checking the community server still syncs.

**Do not use write credentials in P0/P1.**

Official: https://getaffineapp.com/mcp

## Fumadocs

- Use standalone Next.js application under `apps/docs`, not a migration of the existing React/Vite app.
- Build static, versioned content from MDX files within `apps/docs/content/docs`.
- Base route is `/docs`. The initial scaffold disables search until an actual index and server endpoint exist.
- Use Fumadocs UI components as the initial visual grammar; later map to compatible `@ap/ui` design tokens, without directly importing a browser-only package into SSR.
- Dependencies are pinned by `apps/docs/package-lock.json`; CI `docs-build` runs `npm ci`, build and typecheck.

Official: https://www.fumadocs.dev/docs/next/manual-installation

## GitHub & publishing

Connector reads only allowlisted repositories/ref-specific files and diffs. Agent PR writes are constrained to documentation paths on an unprotected feature branch. User approval and standard checks gate merge. Webhook verification requires HMAC/signature verification, rate limits and idempotency.

## Model routing

- Claude: multi-file code or design comprehension, structured first draft.
- OpenAI: independent evidence challenge, inconsistencies, taxonomy, rewrite quality.
- Never use multi-model agreement as a fact proof.
- Default `EXTERNAL_LLM_ENABLED=false`; actual external calls require a classification allowlist and work-item approval.
- Internal/restricted content must stay with on-prem/offline processing, not be redacted after upload.

## Access control before deploying to a team

The scaffold provides **no authentication**. If docs include internal project information, protect the application at the identity-aware reverse proxy or implement server-side auth first. A private GitHub repo does not make the deployed URL private.

Split personal vs team vs public publication audience. No cross-workspace document fetching by default.

## Current status checklist

| Integration | Implemented in this draft? |
| --- | --- |
| Fumadocs MDX shell | Yes; lockfile committed, build and typecheck in CI |
| Offline doc checking | Yes |
| Storybook source collector | No; inventory done ([sources.md](sources.md)), collector not built |
| AFFiNE read-only MCP | No; workspace endpoint/credentials not configured |
| Claude/OpenAI document jobs | No; keys and approval policy not configured |
| GitHub documentation PR bot | No |
| Auth / RBAC / public deployment | No |

