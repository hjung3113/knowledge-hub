# 설비 동작 배경지식 — 공개 자료 기반 후보 분류

기본 관점: Equipment 전체의 자원·상태·실행 목적을 모델링하며, Wafer Journey는 그중 하나의 관점이다. Carrier/Lot/Job/wafer/port/chamber/slot/robot arm/buffer/shared utility/recipe를 별개 객체 혹은 맥락으로 보존. 실제 이벤트 명칭은 장비마다 다르다. 물리적 동작, 목적, 대상 물질, 발생 조건, 시점, 자원 효과를 독립 축으로 표현한다.

| 영역 | 동작 후보 (표준 EventId가 아님) |
|---|---|
| LP / EFEM | Carrier arrival/departure, dock/undock, clamp/unclamp, latch/lock/unlock, door open/close, mapping/remapping, presence/ID scan, FOUP purge, stage positioning, AMHS handshake |
| Robot / transfer | get/put, exchange/swap, extend/retract, rotate/index, Z move, home, grip/release, vacuum hold, centering, wafer check, retry, reservation |
| LL / Buffer | atmosphere door, vacuum gate, pump down (rough/high vacuum), vent, equalize, leak check, pressure/temperature ready, lift pin/stage/elevator, cooling, buffer load/unload |
| Chamber mechanical | lift pin up/down, stage/pedestal move/rotate/tilt, slit valve, lid seal, clamp/chuck/dechuck, ESC discharge, release verification, electrode/head/gap adjustment, internal relocation |
| Chamber environment | pump/purge, gas switch, flow/pressure stabilization, heater ramp/soak/cooling, backside gas, RF ignition/matching, exhaust/throttle, dispense/drain, endpoint/feedback |
| Non-product run | pre/post lot or job run, pre/post wafer sequence, WAC/dry/wet clean, seasoning/conditioning, dummy/monitor/qualification run, auto leak check, idle recovery/bakeout/reheat, recipe changeover, calibration, preventive maintenance, recovery |
| Control | setup/download/recipe check, host/module handshake, interlock, dispatch/queue/priority/resource reservation, ready checks, alarm, retry, abort, pause, resume |
| Special tool families | track: spin/dispense/EBR/bake/chill; scanner: stage exchange/alignment/exposure; CMP: head/platen/slurry/conditioning; furnace: boat/elevator/batch/purge/ramp; cleaning: brush/megasonic/rinse/dry; inspection: autofocus/scan/measurement; implant: beam setup/scan/dose; ALD: pulse/purge/cycle |

Trigger scope: per wafer / N wafers / carrier / job / lot / recipe change / elapsed time / idle / condition / maintenance / exception / unknown. Material role: product / dummy / monitor / none / unknown. No product wafer is not synonymous with equipment idle. Pre/post label alone does not establish calendar boundary or physical purpose; use mapping evidence and observed phase.

State model per resource: available, occupied, processing, supporting operation, blocked, starved, unavailable, unknown. Distinguish activity intervals from physical occupancy and state, and guard signals from executable actions. Multiple parallel activities do not imply separate physical capacity. Normal necessary support time is not avoidable loss; excessive duration, excessive frequency, avoidable serialization and actual blocking are independent hypotheses.

Canonical action mapping candidate: raw label and source preserved; component, action, purpose, role, trigger, affected resource, prerequisite/resulting state, model/software applicability, evidence and review state. Names can be ambiguous. No global forced normalization or assumed precedence based only on text. Unmapped labels stay unknown.

## 공개 근거
- [Load Port docking, clamping, door and mapping example, US20190362995A1](https://patents.google.com/patent/US20190362995A1/en).
- [Load lock door and pressure, US9817407B2](https://patents.google.com/patent/US9817407B2/en).
- [Lift pin/pedestal transfer, US6935466B2](https://patents.google.com/patent/US6935466B2/en), [chuck release, US20200020564A1](https://patents.google.com/patent/US20200020564A1/en).
- [Pre-lot stabilization and seasoning, US20180267512A1](https://patents.google.com/patent/US20180267512A1/en), [dummy preheat, US20240304502A1](https://patents.google.com/patent/US20240304502A1/en), [clean/seasoning before/after/during product processing, US20100280643](https://patents.google.com/patent/US20100280643).
- [Track coating / EBR, US6784120B2](https://patents.google.com/patent/US6784120B2/en), [CMP head, slurry and conditioner, US20230264317A1](https://patents.google.com/patent/US20230264317A1/en), [wet clean, US20080047582A1](https://patents.google.com/patent/US20080047582A1/en), [batch furnace, US8716147B2](https://patents.google.com/patent/US8716147B2/en).
- [ASML dual-stage parallel alignment/exposure](https://www.asml.com/products/duv-lithography-systems/twinscan-xt1460k).
- [SEMI E10/E79](https://www.semi.org/en/products-services/standards/step/equipment-performance-metrics): upper-level productivity/reliability metrics; no claim of detailed event standard compliance.

Open validation: actual observed event coverage by count, duration, equipment family and critical episodes; confirm aliases/units/state changes and non-product runs with qualified engineers. Native logs may encode the same physical action inside a recipe step or as a separate support event; avoid double counting. Do not shorten or bypass quality/safety prerequisites.

## Related design
[Process-family motion and flow examples](process-family-flows.md) extend the cross-family candidate vocabulary into illustrative routes and analysis questions. [Source catalog](source-dataset-catalog.md) and [analysis catalog](analysis-dataset-catalog.md) define generic logical representations of physical occurrences, resource relationships, support activity and observed flow; they are not actual equipment definitions.
