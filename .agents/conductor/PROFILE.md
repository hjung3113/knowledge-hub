# Conductor profile — knowledge-hub

Repo specifics for the global `issue-wave-conductor` skill. This repo has no `conductor.json`: the conductor decides
roles and launches through the shared dispatch scripts, as in conductor-engine's own profile. Written 2026-11-30
(owner asked for a profile before the #67–#70 wave; conductor call, reversible).

## Flow

- `<base>`: `main`. No release branch; a merge to `main` is the release (no deployment, issue #41).
- Merge method: squash, through `ship-pr.sh --merge` (history since #74 is squash commits). The owner grants merges per
  session.
- Branch prefix: `kimhyojung/kh-<n>-<slug>`. `$MAIN` = `KH_MAIN` = `~/orca/projects/knowledge-hub`. Worktree root:
  `~/orca/workspaces/knowledge-hub/<n>-<slug>`.
- `<base>` is `main`, so this clone needs `git config workerops.protectedBases none` before the first `ship-pr.sh --merge`.

## Launch

No repo launcher. `orca worktree create --repo path:$KH_MAIN --name kh-<n>-<slug> --base-branch origin/main --issue <n>
--setup skip --no-parent`; in the worktree run `npm --prefix apps/docs ci` and create `.venv` from
`requirements-dev.txt` (Python 3.13); copy `templates/impl-rules.md` and the brief into `.review/`; then shared
`worker-launch.sh --role <role> --cwd <wt> …`. Workers have no network: platform evidence comes from the local clone
`~/orca/projects/analytics-platform` at the pinned SHA (`git -C … show <sha>:<path>`), never a fetch. Bundles are
regenerated with `PLATFORM_REPO=<clone> python -m automation.collectors.bundle --feature <feature> …` (`atlas/README.md`
§Add a feature page, which also sets the page procedure). No database.
In-flight ceiling: 2 workers (each runs a Next build).

## Complexity

`impl-complex`: a new feature trace, flow, ERD or components page (claims must match platform code line by line), any
change to `scripts/validate_*.py`, `apps/agent/contracts/**` or the evidence gate, and LikeC4 model edits.
`impl-mid`: re-pins, wording fixes with evidence. `impl`: navigation and `meta.json` only.
Plan review: changes to `apps/agent/contracts/**`, `docs/contracts.md`, or an ADR.

## Verify

Run from the worktree root, each step logged with `exit=$?`:

1. `python -m unittest discover -s tests` · `python scripts/check_workflows.py` · `python scripts/validate_docs.py` ·
   `python scripts/validate_contracts.py`
2. In `apps/docs`: `npm test` · `npm run check:mdx` · `npm run build` (also runs `check:diagrams` and LikeC4 codegen) ·
   `npm run typecheck`
3. `git diff --check origin/main...HEAD`
4. Evidence spot check by the conductor: for each new page, open three cited `SourceRef` ranges at the pinned SHA in
   the platform clone and confirm the claim. Record them in VERIFY.

**Final head:** CI (`docs-check.yml`) runs steps 1–2; step 4 is host-only and is rerun on any line range the fix round
changed. When CI cannot start (2026-11-30: GitHub Actions billing block, PR #77) and the owner has granted it for the
wave, run steps 1–3 on the rebased final head and ship with `ship-pr.sh --verified-head <that SHA>`; record the run in
VERIFY.

## Browser evidence

Build, then `python3 -m http.server <port> --bind 127.0.0.1 --directory apps/docs/out` (pick a free port). Wait for the
page's diagrams to render (Mermaid SVG present) before capturing. Capture the new pages at 390 px and 1440 px, light
and dark, with `ego-browser`; publish them as an Artifact for the owner. Stop the server in the same turn.

## Review

No plan script. Every content page gets one `review-final` run (rules file `templates/review-rules.md`) with an
evidence lens: each claim marked `verified` must match its cited range at the pinned SHA, the `verified`/`inferred`/
`unknown` split is honest, and no claim lacks a `SourceRef`. Copy-only or `meta.json`-only diffs skip review. No perf
review. UX review only for changes to `apps/docs/components/**` or layout. Invariants that lead the conflict order:
`AGENTS.md` security gates, ADR-0003 scope (Hub does not re-author platform docs or Storybook), the docs gate in
`docs/contracts.md`.

## Review lens: UX

Static export served from `apps/docs/out`; no login or roles. Viewports 390 px and 1440 px, light and dark. Authority:
`docs/architecture.md`, the Finding feature pages as the reference layout. Report language: Korean.

## Review lens: quality

- Authority: `AGENTS.md`, `docs/contracts.md`, `atlas/README.md`, ADR-0003.
- Feature pages follow the Finding structure: `overview`, `trace`, `flow`, `erd`, `components` (#67–#70). A feature
  omits a page only with the reason stated on its overview.
- One pinned platform revision per feature bundle; every cited range is in `atlas/specs/<feature>.json` and its bundle.
  `validate_docs.py` requires each Git `SourceRef` and each LikeC4 element link to match a bundled range exactly, not
  just fall inside one (#72); an element link spans the function declaration and its behaviour.
- MDX uses only allowlisted components; no arbitrary JSX.
- Release-blocker: a `verified` claim its source does not support, or content that breaks an `AGENTS.md` security gate.

## Doc map

- Feature page set → `apps/docs/content/docs/features/<feature>/meta.json` and the overview's links.
- Evidence → `atlas/specs/<feature>.json`, `atlas/bundles/<feature>.json`.
- Database pages → `apps/docs/content/docs/server-data/database/`; feature ERDs link to them.
- Roadmap → `docs/roadmap.md`.

## Fold scope

The issue's feature folder, its spec and bundle, and links into it from `features/index.mdx` and the database pages.
Never `scripts/`, `apps/agent/contracts/` or `apps/docs/components/` as a fold.

## Deferrals

Open GitHub issues labelled `documentation` or `enhancement` are the backlog. A deferral is a comment on its issue or
a new issue ("not implemented", reason, reopen condition). Roadmap-level items also go to `docs/roadmap.md` P2.

## Slice close

No tag or release. Slice close = issues closed, worktrees and previews stopped, `docs/roadmap.md` updated when a
roadmap item changed.

## Tools

- `scripts/validate_docs.py` — content file set, frontmatter, links, evidence gate (`tests/`).
- `scripts/validate_contracts.py` — schemas, specs and bundle snapshots.
- `scripts/check_workflows.py` — workflow least-privilege policy.
- `apps/docs/scripts/check-mdx.mjs`, `check-diagrams.mjs` — MDX allowlist and diagram checks (`npm test`).

## Traps

- The local `main` checkout can lag `origin/main` badly (2026-11-30: 30+ merges behind); `git pull --ff-only` before
  writing briefs.
