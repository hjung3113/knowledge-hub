# ADR-0005: A learning handbook next to the atlas

Status: Accepted (owner decisions 2026-12-02; the chapter shape is confirmed after the pilot in [handbook design §10](../handbook.md#10-order-of-work)) · Date: 2026-12-02

## Context

The platform is fully documented for lookup: contracts, ADRs, folder `AGENTS.md` files and `docs/INDEX.md` in `hjung3113/analytics-platform`, and the atlas in this Hub (map, traces, flows, ERDs, component references). These suit a developer who already knows the platform. A newcomer cannot learn the platform from them: they are tables and rule sentences, one feature is spread over many files, and nothing says what to read first or why things are the way they are. [ADR-0003](0003-visual-developer-atlas-scope.md) already gives the Hub "onboarding guidance", but the Hub has only atlas pages and short guides.

## Decision

1. Add a learning handbook: a senior's explanation of the platform to a junior, read in order, with diagrams, captures and one running practice menu. It creates no new knowledge and owns no rule. Design: [handbook.md](../handbook.md).
2. The atlas stays the detailed map; the handbook is the route through it. Handbook chapters end with links into the atlas and platform docs, and taught atlas pages link back.
3. The handbook source is MDX in this repository, published as a separate "배우기" portal section, using the existing LikeC4 model, Mermaid, evidence pinning and daily sync.

## Alternatives

- Markdown in the platform repository, copied into the Hub: rejected. It adds a copy step and a second home for onboarding, which ADR-0003 already gives to the Hub.
- AFFiNE: rejected. It is optional under ADR-0003 and has no diagram, evidence or check pipeline.
- A feature-by-feature catalog for humans: rejected. The atlas and platform docs already do lookup; the gap is learning order and explanation.

## Consequences

- Practice chapters need a check that the steps still work against the pinned platform SHA ([handbook design §8](../handbook.md#8-staying-current)).
- Platform-side follow-ups when Part 1 exists: fix the overview example in `docs/guides/first-menu-screen.md`, move `docs/design/guide-doc-map.md` to `history/`, and point the platform's new-joiner entries at chapter 1.
- Human contribution rules stay out until the platform has an owning document for them.
