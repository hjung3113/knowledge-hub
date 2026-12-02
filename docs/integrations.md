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
- The base route is `/docs`. The build exports a static search index at `/api/search`. The browser downloads the index and searches locally (D4).
- Use the Fumadocs neutral theme with Hub-owned evidence and trace tokens. Mapping compatible `@ap/ui` design tokens depends on an owner decision about a shared look.
- Dependencies are pinned by `apps/docs/package-lock.json`; CI `docs-build` runs `npm ci`, build and typecheck.
- LikeC4 (`likec4` 1.61.1, generated React component loaded client-side) and Mermaid (`mermaid` 12.3.0 through the Fumadocs remark integration) render inside the portal; sample pages under `/docs/atlas-samples/`. Models live in `atlas/models/`. Node 22.23.3 or newer is required by the LikeC4 generator.

Official: https://www.fumadocs.dev/docs/next/manual-installation

## GitHub & publishing

The Hub workflow pulls the platform's public `main` anonymously at 03:10 and 15:10 Asia/Seoul. Manual runs can select a merged SHA and request inspection only. The two ticks use the same day's `docs-sync/<date>` branch and rolling PR. Inspection reads an allowlisted repository as Git data. It skips unaffected evidence, holds on missing evidence, and uploads a re-pinned tree when evidence changes. [ADR-0004](decisions/0004-daily-sync-trigger.md)

The publish job validates the artifact and runs all gates before it can push. It appends usage to `sync-journal` before publication gates, updates the day's branch and PR, and closes superseded sync PRs. If the Actions setting blocks PR creation, the step summary contains the compare link. The owner needs to enable PR creation before the first live run. Manual and scheduled verification require the workflow on the default branch. Human approval gates merge.

## Model routing

- Claude defaults to `claude-opus-5-5` (`ANTHROPIC_MODEL`). Messages uses structured drafting, medium effort, a stable system prompt and a server-side fallback on the Opus 5 family. The journal names the answering model and prices the reported fallback iterations.
- OpenAI defaults to `gpt-6.2-sol` (`OPENAI_MODEL`). Responses challenges the proposal claim by claim using strict structured output with `store=false`. The final page labels the independent review and preserves evidence gaps for the human reviewer.
- `EXTERNAL_LLM_ENABLED=false` by default. Calls require `true` and approved, cited source bytes. Committed platform content is classified `public` (D3). In-house menus and company data stay denied.
- A missing Anthropic key skips the stage. A missing OpenAI key allows the Claude draft with every claim marked as lacking independent review. Model usage may be zero when the stage skips or reuses a prior result.
- The [price table](../automation/policy/pricing.json) supplies per-model rates and source dates. An unpriced requested model is refused. Budgets default to USD 200 Anthropic and USD 100 OpenAI per calendar month. Actual provider billing dates are unverified. Set `ANTHROPIC_BILLING_CYCLE_DAY` or `OPENAI_BILLING_CYCLE_DAY` to a confirmed day from 1 to 31. Short months use their last day.
- The all-time development cap is `DEV_SPEND_CAP_USD` (default USD 20; the repository variable overrides it). An owner can remove this cap explicitly with `off` after development. Both monthly limits still apply. Per-call checks reserve input, output, possible cache writes, and the documented Claude fallback. SDK retries are disabled. Attempts without usage retain the reserved cost. A stage the reserve step skipped for budget reports `budget_exceeded`, judged against the journal as the reserve step left it.
- Defaults are up to three new calls per stage per run and 300,000 bytes of serialized evidence per document. `SYNC_MAX_DOCS_PER_RUN` can lower the per-stage limit. Oversized inputs are reported without trimming. Live runs have used the owner's repository secrets since scheduled run 45661101191 (2026-11-25 UTC). Billing reconciliation against the provider consoles is pending. A manual run can opt into `record_provider_fixtures` to capture sanitized exchanges in a separate private artifact.

The spare-credit evidence audit uses the same provider, billing and daily sync settings. Its repository variables are:

| Variable | Default | Purpose |
| --- | --- | --- |
| `SPARE_CREDIT_ENABLED` | `false` | Enable live audits after the owner decides the development cap. Requires `EXTERNAL_LLM_ENABLED=true` and both provider keys |
| `SPARE_MAX_DOCS_PER_RUN` | `2` | Maximum audited docs per run. Can be lowered |
| `SPARE_MAX_USD_PER_RUN` | `15` | Combined reservation cap in USD per audit run |
| `SPARE_HOLDBACK_ANTHROPIC_USD_PER_DAY` | `5` | Anthropic budget set aside in USD for each remaining day in the cycle |
| `SPARE_HOLDBACK_OPENAI_USD_PER_DAY` | `2` | OpenAI budget set aside in USD for each remaining day in the cycle |

## Access control before deploying to a team

The scaffold provides **no authentication**. The chosen setup is a static export on an in-house server that the owner runs (D4, 2026-12-02). Until its access control is verified, no internal material is deployed. A private GitHub repo does not make the deployed URL private.

Split personal vs team vs public publication audience. No cross-workspace document fetching by default.

## Current status checklist

| Integration | Implemented in this draft? |
| --- | --- |
| Fumadocs MDX shell | Yes; lockfile committed, static export (`out/`), build and typecheck in CI |
| Offline doc checking | Yes; MDX gates, repository link checks, contract schemas and snapshot checks ([contracts](contracts.md)) |
| Storybook source collector | Projects a captured index into an offline snapshot. Daily sync carries forward the observed deployment index. |
| AFFiNE read-only MCP | No; optional and deferred |
| Claude/OpenAI document jobs | Implemented with synthetic and reviewed live SDK replay and an append-only usage journal. Enabled by repository variable. Billing reconciliation pending |
| GitHub documentation PR bot | Deterministic inspect and gated publish implemented. Live schedule and GitHub PR creation await verification on the default branch. |
| Auth / deployment | No; in-house static hosting chosen (D4), static export verified locally, owner setup pending |

