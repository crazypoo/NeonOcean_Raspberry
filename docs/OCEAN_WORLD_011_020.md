# OCEAN-WORLD-011–020 — ocean/biome catalog V1

This phase is intentionally read-only. No new default spawning, scene activation, GPS permission, world reset, or save schema change. The next bootstrap and world-management phases must explicitly consume the catalog. Existing mixed_ocean and custom scene behavior are unchanged.

| ID | Scope |
|---|---|
| 011 | Five stable ocean identifiers, English/Simplified/Traditional Chinese labels |
| 012 | Fifteen illustrative habitats, three per basin, stable default references |
| 013 | Depth, temperature, salinity, light and seasonal sea-ice parameters |
| 014 | 26 bundled asset identities, taxon vs representative vs functional group |
| 015 | Habitat association, visiting animals separated from resident seed counts |
| 016 | 40 planned region-characteristic species/functional groups, separate from available resources |
| 017 | Illustrative region food paths plus organic nutrient cycle; deep sea marine snow input |
| 018 | Bounded population previews, readiness requirements, resource pack references |
| 019 | Read-only BLE device transaction and authenticated LAN catalog commands |
| 020 | Strict Python catalog validation, Godot loader, regression fixtures and compatibility notes |

Canonical file: godot/data/ocean_catalog_v1.json, catalogVersion 1. The design uses five ocean basins and original illustrative habitat presets, not official IHO or MEOW polygons. Marine Regions and OBIS are reference sources, not a bundled geospatial dataset. No location inference until licensed/versioned geometry is imported and tested. Environmental values are indicative design ranges, not global observed bounds or aquarium advice. Species associations are representative and not a verified occurrence dataset. Generic assets must never be represented as confirmed endemic species. Planned species are not installed or spawnable, including separate precise Antarctic krill and generic krill. Ocean-level features may not occur in the specific local biome.

Every biome is catalog_only; seedPopulation is a proposed count of currently bundled asset IDs, not a verified natural population. Visitors are excluded from seed counts. Arctic deep has no compatible resident seed; the plan is intentionally incomplete rather than introducing tropical proxies. No full ecosystem generation is authorized. Polar thermal profiles, depth layers, surface breathing, marine snow and region-specific trophic simulation require later runtime work. The six stock pools and shape-based existing DIET remain unchanged. The food paths are directional examples (resource to consumer), not all possible relationships, and not a proof of autonomous ecological stability. Nutrient cycling requires a continuing external energy source.

## Protocol
Existing Device V1 request framing, authorization and bounds are reused; no new GATT characteristic. Device info advertises three optional commands. All three work before a world save exists. Same operations allowed by authenticated LAN /v1/device. Responses carry schemaVersion/catalogVersion; unknown IDs, extra fields and writes are rejected.

- {"op":"ocean_catalog"} — five basins and defaults.
- {"op":"ocean_biomes","oceanId":"pacific"} — compact habitat summaries for one basin.
- {"op":"ocean_biome","biomeId":"pacific_reef"} — habitat, preview, available species, candidates, sources and virtual nodes.

Old clients ignore new capabilities. No iOS UI or protocol consumer is changed in this phase; location recommendation is OCEAN-WORLD-031–040. No pack files are claimed to exist.

## Validation
Run python3 -m unittest tests.test_ocean_catalog (or discovery -s tests -p test_ocean_catalog.py); run Godot from project directory with --headless --path godot --script res://tests/ocean_catalog_test.gd from repository root. Existing complete regression and Pi tests still required before declaring validated or releasing OTA.
