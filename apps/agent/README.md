# Documentation automation

The daily sync prepares a docs PR for human review. Model calls are off by default.

## Executable stages

1. `automation.sync.inspect` checks a merged platform SHA, analyzes impact, and exports head and base snapshots, bundles, cited excerpts and the deterministic docs tree.
2. `automation.sync.draft` checks policy, budgets and prior results, drafts structured Claude proposals, and reviews evidence with OpenAI when configured. It writes status, journal entries and structured outputs under `draft/`.
3. `automation.sync.publish` appends usage to the journal branch, revalidates the structured output, renders using allowlisted evidence components, and opens or refreshes the daily docs PR after the repository gates. A local `--dry-run` prints the diff stat and PR body without a commit, push or PR update.

The SDK tests use synthetic HTTP fixtures. Install [pinned provider dependencies](../../requirements-providers.txt) with `--require-hashes` for replay tests. The first live call awaits owner-provided repository secrets and enablement.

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

## Spare-credit claim matching

`compare_page` requires the pinned source bundle and validated proposal and review artifacts. A verified verdict must cite the complete proposal ref set, which must resolve to the same pinned SourceRef coordinates as the page occurrence. Claim text must match exactly after whitespace collapse. Include ancestor headings and container labels in order, delimited by `: `, and retain inline qualifier source such as `<TraceLayer layer="api" />`. Markdown emphasis and inline code delimiters are removed from the claim body. SourceRef and EvidenceStatus tags supply evidence metadata. When enclosing MDX wrappers, internally resolved link references or differing citation contexts cannot be bound to a proposal string, the occurrence is reported as unsupported.

Credit handoffs use `credit-draft/`. Committed proposals, reviews and receipts use `atlas/proposals/credit/`. Journal result files under `journal/results/` start with `credit-`. Credit checks the default branch for credit receipts and discovers `docs-audit/*` batch branches. A caller may supply an open-branch list with `CREDIT_AUDIT_OPEN_BRANCHES_FILE`.
