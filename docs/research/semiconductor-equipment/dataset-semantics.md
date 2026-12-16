# Dataset semantics, joins and measurement rules

Candidate generic research rules; actual metric definitions and source mappings must be approved in-house. See [source catalog](source-dataset-catalog.md) and [analysis catalog](analysis-dataset-catalog.md).

## Field metadata

For every published field record logical name, plain-language meaning, physical source locator (internal only), type, semantic type (identity/category/ordinal/time/duration/quantity/rate/ratio/percentile), role, unit, nullability and missing reason, key/grain, source/derived/repair status, aggregation/reaggregation, inclusion/exclusion, quality status, lineage, definition revision, owner and access scope. A field that is valid only for one comparison cohort must declare that applicability. Metric definitions additionally store counting event, unit, numerator/denominator, window, weight, rounding, baseline and coverage; do not average percentages or percentile summaries.

## Join plan

| Relation | Cardinality / mechanism | Failure handling |
|---|---|---|
| Execution/state/activity -> master | N:1 as-of, scope + asset/resource + instant within valid range | missing or >1 master match: unknown/invalid, don't duplicate |
| Batch -> item visits | 1:N qualified visit, including rework/slot change | aggregate children before joining batch measures |
| Item -> processing/transfer/component | N:M qualified occurrence/role bridge | count unique actions for physical activity; count qualified participation for per-item allocation |
| Action -> parent | optional qualified association; may be N:M | no forced parent via overlap; flag unresolved |
| State/activity -> analysis window | interval clipping on same scope/resource | distinguish instant and duration; overlap is not proof of causal link |
| Configuration -> observation | as-of valid effective time, scoped full identity; split on known changes if needed | observed timestamp not implied effective, no latest-value fallback; ambiguous status |
| Alarm -> state/activity | matched evidence and interval association | coexistence is candidate only, not downtime attribution |
| Wait -> blocker set / dependencies | qualified edge with readiness/eligibility and evidence | concurrent blockers kept as set; no inference from order alone |

Use left join to retain missing matches where appropriate, explicit filtered population for inner join. Check source/target key uniqueness, match coverage, fan-out, conserved quantity after aggregation, missing refs, no accidental cross-scope, version consistency. Never use DISTINCT on equal names/timestamps as a physical occurrence deduplication rule.

## Time and measures
- Normalize clocks, precision, offsets and business calendar explicitly; preserve original values. Half-open intervals [start,end); overlap = max(0,min(end1,end2)-max(start1,start2)). No overlap for adjacent boundaries.
- Cross-file carryover/open/orphan and observation censoring are recorded, not converted silently into a known end. Reject reversed intervals; distinguish true zero, missing, inferred and repaired.
- Physical action duration, union of occupied intervals on a resource, occupied slot-seconds, sum across distinct resources and per-item attributed duration are different measures. Capacity >1 requires resource-slot or capacity-aware integration, not a binary busy ratio.
- Atomize boundaries on the chosen asset/resource/axis and assign mutually exclusive classes under an explicit policy. Include unknown residual. Preserve concurrent plausible blockers in a set; blocker overlap sums can exceed exclusive window. Necessary support time, observed wait, avoidable excess and modeled throughput impact are distinct.
- Count completions in window using approved event policy and occurrence keys, rework handling separate. Throughput = completed output / declared hours (calendar, planned or active basis explicitly named). Utilization = busy or occupied capacity-time / corresponding available capacity-time; numerator and denominator must match grain and capacity. Zero denominator => undefined.
- Batch/item cycle = approved end minus approved start; intervals may overlap; use exclusive partition only where attribution is justified. Completion spacing = consecutive qualifying completions at defined output boundary, not average process duration. Tact definitions require owner approval.
- OEE candidate = availability × performance × quality only when planned production, operating duration, ideal cycle definition and accepted output are available under one approved population. Multiple product ideal cycles require an applicable weighted method. No quality source => OEE unavailable.
- Ratio rollups use summed compatible numerators and denominators, not arithmetic averages; durations are additive only for disjoint intervals on same accounting axis (or explicitly named resource-seconds); quantiles from raw observations or supported mergeable distributions, never average p95.
- Baseline selection: compare like-for-like family, resource roles/positions, route, recipe, software/topology, phase, lot mix/load, batch size and maintenance/shift conditions where known. Report unmatched population, sample sizes, missingness and uncertainty. Long action ≠ avoidable loss; high utilization ≠ proven bottleneck; observed association ≠ causal effect.

## Publication and trust
Logical views may be computed on demand or materialized with versioned freshness/invalidation. Keep source facts, derived views, and decision records separate. Late data/backfill triggers deterministic recomputation; corrections have lineage. Expose aggregate-to-occurrence evidence; queries and drill paths enforce access consistently. User-approved knowledge only enters confirmed case reuse; AI outputs remain proposed, with counterevidence and unknowns. No automatic setting changes.

Illustrative overlap/quality checks are in [dataset validation](dataset-validation.md); detailed research methods in [research methods](research-methods.md).
