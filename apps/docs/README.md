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

**Verification status:** `npm ci`, `npm run build` and `npm run typecheck` pass with the committed `package-lock.json` (Next 16.4.6, Fumadocs 16.19.7). Run `build` before `typecheck`: the build generates the `.source` MDX module and Next route types.

The search box is disabled on purpose. There is no backend index or source-grounded Q&A yet. Adding a decorative search UI that returns empty results would mislead users.

## Content

- Published MDX lives at `content/docs/**/*.mdx`.
- `content/docs/meta.json` controls root navigation.
- Component demos remain in the source repository's Storybook.
- Sample pages are *structural placeholders*. Never treat them as validated product behavior.

## Deployment restriction

This scaffold has **no authentication/authorization**. Do not host private company docs publicly. The decided target is a static export on Cloudflare Pages behind Cloudflare Access with an email allowlist ([ADR-0003](../../docs/decisions/0003-visual-developer-atlas-scope.md) D4). Nothing is deployed until the owner has set up the account and Access is verified.

Reference: https://www.fumadocs.dev/docs/next/manual-installation

