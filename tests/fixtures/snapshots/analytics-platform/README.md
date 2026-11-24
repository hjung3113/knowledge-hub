# Analytics Platform snapshot fixtures

These fixtures describe `hjung3113/analytics-platform` at `5f443aeff4ab5bba800ba19374b51366f81b370d`. They stay frozen for contract unit tests (`scripts/validate_contracts.py` and `tests/test_validate_contracts.py`). The full refreshable snapshot set lives in `atlas/snapshots/analytics-platform/`.

- **Git tree (`git-tree.json`)** — Trimmed subset (6 entries: cited schema/endpoint/migration/route files, 1 binary capture, and 1 symlink) from `git ls-tree` + `git cat-file --batch` with blob IDs, byte sizes, SHA-256 hashes, symlink/binary flags, and text line counts.
- **Routes (`routes.json`)** — Trimmed subset (13 Finding-related Fastify route entries) extracted from `apps/platform-api/src/modules/**` with HTTP method, path, file, and line range.
- **DB views (`db-views.json`)** — Postgres views (`CREATE [OR REPLACE] VIEW`, honoring `DROP VIEW`) extracted from `apps/platform-api/migrations/*.sql`, currently containing `core.entity_links_app`.
- **Storybook (`storybook-index.json`)** — The Pages URL in the header is mutable. The preserved [raw v5 index](storybook-index.raw.json) and GitHub Pages deployment ID `8030789776` record the index fetched at `2026-11-24T15:04:24Z`. For updates, verify the deployment SHA separately because the index has no revision field. Preserve the exact fetched bytes, record their SHA-256 and project `id`, `type` and `title` for each entry in ID order.
- **Endpoints (`endpoints.json`)** — Read `packages/sdk/contract-schemas/endpoints.json` with `git show <sha>:<path>`. Keep the endpoint IDs, menu IDs and permissions.
- **DB tables (`db-tables.json`)** — List `apps/platform-api/src/db/schema` at the pinned SHA and read its TypeScript files with `git show <sha>:<path>`. Extract the Drizzle `pgSchema(...).table('name', ...)` declarations with the schema name, table name and line locator. Views, enums and migration-only objects require separate evidence.
- **Component props (`component-props.json`)** — Trimmed subset (2 components, 4 declared props) parsed from `packages/sdk/{ui,components}/src/**/*.tsx` with the TypeScript parser only (`ts.createSourceFile`, no type-checking or execution) via Node over `git show <sha>:<path>`.

Record each snapshot's kind, repository, revision, locator and entry count. When updating the revision, update the contract fixtures that cite it and run the offline checks.
