# AI Documentation Agent — interface-only draft

**Status:** Not executable as an AI agent yet. No external API calls, GitHub writes, job daemon, or AFFiNE integration are included in P0.

## Proposed stages
1. Collect immutable Git/Storybook sources at the merged `main` SHA of the daily batch (AFFiNE only if an approved collaboration source is added).
2. Classify and authorize data for destination provider.
3. Ask Claude for JSON proposal compliant with `contracts/doc_proposal.schema.json`.
4. Ask OpenAI to challenge each claim against the same evidence bundle.
5. Validate source refs, emit approved MDX primitives, lint/build.
6. Create or update the day's rolling docs PR with the evidence summary; per-call usage goes to the usage journal (P1).

## Inputs/outputs
- Input: `target_doc_id`, `source_bundle`, `sensitivity`, requested audience.
- Output: `doc_proposal`, `review_verdicts`, `unknowns` and the proposed docs path. Measured usage is written to the usage journal, not into generated content.
- Errors: inaccessible source, provider not allowed, invalid claim, missing Story ID, budget exceeded.

## Non-negotiable
No source-based claim without an actual locator, no fabricated Props/routes, no auto-publish, no external transmission of restricted/unknown material. See `docs/contracts.md` and `AGENTS.md`.


## Offline validation

From the repository root, install the pinned [development dependencies](../../requirements-dev.txt) into a Python 3.13 environment, then run:

~~~bash
python scripts/validate_contracts.py
python scripts/validate_docs.py
python -m unittest discover -s tests -v
~~~

Pass `--bundle` and `--snapshots` to check another input set. Add `--proposal`, `--verdict`, `--catalog` and `--journal` as needed. The validator reads the usage journal one JSON Lines entry at a time and reports source locators that require review separately from validation errors. See the [contracts and evidence rules](../../docs/contracts.md).

`validate_docs.py` checks the content file set, navigation JSON, proposal schema gates and repository Markdown links and anchors. Run `npm run check:mdx` in `apps/docs` to check allowed MDX syntax, frontmatter and local content links. The Node gate runs before every portal build.

Use `python scripts/validate_contracts.py --print-proposal-hash <file>` to compute a verdict's `proposal_hash`. Passing verdicts are structurally valid only. Approval takes effect through authenticated human review in the docs PR.
