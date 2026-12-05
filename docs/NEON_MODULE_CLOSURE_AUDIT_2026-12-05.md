# NeonOcean module closure audit — 2026-12-05

This is a current-source audit of `main` at `2d77490e`. It deliberately keeps
implementation evidence separate from Godot, ARM64, Raspberry Pi, iOS and
provider acceptance. The historical task ledgers are not promoted merely
because a focused Python test passes.

## Current result

| Module | Current source state | Focused local evidence | Still required for a true closure |
|---|---|---:|---|
| PERF | Partial: native numerical, graph, lifecycle, publication, dirty-journal and recovery paths exist; full native authority is not yet the sole owner of every biological/resource domain. | Python 31/31; selected native C++ 7/7; kernel/world/scale ASan+UBSan 3/3 | Godot/GDExtension integration, ARM64 parity, native ownership of the remaining life/resource domains, graphical FPS/thermal and Pi soak/power recovery. |
| SCALE | Source implementation present; release resident cap remains 100 and larger populations remain experimental. Scale LOD/region-budget/render controls are default-on in supported development runs and explicit `0` remains a diagnostic opt-out. | Python 13/13; scale native normal and sanitized pressure runs pass | Integrated 100/200/300/500/1000 runs, ARM64 memory limits, 72h/7d Pi and 7/30-day ecological evidence. |
| DISPLAY | Software presentation, geometry, settings, monitor, handover and physical-mode safety gates are present; physical mode changes remain explicit opt-in. | Python 17/17 | Godot graphical matrix, real HDMI/SPI panel, touch, hotplug, rotation, FPS and recovery evidence. |
| BACKGROUND | Admission, isolated contexts, scheduler, event outbox and recovery are wired. Unset development admission is now default-on; managed release, migration, async/shared conflicts and resource/lock guards remain mandatory. Live world switching remains explicit. | Python 19/19 | Godot execution, real multi-world Pi runtime, 72h/168h continuity, power-loss recovery and live-switch device acceptance. |
| MICRO | Default-on runtime projection with native/reference parity hooks, bounded perception, shelter leases and authored evidence projection. | Python 2/2 | Godot parser/runtime, ARM64 native path, iOS contract, physical/long-soak and ecological validation. |
| COGNITION | Near-complete source implementation: 78.5/80 weighted in the canonical ledger (26 V, 51 I, 3 P). | Targeted Python 6/6 | Full-motion multiday/multigeneration soak, independent scientific review and the physical 200-resident gate (078–080). |
| ADAPTATION | Near-complete source implementation: 96.25% weighted (73 V, 1 I, 6 P). All seven controls are unset=on with explicit `0` opt-out. | Targeted Python 6/6 executed, 1 existing opt-in test skipped | Independent review, complete native numerical ownership, autonomous/multigeneration evidence, cross-version device OTA and physical release evidence (010/059/069/074/078–080). |
| OBSERVE | Source/UI/transport implementation present: 96.25% weighted (13 V, 25 I, 1 P, 1 O). | Python 28/28 | Physical 30-minute/long-run budget evidence, iOS/Pi accessibility and small/large-screen acceptance (039–040). |
| SHARED | Aggregate gate is wired and read-only; canonical 001–100 ledger remains 40 V, 59 P, 1 O, weighted 69.50%. Core 3 and closure 4–6 business gates pass locally but do not replace multi-device evidence. | SHARED focused 14/14; aggregate parser passes | Actual 2–3 Pi mesh, iOS owner control, 72h/power-loss/SQLite/OTA and physical release evidence. |
| PUSH | Business closure 40/40. Provider boundary is intentionally provider-neutral and `ecologyWrites=false`. | PUSH 12/12 | APNs provider, iOS 17+ permission/token rotation/background/tap routing, offline replay and Raspberry restart with leased deliveries. |

## Changes applied in this pass

- Unified implemented development controls with the repository policy: unset
  means enabled and explicit `0` is the diagnostic opt-out for SCALE render/
  simulation controls, DISPLAY render controls and BACKGROUND admission/
  steering paths.
- Kept mandatory admission and ownership guards unchanged.
- Removed `NEONOCEAN_LIVE_WORLD_SWITCH=1` from supervisor default materialization;
  live world switching remains an explicit high-risk operation.
- Kept automatic migration, display handover, physical display control, fault
  injection, benchmark-only paths and incompatible transport modes opt-in.
- Added regression coverage for the default-on render controls and the
  high-risk supervisor exclusions.

## Acceptance boundary

The current Mac environment has no `godot`/`godot4` executable, no SCons/native
GDExtension build, no Raspberry Pi target and no iOS/APNs provider. Therefore
this audit does not mark any missing external acceptance as passed. `git diff
--check`, Python compilation, focused Python tests and selected host native
tests passed; Godot/ARM64/physical results remain pending until those runs are
performed on their supported targets.

