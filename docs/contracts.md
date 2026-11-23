# Contracts and Evidence Rules (Draft)

## 1. Source bundle (collector output)

Each source is collected **before** calling a model. A collector reports a stable locator and classification.

~~~json
{
  "bundle_id": "example-bundle",
  "target_doc_id": "design-system/components/real-component",
  "sources": [
    {
      "ref": "src-1",
      "kind": "git",
      "repository": "owner/repo",
      "revision": "<actual-commit-sha>",
      "locator": "packages/components/src/Example.tsx#L1-L80",
      "classification": "externally_approved",
      "content_hash": "<sha256>"
    }
  ]
}
~~~

The example is **illustrative**. A collector must replace placeholders using the real source; a model may not generate them.

Classification: `public` / `externally_approved` / `internal_only` / `restricted` / `unknown`. **Default denied**: `unknown`, `internal_only` and `restricted` cannot go to external models.

## 2. Doc proposal (model output)

See machine-readable JSON Schema: [apps/agent/contracts/doc_proposal.schema.json](../apps/agent/contracts/doc_proposal.schema.json).

~~~json
{
  "doc_id": "design-system/components/real-component",
  "title": "Real Component",
  "status": "draft",
  "source_revision": "<actual-commit-sha>",
  "sections": [
    {
      "heading": "Behavior",
      "claims": [
        {
          "text": "Example behavior after source verification",
          "source_refs": ["src-1"]
        }
      ]
    }
  ],
  "unknowns": ["Unverified corner case"],
  "review_required": true
}
~~~

### Required invariants

1. Every `claims[].source_refs` is nonempty and points to an existing item in the input source bundle.
2. `doc_id` is slug-like; it must map to exactly one output page. No `..` path traversal.
3. `source_revision` must be derived from the collector, never authored by the model.
4. `story_id`, Props, event names and routes must be extracted from a real manifest/TypeScript source.
5. No imported JSX components other than an allowlisted set. Render JSON to MDX using a deterministic template.
6. `review_required` must be true until the human approves, even if two models agree.
7. Validation records false/missing claims; they are not silently discarded.

## 3. Review verdict

- `verified`: locator resolves and cited source supports the claim.
- `needs_revision`: false or contradictory text with suggested correction and evidence.
- `unknown`: evidence incomplete, requires owner review.
- `blocked`: sensitive source, secret, invalid locator, invalid contract, malicious instruction or build failure.

A reviewer LLM can *recommend* verdicts, but deterministic validations and human approval remain separate.

## 4. Document publishing

1. Collect source bundle → classify/authorize → hash → draft JSON.
2. Validate JSON schema and referenced bundle IDs.
3. Generate MDX using allowlisted static components.
4. Run MDX parser/build, check links, Storybook story IDs and page metadata.
5. Create branch/PR showing source revision and review notes.
6. Human review; merge deploys approved docs. Do not write directly to AFFiNE or protected branch.

## 5. Cost telemetry (future)

Each provider call should record job ID, model ID, input/output/cached token counts, estimated USD, provider-reported usage if available, result hash and sensitivity class. **Never** record token values or raw source excerpts in telemetry.

Provider credit expiry and price tables are not assumed; configure them after verifying the account dashboards.

## 6. MVP limitation

The committed Python JSON schema and offline lint checks are executable **static checks only**. Source collectors, actual model calls, JSON-to-MDX renderer, usage journal and PR writer are **not implemented** in P0.

