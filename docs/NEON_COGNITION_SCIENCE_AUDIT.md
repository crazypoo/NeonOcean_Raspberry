# COGNITION-010 qualitative source and catalogue scope audit

Review date: 2026-12-02. First-party engineering/source review, **not independent peer review**, not empirical calibration and not certification of runtime behavior (COGNITION-079 remains open).

## Source checks

| Reference key | Verified source | Actual scope / allowed qualitative statement | Not supported by this source |
|---|---|---|---|
| orca | [NOAA Fisheries: Killer Whale Science](https://www.fisheries.noaa.gov/species/killer-whale/science) | Eastern North Pacific ecotypes differ in diet and learned hunting traditions; cooperative hunting is documented; resident fish, transient mammals/squid, offshore fish including sharks. | Numerical prey weights, deterministic role rotation, genetically inherited tactics, universal behavior or individual identification from ocean/biome. |
| dolphin | [Krützen et al., 2005](https://pmc.ncbi.nlm.nih.gov/articles/PMC1157020/); [Wild et al., 2019](https://pmc.ncbi.nlm.nih.gov/articles/PMC6685002/) | Shark Bay bottlenose dolphin sponge-tool use shows maternal social transmission. | Active teaching of every calf, generic dolphin resource taxonomic identification, identical behavior in other dolphins or pilot whales. |
| dolphin_cooperation | [Gazda et al., 2005](https://pubmed.ncbi.nlm.nih.gov/15695203/) | Driver/barrier specialization in group-hunting Tursiops truncatus at Cedar Key, Florida. | Universal roles, exact movement, all dolphin species, simulator thresholds. |
| dolphin_play | [Two captive Tursiops truncatus calves, 2021](https://pubmed.ncbi.nlm.nih.gov/33890533/) | Observational play ethogram and individual differences in two calves. | Universal play frequency or compulsory reciprocity. |
| humpback | [Allen et al., 2013](https://pubmed.ncbi.nlm.nih.gov/23620054/) | Social transmission of lobtail feeding in a humpback population over 27 years. | Applying lobtail evidence to blue, right or bowhead whales; instant copying of food memory. |
| sperm_whale_culture | [Whitehead, 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC10776220/) | Sperm whale clans and learned vocal dialects; review of social culture. | Specific feeding demonstration mechanism, simulated food observation thresholds. |
| octopus | [Kuba et al., 2006](https://pubmed.ncbi.nlm.nih.gov/16893255/) | Experimental object exploration, habituation and play-like activities in Octopus vulgaris. | Generic octopus identification, other octopus species' object manipulation, 2D stand-off inspection as real play. |
| shark | [Smart sharks: review](https://pmc.ncbi.nlm.nih.gov/articles/PMC9877065/) | Learning and spatial cognition in studied chondrichthyans. | All shark and ray species have the same abilities, memory sizes or decision weights. |
| fish | [Salena et al., 2021](https://pubmed.ncbi.nlm.nih.gov/33595750/) | Review of fish cognition research, including learned behaviors and comparative methods. | Universal cognition, uniform individual ability, simulated memory size and cadence. |

## Catalogue coverage

Static cross-check of `godot/data/species.json` and `godot/data/micro_perception_evidence_v1.json`: 120 unique resource IDs on each side, no missing or additional IDs. The table mirrors the current source-selection branches in `cognition_profiles.gd`; it is a static audit, not a Godot execution result. Classification comes from the reviewed sensory catalogue, not a rendering shape used as a taxonomic identity.

- same_species_limited_context: 3 resources; evidence for a studied species/population and specific behavior only.
- taxonomic_analogy: 14 resources; analogous studies, not confirmation for the resource's exact identity.
- taxonomic_review_context: 43 resources; review evidence for studied members of a taxonomic group, not species-specific confirmation.
- no_specific_source: 60 resources; no mapped cognition reference in this implementation, NOT proof that the organisms cannot learn or respond.

| Applicability | Reference keys | Resource IDs |
|---|---|---|
| taxonomic_review_context | fish | neon_fish, clownfish, seahorse, pacific_bluefin_tuna, atlantic_cod, atlantic_herring, atlantic_goliath_grouper, seychelles_anemonefish, arctic_cod, antarctic_silverfish, wolf_eel, west_indian_ocean_coelacanth, deep_sea_anglerfish, garibaldi, california_sheephead, pacific_halibut, chum_salmon, pacific_sardine, black_rockfish, atlantic_mackerel, haddock, european_hake, atlantic_bluefin_tuna, queen_angelfish, stoplight_parrotfish, powder_blue_tang, regal_angelfish, moorish_idol, humphead_wrasse, giant_trevally, indian_mackerel, longnose_butterflyfish, shorthorn_sculpin, arctic_char, capelin, antarctic_toothfish, mackerel_icefish |
| taxonomic_review_context | shark | shark, greenland_shark, reef_manta_ray, whale_shark, tiger_shark, oceanic_manta |
| same_species_limited_context | orca | orca |
| taxonomic_analogy | humpback | blue_whale, north_atlantic_right_whale, bowhead_whale |
| taxonomic_analogy | dolphin, dolphin_cooperation, dolphin_play | dolphin |
| no_specific_source | — | seal, squid, shrimp, jellyfish, krill, crab, hermit_crab, sea_turtle, coral, sea_anemone, starfish, sea_snail, seaweed, phytoplankton, zooplankton, hawaiian_monk_seal, japanese_spider_crab, queen_conch, seagrass, ringed_seal, ice_algae, leopard_seal, antarctic_krill, giant_squid, cold_water_coral, kelp, sea_otter, american_lobster, dugong, walrus, emperor_penguin, adelie_penguin, crabeater_seal, deep_sea_brittle_star, sea_cucumber, sea_urchin, california_sea_lion, crown_of_thorns, giant_clam, gray_seal, caribbean_spiny_lobster, atlantic_sea_scallop, giant_tiger_prawn, northern_shrimp, bearded_seal, harp_seal, hooded_seal, arctic_copepod, weddell_seal, southern_elephant_seal, chinstrap_penguin, gentoo_penguin, crystal_krill, antarctic_squid, green_sea_turtle, hawksbill_turtle, moon_jelly, tube_worm, marine_diatoms, marine_dinoflagellates |
| taxonomic_analogy | octopus | octopus, giant_pacific_octopus, common_octopus |
| same_species_limited_context | humpback | humpback_whale |
| taxonomic_analogy | dolphin | pilot_whale, beluga, narwhal, harbor_porpoise |
| same_species_limited_context | sperm_whale_culture | sperm_whale |
| taxonomic_analogy | dolphin, dolphin_cooperation | indian_ocean_humpback_dolphin, pacific_white_sided_dolphin, indian_ocean_bottlenose |

## Mechanism-level limitations and review gates

- Tier, decision budgets, 8-record cap, reinforcement increments, age scaling, decay, spatial pixels, fear/curiosity scores, candidate utility, role swaps, prey weights, guidance time windows and reciprocity checks are game approximations. None is fitted to these sources.
- Social learning is not synonymous with active teaching; observed associations or food receipts are not proof of deliberate instruction. Species identity and ecological permissions remain separate.
- Generic names (including dolphin, Indian Ocean bottlenose, octopus and common octopus) are unresolved in the catalogue; related research is explicitly an analogy.
- Response-only is a simulation budget/model choice and does not assert absence of biological information processing. Other uncited mobile resources are simulation approximations; custom species receive no mapped cognition source on the basis of appearance.
- Existing behavior and persistence contracts are unchanged by this metadata audit. `evidence_for_spec` exposes scope and non-empirical calibration status separately from hot-path decisions. The catalogue regression tests source IDs, applicability, missing sources and absence of independent-review claims.
- COGNITION-010: first-party reference and scope audit implemented. Godot cognition runtime suite, including catalogue evidence assertions, passed on reference and both native hosted runners at 85a67e1; this verifies implementation scope, not biological validity. COGNITION-079: independent scientific review remains outstanding; no independent reviewer has signed this document.

## COGNITION-079 independent review handoff (unsigned)

Use the exact reviewed Git commit and catalogue/profile revisions. Review all 120 resource IDs against the classifications and source keys in the scope table; record missing or mismatched scope rather than substituting a related species. Require explicit distinctions between qualitative findings, taxonomic analogy, numerical game parameters, individual plasticity and inherited traits. Recheck source URLs, population/context limitations, social learning versus teaching, and the no-specific-source disclosures. For every disputed behavior record resource ID, mechanism, source, issue, proposed correction and retest. The reviewer must record identity, relevant qualifications, conflicts of interest, review date, source commit, covered IDs, outstanding issues and an explicit accept/revise verdict. A first-party code review or CI pass cannot satisfy this gate. No reviewer has been appointed or signed; no independent acceptance is asserted.