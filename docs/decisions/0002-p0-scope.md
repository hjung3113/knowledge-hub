# ADR-0002: Small P0, staged AI integration

Status: Accepted for draft scaffold · Date: 2026-11-24

## Context
The team is small and wants to use available API credits for genuine documentation value. Previous drafts included API, worker, queue and database before the first verified page.

## Decision
Ship only Fumadocs source scaffold, sample information architecture, contract, offline checks and integration notes first. Do not commit fake MCP connections, sample API secrets or an unused job service.

## Consequences
P0 can be reviewed without cloud credentials. First provider integration is permitted only after source allowlist/classification and a measurable five-component pilot. Production authentication is separate work.

