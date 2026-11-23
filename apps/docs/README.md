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

**Verification status:** sources are committed but npm installation/Next build was not executed in the initial setup environment (no npm registry access). Before deploying, install, verify `npm run build` / `npm run typecheck` and commit the generated `package-lock.json`. Dependencies use the current Fumadocs UI alias and initial rolling Fumadocs packages until that lockfile exists.

The search box is disabled on purpose. There is no backend index or source-grounded Q&A yet. Adding a decorative search UI that returns empty results would mislead users.

## Content

- Published MDX lives at `content/docs/**/*.mdx`.
- `content/docs/meta.json` controls root navigation.
- Component demos remain in the source repository's Storybook.
- Sample pages are *structural placeholders*. Never treat them as validated product behavior.

## Deployment restriction

This scaffold has **no authentication/authorization**. Do not host private company docs publicly. Add verified auth at ingress and audience separation before team deployment. Docker/proxy topology comes after the P0 build and access-control gate.

Reference: https://www.fumadocs.dev/docs/next/manual-installation

