# Visual Developer Atlas

The Finding atlas traces `/flow/findings` and its three Finding REST operations at a fixed platform revision.

1. Review pinned Git ranges and snapshot locators in [specs](specs/finding.json).
2. Export the [bundle](bundles/finding.json) from a local platform clone. The collector hashes exact Git ranges and canonical snapshot entries.
3. Update the [catalog](catalog/finding.json) with evidence-backed relationships and reasons for unknown entries. Use catalog IDs and edges in the [platform model](models/platform/platform.c4). Keep the static list below each diagram in sync with its view.
4. Update the portal references from the bundle. The docs gate verifies the pinned locators and the Finding pages' exact bundle membership.

## Regenerate and check

Run these commands from the repository root with the pinned Python dependencies and docs dependencies installed. Set `PLATFORM_REPO` to the local platform clone that contains the revision recorded in the spec.

```sh
python -m automation.collectors.bundle \
  --spec atlas/specs/finding.json --repo-dir "$PLATFORM_REPO" \
  --snapshots atlas/snapshots/analytics-platform --out atlas/bundles/finding.json \
  --collected-at 2026-11-25T00:00:00Z

python -m automation.collectors.bundle --check atlas/bundles/finding.json \
  --spec atlas/specs/finding.json --repo-dir "$PLATFORM_REPO" \
  --snapshots atlas/snapshots/analytics-platform

python scripts/validate_contracts.py
python scripts/validate_docs.py
npm --prefix apps/docs run check:diagrams
npm --prefix apps/docs run likec4:gen
```

For a revision change, refresh the [snapshots](snapshots/analytics-platform/README.md) and reopen every cited range before updating the spec, catalog, model and MDX. Regenerating the bundle at the same revision uses the fixed timestamp above. The catalog and diagrams are curated, and the generated LikeC4 React modules are ignored by Git.
