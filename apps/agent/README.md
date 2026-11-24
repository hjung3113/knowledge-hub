# Documentation automation

The deterministic sync runs without provider calls. It prepares a daily docs PR for human review.

## Executable stages

1. `automation.sync.inspect` checks a merged platform SHA, classifies citation impact and writes an impact report. On publish, it regenerates snapshots, exports bundles, re-pins curated pages and produces a proposal for each change summary.
2. `automation.render.render_proposal` renders structured proposals as draft MDX with allowlisted evidence components.
3. `automation.sync.publish` validates the proposed tree, runs repository gates and creates or updates the day's docs PR when the tree changes. The local `--dry-run` prints the diff stat and PR body.

Provider drafting, independent claim review and usage recording are planned. The workflow currently has no provider stage.

## Inputs/outputs
- Input: `target_doc_id`, `source_bundle`, `sensitivity`, requested audience.
- Output: `doc_proposal`, `review_verdicts`, `unknowns` and the proposed docs path. Measured usage is written to the usage journal, not into generated content.
- Errors: inaccessible source, provider not allowed, invalid claim, missing Story ID, budget exceeded.

## Non-negotiable
No source-based claim without an actual locator, no fabricated Props/routes, no auto-publish, no external transmission of restricted/unknown material. See `docs/contracts.md` and `AGENTS.md`.


## Offline collectors and validation

From the repository root, install the pinned [development dependencies](../../requirements-dev.txt) into a Python 3.13 environment, then run:

~~~bash
python scripts/validate_contracts.py
python scripts/validate_docs.py
python -m unittest discover -s tests -v
~~~

Deterministic snapshot collection and source-bundle export live in `automation/collectors/`:

- `python -m automation.collectors.snapshot` collects `git-tree.json`, `routes.json`, `db-views.json`, `endpoints.json`, `db-tables.json`, and (when given a raw index) `storybook-index.json` using read-only `git` plumbing at a pinned 40-hex SHA.
- `python -m automation.collectors.bundle` exports a `source_bundle` from a reviewed spec conforming to [`contracts/bundle_spec.schema.json`](contracts/bundle_spec.schema.json), computes SHA-256 hashes, applies repository classification from [`automation/policy/sources.json`](../../automation/policy/sources.json), and validates the result against the committed snapshots. Pass `--check` to recompute an existing bundle against the checkout and fail on any hash or locator drift.

With no arguments, `validate_contracts.py` validates both the frozen test fixtures and every real atlas set matching `atlas/catalog/<name>.json` + `atlas/bundles/<name>.json` against `atlas/snapshots/<repo name>/`. Pass `--bundle` and `--snapshots` to check another input set. Add `--proposal`, `--verdict`, `--catalog` and `--journal` as needed. The validator reads the usage journal one JSON Lines entry at a time and reports source locators that require review separately from validation errors. See the [contracts and evidence rules](../../docs/contracts.md).

`validate_docs.py` checks the content file set, navigation JSON, proposal schema gates and repository Markdown links and anchors. Run `npm run check:mdx` in `apps/docs` to check allowed MDX syntax, frontmatter and local content links. The Node gate runs before every portal build.

Use `python scripts/validate_contracts.py --print-proposal-hash <file>` to compute a verdict's `proposal_hash`. Passing verdicts are structurally valid only. Approval takes effect through authenticated human review in the docs PR.
