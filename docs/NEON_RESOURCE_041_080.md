# NEON-RESOURCE-041–080 — authored resource engine 2.0.0 continuation

Development main, not a completed hardware acceptance or a software OTA release. Retains V1 manifests and the existing signed data-only ZIP, registry schema and world-local saved resident spec. New V2 profiles require minEngineVersion 2.0.0. The catalog advertises discrete feature flags; no arbitrary code or unsigned resource execution. The five-pool official material ledger remains in force; the six-pool shadow acceptance is separate.

| Tasks | Implementation evidence | Remaining acceptance/scope |
|---|---|---|
| 041–045 | Genetics mutation rate 0..0.25, mutation strength 0.25..1, optional protogyny for egg-laying fish. Pinned profile mating fence and mixed-version sex-transition fence. | Godot reproduction/restore and long-run lineage tests; richer trait inheritance and sex-specific strategies. |
| 046–050 | Existing parental care; explicit mutualist IDs, same-species cooperative hunt, stress-based social effects. Both custom partners must opt in; built-in partner retains its original spec. | Richer group leadership, dynamic family/social organization and real sustained observations. |
| 051–055 | Signed combat powerFactor 0.75..1.25 and defendGroup; use actual nearby hunts only; explicit prey eligibility and pack leader fence. | Real group-defense/pack predation tests; custom cleaning and additional defensive tactics. |
| 056–060 | Optional localSeasonal in mobile regional species; existing seasonal window, health and protected-resident gates. | Cross-world custom migration, coordinated source/destination transaction and real migration test. No automatic cross-world movement introduced. |
| 061–065 | Authored reef/grass/algae substrate, growthFactor 0.25..2 and lightRequired; finite carbonate/sediment compartments. | Independent custom scene/bed environment assets and measured substrate/visual acceptance. |
| 066–070 | Metabolic rate factor 0.5..2, assimilation 0.25..0.85 and excretion base seconds 30..600 plus existing deterministic jitter; conserved digestive/gut transfers. | Long natural ecology soak and explicit five-pool residual verification under mixed authored populations. |
| 071–075 | iOS expert typed JSON, insertion of non-destructive examples, simple temperament and existing growth presets; zh-Hans/zh-Hant/en. | Dedicated typed UI for all profiles, device-aware upload gating and true iPhone testing. |
| 076–080 | V2 signed pack install/rejection test, runtime fixture, Swift protocol tests; existing ARM64/GDScript CI includes resource_profiles_v2_test. | Actual full Python/Godot/Xcode CI, signed update/rollback and Pi+iPhone acceptance. |

Runtime settings are gameplay approximations, not measured biology. A custom prey/mutualist requires a declared resource dependency unless bundled. Mutualism never overrides a predator/prey edge. Existing signed resident specs are pinned; changing an installed version does not rewrite resident age, genomes or lineage. Custom group defense does not confer invulnerability or bypass region checks. Local migration is within one running tank, not an inter-world transfer. Substrate accretion is a separate bounded mineral/geometric model, not additional nutritional mass.

Evidence at authoring: isolated extracted Python and Swift 6.2 profile validators (before combat extension) each passed 4 positive and 14 negative cases. Full repository checkout unavailable in current execution environment (DNS), no Godot or Xcode available; newly committed regression files have not been executed. No task group is declared fully accepted.

Run on a trusted checkout:
```sh
python3 -m unittest discover -s tests -p test_ota.py -v
godot --headless --path godot --script res://tests/resource_profiles_v2_test.gd
```
Use existing full runtime regression workflow for both backends, then on Pi/iPhone verify V1 and V2 install, live profiles, save/reload, world switching and signed OTA rollback. Do not overwrite existing world databases for acceptance.
