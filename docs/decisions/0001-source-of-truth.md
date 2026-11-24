# ADR-0001: Separate collaboration, component and publication sources

Status: Accepted for draft scaffold · Date: 2026-11-24

## Context
One multi-project portal must publish stable documentation while AFFiNE discussions and Storybook change frequently. (Scope since 2026-11-25: the only product source is `hjung3113/analytics-platform`, and AFFiNE is optional; see [ADR-0003](0003-visual-developer-atlas-scope.md).)

## Decision
- Existing source repo + Storybook owns executable behavior and component contract.
- AFFiNE owns collaboration artifacts.
- Knowledge Hub's Git-tracked MDX owns reviewed published guidance.
- AI generates change **proposals**, not accepted facts or silent updates.
- Synchronization is one-directional by default (evidence -> draft -> PR -> publish).

## Consequences
Clear ownership and review trail; additional PR step for publishing. Avoids lost manual changes and bidirectional update conflicts.

