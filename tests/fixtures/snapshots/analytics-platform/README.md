# Analytics Platform snapshots

These fixtures describe `hjung3113/analytics-platform` at `5f443aeff4ab5bba800ba19374b51366f81b370d`. The validator reads the committed snapshots locally.

- **Storybook** — Take the deployed Storybook v5 `index.json` from the URL in the header. Confirm the Pages deployment SHA separately because the index has no revision field. Keep `id`, `type` and `title` for each entry.
- **Endpoints** — Read `packages/sdk/contract-schemas/endpoints.json` with `git show <sha>:<path>`. Keep the endpoint IDs, menu IDs and permissions.
- **DB tables** — List `apps/platform-api/src/db/schema` at the pinned SHA and read its TypeScript files with `git show <sha>:<path>`. Extract the Drizzle `pgSchema(...).table('name', ...)` declarations with the schema name, table name and line locator. This snapshot covers those declarations. Views, enums and migration-only objects require separate evidence.

Record each snapshot's kind, repository, revision, locator and entry count. When updating the revision, update the contract fixtures that cite it and run the offline checks.
