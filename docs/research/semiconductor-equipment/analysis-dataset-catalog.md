# Analysis dataset catalog — consumer-facing logical views

Status: Candidate. All columns are generic synthetic logical aliases; no actual schema or product metric definition. Sources S01–S11 and row semantics: [source catalog](source-dataset-catalog.md). Derived views should preserve coverage, reference context and lineage rather than force new physical tables.

Common fields: scope, time window, asset/resource/occurrence anchor, definition_revision, source_revision, coverage, quality_flags, evidence_ref. Dimension = D, measure = M, key = K, time = T, uncertainty/status = Q.

| ID / view | Grain | Sources / composition | Main use |
|---|---|---|---|
| A01 Productivity | asset × period × evaluated cohort | S02 completion events + S03 unioned operating/available time + S01 as-of | compare output and time |
| A02 Time/Loss | asset or explicit resource × atomized interval × exclusive class | S03 + S04–S09 + S11, interval sweep and prereqs | conservation, loss candidates |
| A03 Batch cycle | batch visit | S04 + S05, S02, S01 | compare batch handling |
| A04 Item cycle | item visit | S05 + S06/S07 + S11 qualified links, interval partition | isolate slow items |
| A05 Resource productivity | resource × period × cohort | S01 + S03 + S06/S07 + S11 capacity/readiness | candidate starvation/blocked states |
| A06 Component timing | physical action × matched context | S08 + S06/S07 + S01/S10 as-of + A10 baseline | motion variation |
| A07 Item flow | item visit × visit/transfer ordinal | S05/S06/S07 + S11 | route, residence, movement, overlap |
| A08 Configuration comparison | parameter transition × matched cohort or pair | S10 + A01/A05/A06/A10 | association/delta, not cause |
| A09 Dependency/wait | target action × atomic segment × qualified blocker set | S03/S06–S08/S11 | readiness, contention, propagation |
| A10 Baseline/features | metric × matched cohort × version | comparable A01/A03–A07 measurements | distribution/reference |
| A11 Findings/replay | finding or scenario × scope × version | A01–A10 evidence, validated model, review | ranked candidates and what-if |
| A12 Phase/context | explicit resource or asset × atomic interval | S01–S05/S10/S11 | active/eligible load, transitions, changeover |
| A13 Pattern/behavior | normalized variant × comparison cohort, with occurrence bridge | S06–S08/S11 + A07/A12 | structural novelty, repeated cycle |

## Column dictionary by derived view

| View | Key/dimensions | Measures/time | Status/evidence |
|---|---|---|---|
| A01 | asset_key, window_key, cohort_key; model, family, shift, recipe, version (K/D) | completed_batches, completed_items, accepted_items, operating_duration, available_duration, planned_duration, output_per_hour, utilization (M) | count_policy, denominator_basis, coverage, quality_availability (Q) |
| A02 | asset/resource, segment_key, class, reason, related_alarm, blocker_set_ref (K/D) | start_at, end_at, duration (T/M), distinct_episode_count (M at rollup) | attribution_basis, observation_vs_candidate, evidence_ref (Q) |
| A03 | batch_visit, material_family, recipe, count, order, asset (K/D) | residence_duration, preparation_duration, first_item_latency, processing_window, final_item_latency, post_duration, completion_spacing (M) | lifecycle_boundary_policy, incomplete_visits (Q) |
| A04 | item_visit, batch_visit, input/output_order, route (K/D) | residence, exclusive_processing, exclusive_transfer, confirmed_wait, support, unclassified, process_count, transfer_count (M) | shared activity attribution policy, coverage (Q) |
| A05 | resource, resource_role, group, capacity, cohort (K/D) | eligible_duration, occupied_union, active_union, confirmed_starved, confirmed_blocked, unavailable_duration, processed_count, utilization, duration distribution (M) | capacity basis, ready evidence, concurrency, unknown duration (Q/M) |
| A06 | action_key, component_role, action_family, from/to_position, trigger_scope, recipe, version (K/D) | measured_duration, reference_duration, delta_duration, delta_ratio (M) | match_status, mapping_review, baseline_ref (Q) |
| A07 | item_visit, ordinal, from/to_resource, action_key, route_key (K/D) | arrival/departure, transfer_start/end (T), residence, transfer, confirmed_wait (M) | route completeness, endpoint/link certainty, evidence_ref (Q) |
| A08 | setting_key, transition_key, matched_cohort_key, target_action/metric, version (K/D) | before/after sample counts, distribution, delta, uncertainty bounds (M), observed/effective times (T) | mapping candidate/reviewed, cochange report, confounders, association/unknown (Q) |
| A09 | target_action, atomic_segment, blocker_set (K/D); qualified edge source/target/type (separate bridge) | segment_start/end, segment_duration, readiness_at (T/M), blocker overlap (derived) | source evidence, edge certainty, residual, propagation_group (Q) |
| A10 | metric, group, route, phase, load, topology, recipe, model, version (K/D) | count, missing_count, mean, p50, p90, p95, reference_duration, dispersion (M) | cohort match rule/version, training/time cutoff, evidence (Q) |
| A11 | finding/scenario, analysis scope, model/definition version (K/D) | observed delta, affected count, modeled incremental output or elapsed change, bounds (M) | observation/hypothesis/user-confirmed, model validation, review decision, measured outcome, evidence graph (Q) |
| A12 | asset/resource, phase, active/eligible object-set ref, recipe mix, topology (K/D) | start/end (T), WIP, active/eligible counts (M) | phase evidence, overlap, unknown eligibility (Q) |
| A13 | variant, normalization_revision, cohort, occurrence bridge (K/D) | count, frequency, duration distribution, structural difference score (M) | exact vs approximate, normalization assumptions, evidence and sample size (Q) |

## Consumer questions and drill paths

A01 overview -> A02 time classification -> A03/A04 slow occurrence -> A05 resource -> A06 physical action / A07 actual route -> A09 prerequisite evidence -> A08 configuration comparison -> A11 proposed improvement and review. A12 controls comparison, A10 supports fair baselines, A13 differentiates structural variants from duration-only deviations. This is not a mandatory drill hierarchy: a batch-free cleaning action must remain reachable without inventing an item visit.

MCC-style timeline is evidence navigation; resource and flow graphs show different views of the same occurrence model, not separate untraceable copies. Candidate Loss Explorer, bottleneck, pattern/flow, comparison, opportunity and simulation panels are tracked in [#4336](https://github.com/hjung3113/analytics-platform/issues/4336); one-shot diagnosis in [#4339](https://github.com/hjung3113/analytics-platform/issues/4339). Approved case capture and retrieval in [#4338](https://github.com/hjung3113/analytics-platform/issues/4338). No menu/API changes are approved.

Detailed formulas, joins and rejection cases: [dataset semantics](dataset-semantics.md), [validation plan](dataset-validation.md).
