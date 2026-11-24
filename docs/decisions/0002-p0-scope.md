# ADR-0002: Small P0, staged AI integration

Status: Accepted for draft scaffold · Date: 2026-11-24

## Context
The team is small and has about USD 300 per month of otherwise idle OpenAI and Anthropic API credit (owner, 2026-11-24). The aim is to turn that credit into documentation value; subscription coding agents (Claude Code, Codex via Orca) already handle interactive doc review, so API calls are for work that runs without a person at the terminal. Previous drafts included API, worker, queue and database before the first verified page.

## Decision
Ship only Fumadocs source scaffold, sample information architecture, contract, offline checks and integration notes first. Do not commit fake MCP connections, sample API secrets or an unused job service.

## Consequences
P0 can be reviewed without cloud credentials. First provider integration is permitted only after source allowlist/classification and a measurable five-component pilot. Production authentication is separate work.

