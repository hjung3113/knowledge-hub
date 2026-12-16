# Feasibility, data quality and handoff

Candidate test plan only. No internal input, actual measurements, thresholds validated, or implementation approval. Earlier method comparison is in [research methods](research-methods.md) and [diagnosis design](diagnosis-design.md); dataset definitions in [source catalog](source-dataset-catalog.md), [analysis catalog](analysis-dataset-catalog.md), [semantic rules](dataset-semantics.md).

## Minimum counterexamples
| Case | Synthetic expectation |
|---|---|
| 2 assets share display ID across scopes | match only correct scoped row; unresolved not duplicated |
| Repeat visit of same batch/item | separate occurrences; no row fan-out |
| 1 action processes 3 items | count one physical act, three participation links, distinct output completions |
| Concurrent independent actions with same start/end | separate occurrences, no timestamp DISTINCT |
| Two resource intervals [0,5), [3,7) | sum=9 resource-seconds, wall-clock union=7; never equate |
| Adjacent [0,5), [5,7) | overlap=0 |
| State coverage [0,10), known classes occupy 7 | unknown residual=3 rather than idle=3 |
| Missing or censored endpoint; boundary-file continuation | no fabricated duration; reconstruct only with evidence/version |
| Shared resource, capacity 2 | 2 occupied slots may be valid; occupancy beyond capacity flagged |
| Alarm occurs during productive activity | association only; no automatic full-duration downtime |
| Snapshot collected after action, unknown effective time | historical value unknown; cannot use latest |
| Ratio groups 10/20 and 90/100 | weighted compatible rollup=100/120, not mean(50%,90%) |
| Accepted output absent | OEE not available |
| Unmatched route/phase/load, differing software | comparator inapplicable or qualified; no raw delta as loss |
| Late correction or reprocessing | same input + version reproduces; superseded outputs invalidate |
| Long noncritical action improved | local elapsed reduction need not change output |
| No relevant prior case / confidential case | abstain; permission before retrieval; no existence leak |

Existing [multi-lot fixture](fixtures/multi-lot-wait.json): window [4,12) has segments lengths 1+1+3+2+1=8. Robot busy overlap=5; robot alone=2; destination overlap=5; unknown=1. Summing overlapping blocker durations is invalid. Local hypothetical completion gain=2, whole-tool WPH unknown. Configuration example is confounded and effective time missing. Expected numbers are synthetic unit checks, not actual productivity.

## In-house deliverables by owner
| Work product | Responsibility / validation |
|---|---|
| Source inventory & crosswalk | parser/data owner verifies grain, completeness, keys, clocks, carried state, mapping and source lineage |
| Derived catalog & metric definitions | analysis owner validates formula/population, accepted truth, unknown and aggregation rules |
| Resource and phase/flow mapping | equipment/process owner verifies actual routes, non-product work, capacity/eligibility/readiness and applicability |
| Benchmark / baseline | analysis + reviewers compare manual, deterministic interval, OCPM/dependency, retrieval/LLM on same versioned cases; independent held-out data |
| UI / access contract | platform verifies existing panel, context, evidence and permission paths; report only proven common gaps upstream with independent synthetic reproduction |
| Knowledge capture | human review, evidence, applicable/excluded contexts, failed/contradictory cases; approved reuse only |
| Release decision | owner makes Go/Conditional Go/No-Go; no metric/architecture/release approval implied by these notes |

Execute F0 (data fit) before method tests; then F1–F4 (loss, bottleneck, pattern/flow, comparison), F5 opportunity and F6 validated replay only where justified. Use the previously proposed evaluation gates from [#4336](https://github.com/hjung3113/analytics-platform/issues/4336) and [#4339](https://github.com/hjung3113/analytics-platform/issues/4339); fix thresholds before held-out evaluation and report precision, recall, coverage, abstention, runtime/memory, analyst total time and errors. Knowledge experiments K0–K7 belong to [#4338](https://github.com/hjung3113/analytics-platform/issues/4338). Do not claim measured results from proposals.

## Publication boundary
This folder is public-background research and synthetic design only. Do not commit internal source schemas, data, mappings, values, identities, evaluation results or screenshots. Use [#3205](https://github.com/hjung3113/analytics-platform/issues/3205) for internal grain/validation tracking. Existing platform contracts own supported UI/API semantics; only approved generalized gaps go upstream. No new dependency or menu ID.
