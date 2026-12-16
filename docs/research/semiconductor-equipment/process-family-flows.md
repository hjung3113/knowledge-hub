# Equipment motions and wafer flows by process family

Candidate research taxonomy and independent toy routes; not a recipe, tool schedule, universal physical rule, company sequence, or standard event vocabulary. Read [equipment behavior](equipment-behavior.md) for existing public source references and the cross-family action catalog; [research methods](research-methods.md) for method evidence. Exact route, automation level, pressure regime, resource position and sequence differ by architecture/recipe. These examples are hypotheses for source mapping, not newly verified technical claims.

## Model the flow on several axes
- Object flow: carrier, job, batch, wafer occurrence; visits, transfers, occupancy, repeated visit and exit.
- Resource flow: load/transport/buffer/process/measurement/shared support, capacity, eligibility, positions, reservations, readiness.
- Control flow: setup, guard, start/end, handshake, interlock, exception and recovery; observed vs inferred prerequisite.
- Physical function: component, motion or environmental change, target, purpose, trigger scope, prerequisites/results.
- Non-product activity: conditioning/cleaning/qualification/dummy/monitor/maintenance; exists independently of wafer journey.
- Context: fill/steady/drain/switch/overlap, different lots and routes sharing resources; no assumption of a single active lot or global FIFO.

## Process-family illustrative motion and route candidates

| Family | Possible toy wafer-flow route (only examples) | Action families to investigate | Productivity questions |
|---|---|---|---|
| Lithography track | carrier -> transport -> coat -> bake/chill -> scanner interface -> return/develop -> carrier | dispense/spin, EBR, hot plate, chill plate, handling, buffer dispatch | parallel plate occupancy, scanner coupling, thermal readiness, buffer blocking |
| Exposure/scanner | interface/buffer -> alignment/measurement -> exposure stage -> return | stage exchange, alignment, scan/expose, stage settle, handshake | stage overlap, alignment and exchange, interface starvation, distinguish process from support |
| Dry etch | carrier -> atmospheric handling -> optional load lock -> chamber -> return | pump/vent, gate, stage/pins, chuck/dechuck, gas/pressure stabilization, RF/endpoint, cleaning | chamber imbalance, shared transport and load-lock, pre/post/cleaning cadence |
| PVD/CVD/ALD deposition | carrier -> handling/optional load lock -> precondition -> chamber(s) -> optional cool -> return | vacuum transitions, thermal/gas readiness, deposition, pulse/purge, seasoning, chamber clean | cycle repeat count, parallel modules, thermal readiness, conditioning and bottleneck migration |
| CMP | carrier -> transport -> polishing -> clean/dry -> return | head/platen rotation, conditioning, slurry, transfer, wash/dry | polishing/cleaning balance, conditioning occupancy, handoff constraints |
| Wet clean | carrier -> handling -> clean/rinse/dry or batch station -> return | dispense, brush/megasonic, bath exchange, rinse, spin/dry, carrier/fixture motions | shared wet station, batch fill, rinse/dry overlap, required preparation |
| Thermal/furnace | carrier -> staging -> batch loading -> thermal processing -> cooling -> unload | boat/elevator, purge, ramp/soak/cool, load/unload | batch formation, resource reservation, long-cycle shared service, non-product cycles |
| Implant | carrier -> handling/optional vacuum -> positioning -> implant/scan -> return | beam setup/readiness, scan/dose, stage positioning, handling | setup vs scan, readiness, route-dependent transfer and changeover |
| Inspection/metrology | carrier -> transport -> measurement station -> return | autofocus, alignment, stage scan, measure, data acquisition, retry | sampling/coverage policy, scan recipe, measurement load, retry vs actual defect |
| Generic support | no material required; resource-specific interval | purge, pumpdown, stabilization, WAC/clean, seasoning, calibration, maintenance, idle recovery, safety/exception recovery | necessary support vs excess/repetition, dependencies and cross-lot interference |

Do not interpret this table as order constraints. Some tools omit stages, use batch/parallel/dual-arm flows, or integrate functions differently; a track/scanner split may be two cooperating systems. Establish actual topology and purpose from approved internal source/spec and timestamped evidence.

## Represent the data, not a fixed route
For each visit record object occurrence, resource, entry/exit/occupancy, ordinal, source/destination endpoint and relation evidence. For each motion record physical occurrence, role, component, action family, time, participants and guards. For support work record resource/time, material role (none/unknown permitted), purpose and trigger evidence. Link S04/S05 to S06/S07/S08 via S11, not names/timestamps alone ([source catalog](source-dataset-catalog.md)). Derive A04 item timing, A05 resource occupancy, A06 motion variation, A07 flow, A09 blockers, A12 phase and A13 structural variants ([analysis catalog](analysis-dataset-catalog.md)).

Example: two lots share one robot; preparation, buffer recovery and other-lot robot movement overlap. One item waits without implying whole-equipment idle. See [synthetic multi-lot example](fixtures/multi-lot-wait.json). Distinguish item perspective from asset output over a defined horizon.

## Internal mapping checklist
For each tool family confirm resource topology and parallel capacity, actual action occurrence boundaries, route variants, material roles and trigger scopes, pre/post/non-product activities, readiness/reservation/release signals, exception and recovery, source precision and incomplete records, evidence and review owner. Unknown/unmapped labels remain separate. Do not share actual internal mapping or values externally.
