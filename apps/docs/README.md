# Docs Portal (P0 scaffold)

Standalone **Next.js 16 + Fumadocs** site for reviewed, Git-versioned MDX. This does not replace the existing React/Vite product or Storybook.

## Local preview

~~~bash
cd apps/docs
npm install
npm run dev
# http://localhost:3000/docs
~~~

Recommended environment: Node.js >= 22.

Run `npm run build` before `npm run typecheck`. The build generates the `.source` MDX module and Next route types.

The search box is disabled on purpose. There is no backend index or source-grounded Q&A yet. Adding a decorative search UI that returns empty results would mislead users.

## Content

- Published MDX lives at `content/docs/**/*.mdx`.
- `content/docs/meta.json` controls root navigation.
- Component demos remain in the source repository's Storybook.
- Every page needs `status: draft`, `sample`, `reviewed` or `verified`. A verified page needs `source_repository`, a full Git `source_revision` and a calendar date in `verified_at` (`YYYY-MM-DD`). Draft and sample pages omit `verified_at`. Quote an all-numeric SHA so YAML reads it as a string.
- To allow an MDX component, register it in [the MDX component provider](components/mdx.tsx) if Fumadocs does not already provide it. Add its tag name as one entry in [the allowlist](mdx-allowlist.json). Use quoted string attributes in MDX.
- Run `npm run check:mdx` to check allowed MDX syntax, frontmatter and local content links with the build parser and schema. This gate runs before every `npm run build` and `npm run dev`. Run `npm test` to test the gate.
- Run `python scripts/validate_docs.py` from the repository root to check the content file set, navigation JSON, proposal schema gates and repository Markdown links and anchors.

## Deployment restriction

This scaffold has **no authentication/authorization**. Do not host private company docs publicly. The decided target is a static export on Cloudflare Pages behind Cloudflare Access with an email allowlist ([ADR-0003](../../docs/decisions/0003-visual-developer-atlas-scope.md) D4). Nothing is deployed until the owner has set up the account and Access is verified.

Reference: https://www.fumadocs.dev/docs/next/manual-installation

