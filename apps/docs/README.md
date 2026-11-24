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

Run `npm run build` before `npm run typecheck`. The build generates the LikeC4 view module, the `.source` MDX module and Next route types.

The search box is disabled on purpose. There is no backend index or source-grounded Q&A yet. Adding a decorative search UI that returns empty results would mislead users.

## Content

- Published MDX lives at `content/docs/**/*.mdx`.
- `content/docs/meta.json` controls root navigation.
- Component demos remain in the source repository's Storybook.
- Every page needs `status: draft`, `sample`, `reviewed` or `verified`. A verified page needs `source_repository`, a full Git `source_revision` and a calendar date in `verified_at` (`YYYY-MM-DD`). Draft and sample pages omit `verified_at`. Quote an all-numeric SHA so YAML reads it as a string.
- To allow an MDX component, register it in [the MDX component provider](components/mdx.tsx) if Fumadocs does not already provide it. Add its tag name as one entry in [the allowlist](mdx-allowlist.json). Use quoted string attributes in MDX. `LikeC4` and `Mermaid` are registered this way; Mermaid diagrams are written as fenced `mermaid` blocks.
- Run `npm run check:mdx` to check allowed MDX syntax, frontmatter and local content links with the build parser and schema. This gate runs before every `npm run build` and `npm run dev`. Run `npm test` to test the gate.
- Run `python scripts/validate_docs.py` from the repository root to check the content file set, navigation JSON, proposal schema gates and repository Markdown links and anchors.
- The atlas samples live at `/docs/atlas-samples/likec4/` and `/docs/atlas-samples/mermaid/`. Both contain hand-written examples. LikeC4 reads `../../atlas/models/sample/` during generation, and the Mermaid source is in the sample MDX.
- `npm run dev` and `npm run build` generate the LikeC4 views automatically. Run `npm run likec4:gen` after editing the sample model during an existing dev session.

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

