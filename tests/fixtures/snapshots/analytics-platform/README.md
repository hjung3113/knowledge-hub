# Analytics Platform snapshots

These fixtures describe `hjung3113/analytics-platform` at `5f443aeff4ab5bba800ba19374b51366f81b370d`. The validator reads the committed snapshots locally.

- **Storybook** — The Pages URL in the header is mutable. The preserved [raw v5 index](storybook-index.raw.json) and GitHub Pages deployment ID `8030789776` record the index fetched at `2026-11-24T15:04:24Z`. For updates, verify the deployment SHA separately because the index has no revision field. Preserve the exact fetched bytes, record their SHA-256 and project `id`, `type` and `title` for each entry in ID order.
- **Endpoints** — Read `packages/sdk/contract-schemas/endpoints.json` with `git show <sha>:<path>`. Keep the endpoint IDs, menu IDs and permissions.
- **DB tables** — List `apps/platform-api/src/db/schema` at the pinned SHA and read its TypeScript files with `git show <sha>:<path>`. Extract the Drizzle `pgSchema(...).table('name', ...)` declarations with the schema name, table name and line locator. This snapshot covers those declarations. Views, enums and migration-only objects require separate evidence.

Record each snapshot's kind, repository, revision, locator and entry count. When updating the revision, update the contract fixtures that cite it and run the offline checks.
