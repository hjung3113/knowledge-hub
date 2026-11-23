# Integration and Security Plan (Draft)

## Existing React UI platform + Storybook

Keep existing `@ap/ui`, `@ap/components` and Stories in the source repository. Do not migrate or duplicate them here.

1. Inspect **actual** Storybook version and source paths (not inferred from old documents).
2. If on Storybook 11 and compatible: prefer official Skills for shell-capable coding agents. For remote tool invocation, consider `@storybook/addon-mcp`; its MCP endpoint is served by the running Storybook dev server and documentation tools require the component manifest.
3. For unattended CI: prefer Git snapshots and an exported manifest over a live development server.
4. Validate each Story ID against an actual manifest and link to a stable deployed Storybook build, if permitted.

Official: https://storybook.js.org/docs/11/ai/reference/mcp-server

## AFFiNE self-hosted

The official AFFiNE MCP endpoint is workspace-scoped and read-only by default:

~~~text
POST {AFFINE_BASE_URL}/api/workspaces/{workspace-id}/mcp
Authorization: Bearer <workspace-scoped-credential>
~~~

Initial tools: `doc_search` and `read_document`. Search includes Edgeless canvas text, but do not assume it exports whiteboard geometry, images, arbitrary blocks, or full layout.

**Do not use write credentials in P0/P1.** Official `create_document`/`update_document` availability is build-dependent (development/canary as of 2026-10-26). Community GraphQL-based write bridges are optional experiments with separate compatibility/security reviews.

Official: https://getaffineapp.com/mcp

## Fumadocs

- Use standalone Next.js application under `apps/docs`, not a migration of the existing React/Vite app.
- Build static, versioned content from MDX files within `apps/docs/content/docs`.
- Base route is `/docs`. The initial scaffold disables search until an actual index and server endpoint exist.
- Use Fumadocs UI components as the initial visual grammar; later map to compatible `@ap/ui` design tokens, without directly importing a browser-only package into SSR.
- Test the pinned dependencies/build before public deployment (no lockfile in P0).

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
| Fumadocs MDX shell | Source files added, dependency build still needs verification |
| Offline doc checking | Yes |
| Storybook source collector | No; source repo/version inspection needed |
| AFFiNE read-only MCP | No; workspace endpoint/credentials not configured |
| Claude/OpenAI document jobs | No; keys and approval policy not configured |
| GitHub documentation PR bot | No |
| Auth / RBAC / public deployment | No |

