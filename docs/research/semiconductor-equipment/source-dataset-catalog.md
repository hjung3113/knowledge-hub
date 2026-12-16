# Source dataset catalog — generic logical research model

Status: Candidate. This is a synthetic field dictionary, not a company schema, standard-log specification, API or physical DDL. All names below are independently proposed logical aliases. In-house owners map actual sources, cardinality and meanings; unsupported values remain unknown. See [behavior vocabulary](equipment-behavior.md), [process-family flows](process-family-flows.md) and [semantic rules](dataset-semantics.md).

## Common envelope

| Logical field | Type / role | Meaning |
|---|---|---|
| scope_key, asset_key | opaque ID / key | site namespace and equipment identity, not assumed globally unique |
| occurrence_key | opaque ID / key | stable physical occurrence, independent of timestamp, name or material participation |
| observed_start, observed_end | timestamp / time | original measured bounds, nullable |
| effective_start, effective_end | timestamp / time | approved analysis bounds, nullable; distinguish repair/inference |
| observation_kind | enum / dimension | observed / repaired / inferred / censored / missing |
| source_ref, source_revision | opaque reference / lineage | source locator and input version |
| transform_revision, quality_flags | string / set | reproducible transform and known issues |

Use envelope as applicable, not mandatory columns on every physical table. IDs and versions are disambiguated within their namespace. Time units and source clock semantics must be explicit.

## Catalog

Fields in the following sections use types ID (identifier), T (time), D (duration), N (count), C (category), B (boolean), V (typed value), R (reference). Each row of the table lists logical fields and their meaning.

### S01 — Asset and resource master (dimension, versioned)
Grain: one asset or resource and valid version. Source: approved asset/topology records. Join: scope + asset/resource + as-of time.
| Fields | Type | Meaning |
|---|---|---|
| asset_key, resource_key, parent_resource | ID | identity and resource hierarchy |
| site_group, area_group, tool_family, maker_family, model_family | C | comparison dimensions, not inferred from names |
| resource_role, software_revision | C | function and configuration version |
| capacity, slot_count | N | valid capacity if known |
| valid_from, valid_to | T | validity; nonoverlap required |
| topology_revision, eligibility_ref | R | permitted routes/resource capabilities |

### S02 — Production execution / completion (fact)
Grain: one execution occurrence, or one distinct completion event (separate view, never sum both). Source: production management / execution milestones.
| Fields | Type | Meaning |
|---|---|---|
| execution_key, batch_key, asset_key | ID | occurrence and parent context |
| operation_family, product_family, recipe_family | C | stratification |
| start_at, end_at, completed_at | T | documented lifecycle boundaries |
| input_count, output_count, accepted_count, rework_count | N | separate policies; accepted count not inferred |
| outcome, completion_basis | C | completion/abort/unknown and count rule |

### S03 — Asset/resource state (interval)
Grain: one state segment on one resource, one state axis. Source: state history.
| Fields | Type | Meaning |
|---|---|---|
| segment_key, resource_key | ID | physical state occurrence/resource |
| state_axis, state_class, state_detail | C | e.g. operational vs occupancy; not silently collapsed |
| reason_category, planned_flag | C/B | documented reason and planned status |
| start_at, end_at, duration | T/T/D | observed or approved bounds |
| availability_basis, evidence_ref | C/R | evidence supporting state; unknown != idle |

### S04 — Batch/lot journey (trace)
Grain: one batch visit, not unique material ID. Source: carrier/lot lifecycle.
| Fields | Type | Meaning |
|---|---|---|
| batch_visit_key, batch_key, carrier_visit_key, execution_key | ID | repeat visits and associations |
| asset_key, operation_family, recipe_family | ID/C | execution context |
| arrival_at, load_at, process_start_at, process_end_at, unload_at, departure_at | T | individually defined milestones, nullable if not observed |
| material_count, visit_ordinal | N | declared quantity and repeat occurrence |
| completion_status | C | terminal state |

### S05 — Item/wafer journey (trace)
Grain: one material visit to equipment, repeat/rework separate. Source: wafer lifecycle, job/lot relation.
| Fields | Type | Meaning |
|---|---|---|
| item_visit_key, material_key, batch_visit_key, job_key | ID | occurrence and qualified parent context |
| carrier_slot, input_ordinal, output_ordinal | N | observed positions and order, not presumed FIFO |
| entry_at, exit_at, completed_at | T | journey and completion boundaries |
| material_role, result | C | product/dummy/monitor/unknown; outcome |
| route_ref, recipe_family | R/C | actual route and applicable recipe |

### S06 — Processing activity (interval)
Grain: one physical processing occurrence; a multi-item process remains one action.
| Fields | Type | Meaning |
|---|---|---|
| activity_key, resource_key, execution_key | ID | activity and module context |
| process_family, recipe_family, step_label | C | approved semantic families |
| step_ordinal, repeat_ordinal | N | sequence along appropriate hierarchy |
| start_at, end_at, duration | T/T/D | processing interval |
| completion_status, material_role | C | outcome, product/non-product/unknown |
| participant_link_ref | R | qualified links to all participating objects |

### S07 — Transfer activity (interval + route)
Grain: one physical transfer action according to the mapped source's boundary (pick/place/move may be separate linked actions).
| Fields | Type | Meaning |
|---|---|---|
| activity_key, actuator_key, arm_key | ID | action and resource |
| from_resource, to_resource, from_position, to_position | ID | endpoint locations; unknown permitted |
| motion_kind, transfer_context | C | mapped action type, route/context |
| start_at, end_at, duration | T/T/D | physical interval |
| sequence_ordinal, participant_link_ref | N/R | ordering and carried item links |

### S08 — Function / component action (interval)
Grain: one physical or logical action occurrence, may also be standalone support work.
| Fields | Type | Meaning |
|---|---|---|
| action_key, resource_key, component_key | ID | occurrence, component and resource |
| raw_label_ref, action_family, purpose, trigger_scope | R/C | preserve original evidence and semantic mapping |
| parent_activity_ref, participant_link_ref | R | optional relationships; do not force nesting |
| start_at, end_at, duration | T/T/D | measured action span |
| status, mapping_review_state | C | outcome and verified/candidate/unknown mapping |

### S09 — Alarm/exception history (interval or instant)
Grain: one alarm occurrence, distinguish repeated raise/clear pairs.
| Fields | Type | Meaning |
|---|---|---|
| alarm_occurrence_key, asset_key, resource_key | ID | alarm and scope |
| alarm_family, severity, message_ref | C/C/R | approved classification and source evidence |
| raised_at, cleared_at | T | observed bounds; clear may be missing |
| duration, resolution_status | D/C | duration if known, not automatic downtime |

### S10 — Configuration/recipe history (versioned snapshot/change)
Grain: one parameter identity in one scoped revision, one observation or effective interval. Source: snapshots/change audit.
| Fields | Type | Meaning |
|---|---|---|
| setting_key, asset_key, resource_key, recipe_revision | ID | complete scoped identity |
| category, value_kind, unit | C | typed meaning and unit; unknown allowed |
| value | V | observed value, missing distinct from zero |
| observed_at, effective_from, effective_to | T | collection != effective time |
| change_ref, effective_certainty | R/C | provenance and effective-time evidence |

### S11 — Qualified relationships, capacity and readiness (supporting facts)
Grain: one qualified object/occurrence relation, or one resource eligibility/capacity/state interval. Make independent tables/views.
| Fields | Type | Meaning |
|---|---|---|
| relation_key, source_object, target_object, role | ID/ID/ID/C | many-to-many participants, ownership, route |
| valid_from, valid_to, observed_at | T | point-in-time link |
| resource_key, eligible_family, capacity, readiness_state | ID/C/N/C | separately observed eligibility/ready/slot |
| evidence_ref, certainty | R/C | observed vs inferred; missing readiness is unknown |

S11 is essential for batch, non-product work, parallel modules and overlapping lots. One occurrence may involve several items/resources; timestamp equality is not its key. See [join rules](dataset-semantics.md).
