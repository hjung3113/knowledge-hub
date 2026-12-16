# Analysis experience, similarity and assistant workflow

Candidate synthesis of the research tracked in [#4338](https://github.com/hjung3113/analytics-platform/issues/4338) and [#4339](https://github.com/hjung3113/analytics-platform/issues/4339). These issues preserve the fuller public research citations and proposed experiments; [research methods](research-methods.md) describes deterministic methods. Not a new RAG architecture or approved implementation.

## Reusable outputs and responsibility
| Layer | Work product | Candidate method / limitation |
|---|---|---|
| Data | S01–S11 and A01–A13 ([catalog](analysis-dataset-catalog.md)) | deterministic interval/object computation, version/lineage/coverage |
| Diagnosis | observed variations, wait partitions, candidate constraints, ranking | time/resource/dependency evidence; causal and throughput estimates require validation |
| Case capture | from selection: scope, context, symptoms, computed evidence, proposed/confirmed cause, applicability/exclusions, action, measured outcome, reviewer | capture existing context automatically, ask for missing critical facts only; candidate until human-reviewed |
| Similarity | exact identity/normalized structural signature, route/role features; duration distributions separately; lexical + embedding retrieval | compare IDs by role-preserving normalization, preserve concurrency/meaning; similarity is not equality or causal likelihood |
| Parameter mapping | setting identity/context -> candidate component/action/metric, evidence for/against and review | exact/lexical/embedding + LLM suggestions; name-only mapping cannot confirm effect; many-to-many and unknown |
| Assistant | authorized question -> registered analysis tool -> search reviewed evidence -> compare applicability -> structured explanation/cited candidate -> human decision | numeric computation stays in tools; no invented values/cause, no unapproved writes, no external transfer |

Candidate methods: exact/lexical/BM25 and dense re-ranking baseline first; structural trace/variant and graph features from OCPM; sequence/time-series features for corresponding data types; learned embeddings/ANN only if held-out relevance/latency improves beyond simplest baseline. Compare exact retrieval for recall and maintain separate public research, reviewed mapping, confirmed internal case scopes. Access filtering before retrieval; caches, counts and links obey the same scope.

Evaluation: compare manual workflow vs auto-captured + reviewed record; field fidelity/lineage and total engineer time, retrieval recall/nDCG and hard negatives (similar motions with incompatible conditions), structural perturbation/ID-renaming tests, tool-choice and numeric/evidence consistency, abstention and false confirmations, held-out equipment/time, no leakage of future outcomes. K0–K2 first for capture/quality, K3–K5 retrieval/assistant, K6–K7 measured application and operation. Detailed hypotheses and candidate gates remain in #4338; actual evidence in-house.

No control/setting changes automatically. Confirmed cases are reused only within approved applicability; unreviewed or failed hypotheses are not facts. A finding can be proposed without showing whole-tool effect if baseline, readiness or model is incomplete.
