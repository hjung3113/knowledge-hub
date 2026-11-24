# AI Documentation Agent — interface-only draft

**Status:** Not executable as an AI agent yet. No external API calls, GitHub writes, job daemon, or AFFiNE integration are included in P0.

## Proposed stages
1. Collect immutable Git/Storybook/AFFiNE sources.
2. Classify and authorize data for destination provider.
3. Ask Claude for JSON proposal compliant with `contracts/doc_proposal.schema.json`.
4. Ask OpenAI to challenge each claim against the same evidence bundle.
5. Validate source refs, emit approved MDX primitives, lint/build.
6. Open PR with evidence summary and per-call estimated cost (P1).

## Inputs/outputs
- Input: `target_doc_id`, `source_bundle`, `sensitivity`, requested audience.
- Output: `doc_proposal`, `review_verdicts`, `unknowns`, proposed docs path and measured usage.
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
