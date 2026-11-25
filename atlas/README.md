# Visual Developer Atlas

The Finding atlas traces `/flow/findings` and its three Finding REST operations at a fixed platform revision.

1. Review pinned Git ranges and snapshot locators in [specs](specs/finding.json).
2. Export the [bundle](bundles/finding.json) from a local platform clone. The collector hashes exact Git ranges and canonical snapshot entries.
3. Update the [catalog](catalog/finding.json) with evidence-backed relationships and reasons for unknown entries. Use catalog IDs and edges in the [platform model](models/platform/platform.c4). Keep the static list below each diagram in sync with its view.
4. Update the portal references from the bundle. The docs gate checks feature pages and their declared companion pages against the pinned bundle.

## Add a feature page

1. Create a reviewed `atlas/specs/<feature>.json` using the [bundle spec schema](../apps/agent/contracts/bundle_spec.schema.json) and the [Finding spec](specs/finding.json) as a reference. Set `target_doc_id` to `features/<feature>` and use the snapshot revision. List the platform Git paths and line ranges, API route method/path or endpoint IDs, and DB table schema/name pairs that the feature covers. Include the Git locators used in the page for claims about routes, endpoints, or tables.
2. From the repository root, set `PLATFORM_REPO` to the local platform clone containing the pinned commit. Run `python -m automation.collectors.bundle --feature <feature> --repo-dir "$PLATFORM_REPO"` to write `atlas/bundles/<feature>.json` from the reviewed spec and committed platform snapshots. Use `--spec` for a spec at a different path and `--collected-at` to reproduce a previous collection timestamp. The collector runs offline.
3. Write the page under `apps/docs/content/docs/features/<feature>/`. Set its `source_repository` and `source_revision` from the bundle. Declare `feature_bundle: <feature>` on companion flow and ERD pages. Cite Git evidence within the bundled excerpts and use whole-file links only for whole-file entries. For a page consumed by daily sync, record each cited range exactly in the spec so the existing automatic re-pin can map it.
4. Run `python scripts/validate_docs.py`, `python scripts/validate_contracts.py`, `python scripts/check_workflows.py`, and `python -m unittest discover -s tests` from the root after installing the pinned dependencies. In `apps/docs`, run `npm ci && npm run build && npm run typecheck && npm test && npm run check:mdx`.

## Regenerate and check

Run these commands from the repository root with the pinned Python dependencies and docs dependencies installed. Set `PLATFORM_REPO` to the local platform clone that contains the revision recorded in the spec.

```sh
python -m automation.collectors.bundle --feature finding \
  --repo-dir "$PLATFORM_REPO" --collected-at 2026-11-25T00:00:00Z

python -m automation.collectors.bundle --feature finding --repo-dir "$PLATFORM_REPO" --check

python scripts/validate_contracts.py
python scripts/validate_docs.py
npm --prefix apps/docs run check:diagrams
npm --prefix apps/docs run likec4:gen
```

For a revision change, refresh the [snapshots](snapshots/analytics-platform/README.md) and reopen every cited range before updating the spec, catalog, model and MDX. Regenerating the bundle at the same revision uses the fixed timestamp above. The catalog and diagrams are curated, and the generated LikeC4 React modules are ignored by Git.
