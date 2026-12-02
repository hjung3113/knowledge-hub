# Docs Portal (P0 scaffold)

Standalone **Next.js 16 + Fumadocs** site for reviewed, Git-versioned MDX. This does not replace the existing React/Vite product or Storybook.

## Local preview

~~~bash
cd apps/docs
npm ci
npm run dev
# http://localhost:3000/docs
~~~

Recommended environment: Node.js 22.23.3 or newer. The pinned LikeC4 generator requires this minimum.

Run `npm run build` before `npm run typecheck`. The build generates the LikeC4 view modules, the `.source` MDX module and Next route types.

The browser searches the static index exported to `out/api/search`. `postbuild` runs `scripts/check-static-search.mjs`, which queries the exported index and fails the build when the index file exceeds 24 MiB (Cloudflare Pages rejects files over 25 MiB).

## LikeC4 browser checks

With the static export built, run `python3 -m http.server 4173 --bind 127.0.0.1 --directory out` from `apps/docs`. In a second terminal in `apps/docs`, run:

~~~bash
npm install --no-save --package-lock=false playwright@1.61.1
npx playwright install chromium
node scripts/likec4-browser.mjs
~~~

Run with `REDUCED_MOTION=no-preference` to exercise native focus with motion enabled. The default run exercises stationary pointer and keyboard pinning with reduced motion. Set `DOCS_ORIGIN` if the export is served on another port. Set `CHROMIUM_PATH` to use an existing Chromium executable. This check runs locally because the docs CI job does not provision a browser.

## Content

- Published MDX lives at `content/docs/**/*.mdx`.
- `content/docs/meta.json` orders the nine top-level sections. Add child entries by filename stem or folder name in the section's `meta.json` `pages` array. Each section's `index.mdx` supplies its landing page.
- Component demos remain in the source repository's Storybook.
- Every page displays its `status: draft`, `sample`, `reviewed` or `verified`. With a revision it also displays the `source_repository` (`owner/name`), a link to the full Git `source_revision` and the `verified_at` calendar date (`YYYY-MM-DD`) when present. Verified pages require all three fields. Draft and sample pages omit `verified_at`. Quote an all-numeric SHA so YAML reads it as a string.
- To allow an MDX component, register it in [the MDX component provider](components/mdx.tsx) if Fumadocs does not already provide it. Add its tag name as one entry in [the allowlist](mdx-allowlist.json). Use quoted string attributes in MDX. `LikeC4` and `Mermaid` are registered this way; Mermaid diagrams are written as fenced `mermaid` blocks.
- Run `npm run check:mdx` to check allowed MDX syntax, atlas attributes, frontmatter and local content links with the build parser and schema. This gate runs before every `npm run build` and `npm run dev`. Run `npm test` to test the gate.
- Run `python scripts/validate_docs.py` from the repository root to check the content file set, navigation JSON, proposal schema gates, repository Markdown links and anchors, and SourceRefs against their pinned snapshots. The Python gate requires the pinned Node dependencies and uses the same parsed MDX. See the [bundle and claim rules](../../docs/contracts.md#feature-bundle-frontmatter) for which routes require a bundle and how citations are checked.
- The atlas samples live at `/docs/atlas-samples/likec4/` and `/docs/atlas-samples/mermaid/`. Both contain hand-written examples. LikeC4 reads the models under `../../atlas/models/` during generation. See [the atlas workflow](../../atlas/README.md) for evidence collection and regeneration.
- `npm run dev` and `npm run build` generate the LikeC4 views automatically. Run `npm run likec4:gen` after editing either model during an existing dev session.
- Run `npm run check:diagrams` to validate each LikeC4 model and parse every Mermaid fence. It runs through `prebuild` locally and in CI.

### Atlas components

| Component | Quoted MDX attributes |
| --- | --- |
| `EvidenceStatus` | `status` accepts `verified`, `inferred`, `unknown` or `blocked`. |
| `TraceLayer` | `layer` accepts `frontend`, `api`, `backend`, `database`, `external` or `untraced`. |
| `SourceRef` | With `kind="git"`, supply `repo` (`owner/name`), `rev` (40-hex SHA) and repository-relative `path`. Optionally supply `lines` in `L24` or `L24-L41` form. With `kind="storybook"`, supply `storyId` and `rev` (40-hex verification SHA). With `kind="document"`, supply a GitHub HTTPS `url` and optional `label`. All three kinds accept an optional evidence `status`. |
| `LikeC4` | Supply a `label` for the accessible diagram name and a `viewId` from the selected model. `model="platform"` has `platform_context`, `platform_containers`, `finding_frontend` and `finding_api_database`. Set `interaction="focus"` for inline node focus. With reduced motion, double-click a node or press P on a focused node to pin its connections in place, and press Escape to clear the pin. The default `interaction="browser"` opens the fullscreen model browser on click. Set `frame="tall"` or `frame="dense"` for a taller diagram frame. Place the platform view’s evidence list inside the component to show it before the mobile diagram disclosure. The default `model="sample"` has `index` and `services`. |
| `PropsTable` | Supply `component` matching a component entry in `atlas/snapshots/analytics-platform/component-props.json`. Renders declared props, inherited references, source `SourceRef`, and snapshot revision at build time; fails the build if the component is absent from the snapshot. |
| `StoryList` | Supply `title` matching entries in `atlas/snapshots/analytics-platform/storybook-index.json`. Renders the title's docs page and stories as `SourceRef kind="storybook"` links at build time; fails the build if the title is absent from the snapshot. |
| `Revision` | Uses the page provenance field names and rules above. The layout already supplies it for each page. |

The live legend is at `/docs/platform-foundation/design-system/tokens/`. Storybook links use the deployed build and display the source SHA used to verify the reference. The offline MDX gate checks the locator format. Verify the source and claim before publishing.

## Static export

~~~bash
cd apps/docs
npm run build
npm run typecheck
python3 -m http.server 3000 --bind 127.0.0.1 --directory out
~~~

Serve `out/` on a static host. Trailing-slash routes are emitted as directories with an `index.html`, and the root page links to `/docs/`. The diagram renderers run in the browser alongside the Fumadocs theme switch.

## Deployment restriction

This scaffold has **no authentication/authorization**. Do not host private company docs publicly. The decided target is a static export on Cloudflare Pages behind Cloudflare Access with an email allowlist ([ADR-0003](../../docs/decisions/0003-visual-developer-atlas-scope.md) D4). Nothing is deployed until the owner has set up the account and Access is verified.

Reference: https://www.fumadocs.dev/docs/next/manual-installation

