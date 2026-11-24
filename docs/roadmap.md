# Build Plan / Backlog (Draft v0.2)

Priority is measured by verified documentation quality, not API credit consumption.

## P0 — First commit / reproducible preview

- [x] Bootstrap private `knowledge-hub` repository.
- [x] Define ownership, architecture, provenance and access boundaries.
- [x] Create a small Fumadocs docs portal source scaffold.
- [x] Commit JSON proposal contract and lightweight offline tests.
- [x] Run `npm install` in `apps/docs`, commit a lockfile and confirm `npm run build` (Next 16.4.6, Fumadocs 16.19.7; CI `docs-build` job).
- [ ] Configure a preview URL protected by authentication **before** internal docs appear on it.
- [x] Inventory actual Storybook version, sources, IDs and component coverage in the existing source repository ([sources.md](sources.md)).
- [ ] Test official AFFiNE read-only MCP `tools/list` against the intended self-hosted workspace.
- [ ] Decide which source repositories/documents can legally be sent to external APIs.

Exit gate: local docs preview renders; minimal checks run; no unreviewed product claims in published pages.

## P1 — Five real components

- [ ] Choose **five real** components with stories (tree, chart, filters, etc. only if they actually exist).
- [ ] Export source bundle: git revision + code + Story IDs + hashes + classification.
- [ ] Implement schema validation and source-ref resolution before calling an LLM.
- [ ] Implement Claude draft adapter with structured output and provider usage journal.
- [ ] Implement independent OpenAI claim review adapter; report missing evidence.
- [ ] Implement deterministic JSON-to-MDX renderer (approved components only).
- [ ] Build/link validation + proposed GitHub PR (no direct main write).
- [ ] Reject deliberately fabricated prop and non-existent story ID in tests.

Exit gate: five accurate component pages, each reviewable against current source, and one generated PR passes checks.

## P2 — Continuous documentation maintenance

- [ ] Diff-driven impact map: changed component/file -> affected docs.
- [ ] AFFiNE decision/meeting summary -> proposed ADR, with approval.
- [ ] Documentation drift report with evidence, stale docs and a ranked backlog.
- [ ] Model cost/quality dashboard and quota enforcement.
- [ ] Optional limited worker/API only after job volume justifies it.

## P3 — Optional expansion

- [ ] Approved-doc cross-project search and citation-based Q&A.
- [ ] Pattern gallery with screenshots or embedded Storybook previews.
- [ ] Rich UX recipes and scenario-based documentation.
- [ ] AFFiNE write experiment only after version and permission verification.

## Deferred / rejected for the initial phase

- Autonomous publishing, unrestricted AFFiNE write, full two-way sync.
- RAG / vector database without a demonstrated retrieval requirement.
- Multi-agent orchestration, event bus and always-on scheduler before a successful P1 run.
- Duplicating the platform's UI components or replatforming its frontend.

## Backlog issue templates (to create once P0 validates)

1. Storybook inventory and source classifier.
2. Fumadocs preview build/lockfile and auth gateway.
3. One verified document generation workflow.
4. Negative test for false claims and leaking source.

