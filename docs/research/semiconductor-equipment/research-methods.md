# 공개 연구 근거 및 방법론 적용

| 자료 | 직접 근거 / 한계 | 적용 후보 |
|---|---|---|
| [Romauch & Hartl 2017, Capacity planning](https://doi.org/10.1016/j.ijpe.2017.01.005) | concurrent Lot mix, load-lock 제한. 특정 tool model | multi-lot context, eligible resources, cohort |
| [Scheduling Lot Switching Operations](https://pure.kaist.ac.kr/en/publications/scheduling-lot-switching-operations-for-cluster-tools/) / [Makespan Analysis](https://pure.kaist.ac.kr/en/publications/makespan-analysis-of-lot-switching-period-in-cluster-tools/) | switching/transient scheduling, tool-specific schedules | startup/steady/drain/switch/overlap phase, avoid averaging |
| [Scheduling Dual-Arm Cluster Tools With Multiple Wafer Types](https://doi.org/10.1109/JAS.2020.1003150) | diverse flows/shared chambers/residency constraints | resource capacity and eligibility model |
| [Pan et al. 2024](https://doi.org/10.1016/j.eswa.2024.124471) | parallel chambers, duration variations and cleaning, simulation comparison | model non-product runs as explicit activities, not wafer-only |
| [Purge operations scheduling](https://www.sciencedirect.com/science/article/pii/S1383762122002739) | modeled purge and temporal constraints | required support activities |
| [Timed event graph / max-plus](https://pure.uos.ac.kr/en/publications/feedback-control-design-for-cluster-tools-with-wafer-residency-ti/) | formal scheduling/constraints | prerequisite graph; event instances unfolded into acyclic time graph where evidence supports edges |
| [OCEL 2.0](https://www.ocel-standard.org/) / [OPerA](https://arxiv.org/abs/2204.10662) / [OCPA](https://ocpa.readthedocs.io/en/latest/enhancement.html) | multi-object logging and synchronization/lagging/pooling metrics; not physical causal model | equipment, resource, lot, wafer, job, etc.; export point events with start/end linkage, keep intervals internally |
| [Kronos](https://doi.org/10.1016/j.is.2024.102434), [implementation](https://github.com/AutomatedProcessImprovement/waiting-time-backend) | waiting decomposition tested on synthetic and one business process; causes include batching, prioritization, contention, unavailability, residual | adapt to equipment resources/guards/unknown, not direct transfer of business heuristics |
| [Waiting-time review](https://doi.org/10.1007/s12599-024-00868-5) | integrated multi-causal approaches and empirical validation remain gaps | qualify simultaneous constraints and residual |
| [Bottleneck systematic review](https://doi.org/10.1080/21693277.2023.2283031) | active-period methods and operationalization choices | shifting bottleneck candidate vs utilization; no proof of throughput impact |
| [CRISP](https://github.com/uber-research/CRISP) | critical-path visualization in software traces, not equipment | causal/dependency graph drill-down; do not reuse software nesting assumptions |
| [Case-level counterfactual reasoning](https://vdaalst.com/publications/p1201.pdf) | causal models needed for counterfactual | matched comparisons, intervention assumptions, no causality from correlation |

Candidates not selected dependencies: PM4Py/Rust4PM, OCPA for discovered structural models and comparisons; SQL/Polars/DuckDB interval processing; NetworkX or native DAG routines; SimPy / OR-Tools for validated offline replay/scheduling scenarios; pgvector/BM25 + structural re-ranking for case retrieval. Check licenses, versions, offline install and representative data scale before adopting.

Sequence-only process mining conflates shared resources and loses overlap; OCPM preserves qualified multi-object relations but does not infer physical readiness, capacity or causality by itself. Use learned graph/sequence embeddings only if baseline retrieval improves. Treat prior case evidence as hypotheses for current observation, not proof.

Validation separates observed waiting, necessary prerequisite delay, candidate avoidable excess, propagated delay, and throughput effect for a defined horizon. Replays with uncertain readiness must expose assumptions and bounds. Observational configuration correlations do not identify causal effects. Avoid recommending process, safety or quality changes based on an unverified proxy.
