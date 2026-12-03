# Visual Developer Atlas

The Finding atlas traces `/flow/findings` and its three Finding REST operations at a fixed platform revision.

`atlas/audits/` holds one rolling evidence audit record per doc, with review actions and paths to the proposal, verdicts and receipt.

1. Review pinned Git ranges and snapshot locators in [specs](specs/finding.json).
2. Export the [bundle](bundles/finding.json) from a local platform clone. The collector hashes exact Git ranges and canonical snapshot entries.
3. Update the [catalog](catalog/finding.json) with evidence-backed relationships and reasons for unknown entries. Use catalog IDs and edges in the [platform model](models/platform/platform.c4). Keep the static list below each diagram in sync with its view.
4. Update the portal references from the bundle. The docs gate checks every evidence-bearing page against its pinned bundle.

## Add a feature page

Declare `feature_bundle`, `source_repository` and `source_revision` on any page under `apps/docs/content/docs/` that renders Git or Storybook evidence, a generated props or story list, a LikeC4 view with verified nodes, a platform blob or tree link, or a verified badge. The requirement follows the content when a page moves. Use typed Git and Storybook refs inside verified claims and put a heading's citation in the heading itself. Each verified LikeC4 node needs a pinned GitHub blob link covered by the page bundle. Evidence-free navigation may link to Storybook, and historical sync logs retain their historical locators. The page layout derives the revision panel from frontmatter. See the [evidence rules](../docs/contracts.md#feature-bundle-frontmatter).

This example adds a Finding route entry point and a companion flow. Run the commands from the Hub repository root with Python 3.13, Node.js 22.23.3 or newer and a local platform clone containing the pinned commit.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm --prefix apps/docs ci
```

Save this [bundle spec](../apps/agent/contracts/bundle_spec.schema.json) as `atlas/specs/finding-entrypoint.json`. The locators come from the pinned Finding bundle. When the daily sync manages a page, use the exact Git range in the spec so it can re-pin the citation.

```json
{
  "bundle_id": "finding-entrypoint",
  "target_doc_id": "features/finding-entrypoint",
  "repository": "hjung3113/analytics-platform",
  "revision": "5f443aeff4ab5bba800ba19374b51366f81b370d",
  "locators": [
    {
      "ref": "web-route",
      "kind": "git",
      "path": "platform/findings/src/index.ts",
      "start_line": 24,
      "end_line": 41
    },
    {
      "ref": "list-story",
      "kind": "storybook",
      "story_id": "셸·패널-셸--list"
    }
  ]
}
```

Set `PLATFORM_REPO` to that local clone. Export the bundle using a pinned collection timestamp.

```sh
python -m automation.collectors.bundle --feature finding-entrypoint \
  --repo-dir "$PLATFORM_REPO" --collected-at 2026-11-25T00:00:00Z
```

Save this page as `apps/docs/content/docs/features/finding-entrypoint/index.mdx`. The same bundle and page can use the flat `features/finding-entrypoint.mdx` layout instead.

```mdx
---
title: Finding entry point
description: The Finding route and a related list shell story
status: verified
feature_bundle: finding-entrypoint
source_repository: hjung3113/analytics-platform
source_revision: 5f443aeff4ab5bba800ba19374b51366f81b370d
verified_at: '2026-11-25'
---

- The Finding module registers the `/flow/findings` route. <EvidenceStatus status="verified" /> <SourceRef kind="git" repo="hjung3113/analytics-platform" rev="5f443aeff4ab5bba800ba19374b51366f81b370d" path="platform/findings/src/index.ts" lines="L24-L41" />
- List shell Storybook example. <SourceRef kind="storybook" storyId="셸·패널-셸--list" rev="5f443aeff4ab5bba800ba19374b51366f81b370d" />
```

Save the companion as `apps/docs/content/docs/features/finding-entrypoint/flow.mdx`. It declares the same bundle even when its body only links to the trace.

```mdx
---
title: Finding entry flow
description: Entry point for the Finding module
status: reviewed
feature_bundle: finding-entrypoint
source_repository: hjung3113/analytics-platform
source_revision: 5f443aeff4ab5bba800ba19374b51366f81b370d
---

- Enter Finding through `/flow/findings`. <EvidenceStatus status="verified" /> <SourceRef kind="git" repo="hjung3113/analytics-platform" rev="5f443aeff4ab5bba800ba19374b51366f81b370d" path="platform/findings/src/index.ts" lines="L24-L41" />
- [Finding entry point](/docs/features/finding-entrypoint/)
```

Add `"finding-entrypoint"` to the feature index and register the new folder pages. This command preserves the existing entries and may be rerun.

```sh
python - <<'PYTHON'
import json
from pathlib import Path

root = Path("apps/docs/content/docs/features")
index = root / "meta.json"
nav = json.loads(index.read_text(encoding="utf-8"))
if "finding-entrypoint" not in nav["pages"]:
    nav["pages"].append("finding-entrypoint")
    index.write_text(json.dumps(nav, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
(root / "finding-entrypoint/meta.json").write_text(
    json.dumps({"title": "Finding entry point", "pages": ["index", "flow"]}, indent=2) + "\n",
    encoding="utf-8",
)
PYTHON
```

When a later batch carries forward the Storybook index, use the snapshot's `observed_revision` as `rev` and its current `revision` as `batchRev`. The page and bundle use the batch revision. Run this command against the regenerated snapshot to print the copyable reference for that batch.

```sh
python - <<'PYTHON'
import json
from pathlib import Path

snapshot_path = Path("atlas/snapshots/analytics-platform/storybook-index.json")
snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))["snapshot"]
batch = snapshot["revision"]
observed = snapshot.get("observed_revision", batch)
batch_attr = f' batchRev="{batch}"' if observed != batch else ""
print(f'<SourceRef kind="storybook" storyId="셸·패널-셸--list" rev="{observed}"{batch_attr} />')
PYTHON
```

A DB reference presenting evidence needs a bundle under `server-data/database/` or the relevant `features/<feature>/` section. Include the relevant DB table or view in the bundle spec and cite a bundled Git excerpt for verified claims about that object. Use the same frontmatter fields as the flow with the bundle that covers the object. Add its filename stem to the section navigation.

Run the checks from the repository root.

```sh
python scripts/validate_docs.py
python scripts/validate_contracts.py
python scripts/check_workflows.py
python -m unittest discover -s tests
(cd apps/docs && npm run build && npm run typecheck && npm test && npm run check:mdx)
```

## Feature overview template

Use the [Finding overview](../apps/docs/content/docs/features/finding/overview.mdx) as the template. Put `overview.mdx` at the feature's `pagesIndex` and use the feature's own bundle, repository and revision in frontmatter. Start the page in draft.

1. Define the feature in one sentence and explain when it is needed.
2. Name the actors and their permissions using the pinned product and code terms.
3. Draw the main use cases as stadium nodes inside a Mermaid flowchart subgraph. Put actor nodes outside the boundary and show the permission code on each gated action. The Mermaid fence provides the existing expand control.
4. Use the same action names in the screen list, in the same order. For each action, cite the product behavior, the permission check and the endpoint.
5. Under the lifecycle heading, draw the initial state and supported transitions in a Mermaid `stateDiagram-v2` fence. Give it an `accTitle` for the inline and expanded views. Cite the initial state and transitions in the accompanying text, and link defined terms to the portal glossary. Describe feature relationships supported by the pinned sources. Use a separate confirmation section for disagreements, with a citation for each side.
6. Link to the feature's trace, flow, ERD, components and database reference where available.

When a diagram has more than nine nodes, split it into smaller diagrams or draw the main path and put the full list in a table, as in the [VOC lifecycle](../apps/docs/content/docs/features/voc/overview.mdx). Use straight or orthogonal connectors and keep edge labels short. Nodes are neutral by default. In flowcharts and state diagrams, use `class Start atlas-accent` to highlight a start state or key node by its ID. Apply the class to at most two nodes per diagram.

For each factual statement, cite an exact pinned Git locator in the spec or add the locator before regenerating the bundle. Check both diagrams inline and expanded at 1280 CSS px in light and dark mode. Aim for 14 CSS px node text and 12 CSS px edge labels, with no mid-word wrapping. Database reference ERDs use 14–16 CSS px for all inline labels. Keep column names on one line and break composite relationship labels only between complete columns.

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
