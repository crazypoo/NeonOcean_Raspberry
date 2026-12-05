extends RefCounted
const Graph=preload("res://core/world_graph.gd")
const Rendezvous=preload("res://core/shared_rendezvous.gd")
var graph_kernel=null
const Vitals=preload("res://core/vital_state.gd")
## Artificial life with referenced biological ages for explicitly identified taxa.
## Other profiles and simulated genetics are gameplay approximations.
const StageDiet=preload("res://core/life_stage_diet.gd")
const AUDITED_REPRESENTATIVES=["neon_fish","shark","dolphin","seal","squid","shrimp","jellyfish","clownfish","seahorse","octopus","krill","crab","hermit_crab","sea_turtle","coral","sea_anemone","starfish","sea_snail","seaweed","phytoplankton","zooplankton","pilot_whale","seagrass","ice_algae","cold_water_coral","kelp","deep_sea_anglerfish","deep_sea_brittle_star","sea_cucumber","sea_urchin","crown_of_thorns","giant_clam","longnose_butterflyfish","indian_ocean_bottlenose","arctic_copepod","antarctic_squid","moon_jelly","common_octopus","tube_worm","marine_diatoms","marine_dinoflagellates"]
const SOURCE_CONTEXT_AGES=["blue_whale","humpback_whale","orca","sperm_whale"]
const Health=preload("res://core/health_history.gd")
const Balance=preload("res://core/ecobalance.gd")
const MODES := ["view", "pet", "natural"]
const Capacity=preload("res://core/capacity_contract.gd")
const MAX_LINEAGE := Capacity.LINEAGE
const PROFILE_VERSION := 4
const YEAR_SECONDS := 31557600.0
# Male/female maturity and reference lifespan (years), gestation (months),
# calving interval (years). Estimates, not fixed biological death dates.
# All built-in IDs use biological-scale references; generic IDs use explicitly
# documented representative estimates. Never infer biology from render shape.
const V3_IDS := ["blue_whale","humpback_whale","orca","sperm_whale"]
const REAL_AGE := {
	"blue_whale":[10.0,10.0,85.0,85.0,11.0,2.5],
	"humpback_whale":[7.0,7.0,85.0,85.0,11.0,2.5],
	"orca":[15.0,11.5,30.0,50.0,16.5,5.0],
	"sperm_whale":[20.0,9.0,60.0,60.0,15.0,6.0],
	"neon_fish":[0.5,0.5,5.0,5.0,0.1,0.05],
	"shark":[5.0,5.0,15.0,15.0,11.0,2.0],
	"dolphin":[10.0,8.0,40.0,40.0,12.0,4.5],
	"seal":[5.0,4.0,25.0,30.0,10.5,1.0],
	"squid":[0.5,0.5,1.0,1.0,0.7,0.1],
	"shrimp":[0.25,0.25,2.0,2.0,0.5,0.08],
	"jellyfish":[0.2,0.2,0.83,0.83,0.5,0.1],
	"clownfish":[1.0,1.0,10.0,10.0,0.25,0.05],
	"seahorse":[0.5,0.5,4.0,4.0,0.6,0.08],
	"octopus":[0.5,0.5,1.25,1.25,1.5,0.25],
	"krill":[2.5,2.5,6.0,6.0,7.0/30.4375,0.25],
	"crab":[1.0,1.0,5.0,5.0,0.75,0.25],
	"hermit_crab":[0.5,0.5,5.0,5.0,0.75,0.25],
	"sea_turtle":[30.0,30.0,80.0,80.0,2.0,3.0],
	"coral":[2.0,2.0,30.0,30.0,0.5,0.1],
	"sea_anemone":[1.0,1.0,20.0,20.0,0.5,0.1],
	"starfish":[1.0,1.0,10.0,10.0,1.0,0.5],
	"sea_snail":[0.5,0.5,3.0,3.0,0.5,0.25],
	"seaweed":[0.25,0.25,2.0,2.0,0.25,0.1],
	"phytoplankton":[0.0005,0.0005,0.003,0.003,0.02,0.003],
	"zooplankton":[0.04,0.04,0.2,0.2,0.15,0.025],
	"pilot_whale":[10.0,10.0,40.0,60.0,14.0,4.5],
	"giant_pacific_octopus":[2,2,4,4,6,1],
	"hawaiian_monk_seal":[5,5,30,30,10.5,1],
	"pacific_bluefin_tuna":[5,5,20,20,0.1,0.25],
	"japanese_spider_crab":[4,4,50,50,1,1],
	"atlantic_cod":[3,3,20,20,0.3,1],
	"atlantic_herring":[3,3,15,15,0.25,0.5],
	"north_atlantic_right_whale":[10,10,70,70,12,4],
	"atlantic_goliath_grouper":[5,6,35,35,0.1,1],
	"queen_conch":[3,3,20,20,0.15,0.5],
	"indian_ocean_humpback_dolphin":[10,9,40,40,12,4],
	"seychelles_anemonefish":[1,1,10,10,0.25,0.1],
	"seagrass":[0.4,0.4,5,5,0.5,0.25],
	"beluga":[10,8,60,60,14,3],
	"bowhead_whale":[25,25,150,150,13,4],
	"greenland_shark":[120,150,300,300,18,5],
	"arctic_cod":[2,2,7,7,0.5,1],
	"ringed_seal":[5,5,35,35,11,1],
	"ice_algae":[0.001,0.001,0.02,0.02,0.02,0.003],
	"leopard_seal":[4,4,25,25,11,1],
	"antarctic_silverfish":[5,5,14,14,1,1],
	"antarctic_krill":[2.5,2.5,6,6,0.23,0.25],
	"giant_squid":[1,1,3,3,0.5,0.5],
	"cold_water_coral":[4,4,100,100,1,1],
	"kelp":[0.4,0.4,5,5,0.5,0.25],
	"sea_otter":[3,3,18,18,8,1],
	"wolf_eel":[4,4,20,20,2,1],
	"american_lobster":[6,6,45,45,9,1],
	"dugong":[10,10,65,65,14,4],
	"west_indian_ocean_coelacanth":[50,60,100,100,60,5],
	"reef_manta_ray":[10,10,40,40,13,3],
	"whale_shark":[25,25,90,90,12,3],
	"narwhal":[10,10,60,60,14,3],
	"walrus":[8,8,35,35,15,3],
	"emperor_penguin":[5,5,20,20,2.1,1],
	"adelie_penguin":[4,4,18,18,1.2,1],
	"crabeater_seal":[4,4,30,30,11,1],
	"deep_sea_anglerfish":[2,2,15,15,0.6,1],
	"deep_sea_brittle_star":[1,1,8,8,0.5,0.5],
	"sea_cucumber":[2,2,12,12,0.4,1],
	"sea_urchin":[3,3,20,20,0.3,1],
	"garibaldi":[3,3,20,20,0.2,1],
	"california_sheephead":[4,4,20,20,0.2,1],
	"pacific_halibut":[7,7,40,40,0.3,1],
	"chum_salmon":[3,3,6,6,0.5,1],
	"pacific_sardine":[2,2,12,12,0.15,0.5],
	"black_rockfish":[5,5,45,45,0.4,1],
	"california_sea_lion":[5,5,25,25,11,1],
	"pacific_white_sided_dolphin":[8,8,40,40,11,3],
	"crown_of_thorns":[2,2,7,7,0.25,1],
	"giant_clam":[5,5,70,70,0.2,1],
	"atlantic_mackerel":[3,3,20,20,0.15,1],
	"haddock":[3,3,15,15,0.25,1],
	"european_hake":[3,3,18,18,0.2,1],
	"atlantic_bluefin_tuna":[5,5,30,30,0.1,1],
	"harbor_porpoise":[4,4,20,20,10.5,1],
	"gray_seal":[5,5,30,30,11,1],
	"queen_angelfish":[2,2,15,15,0.1,1],
	"stoplight_parrotfish":[2,2,15,15,0.1,1],
	"caribbean_spiny_lobster":[3,3,20,20,0.8,1],
	"atlantic_sea_scallop":[2,2,20,20,0.3,1],
	"powder_blue_tang":[2,2,15,15,0.1,1],
	"regal_angelfish":[2,2,15,15,0.1,1],
	"moorish_idol":[2,2,8,8,0.1,1],
	"humphead_wrasse":[5,5,30,30,0.2,1],
	"giant_trevally":[4,4,25,25,0.1,1],
	"indian_mackerel":[1,1,6,6,0.1,0.5],
	"longnose_butterflyfish":[2,2,10,10,0.1,1],
	"indian_ocean_bottlenose":[9,9,40,40,12,3],
	"tiger_shark":[8,8,35,35,15,3],
	"giant_tiger_prawn":[0.7,0.7,3,3,0.6,0.2],
	"shorthorn_sculpin":[3,3,15,15,0.5,1],
	"arctic_char":[4,4,20,20,0.6,1],
	"capelin":[2,2,6,6,0.3,1],
	"northern_shrimp":[3,3,8,8,0.6,1],
	"bearded_seal":[5,5,30,30,11,1],
	"harp_seal":[5,5,30,30,11,1],
	"hooded_seal":[5,5,30,30,11,1],
	"arctic_copepod":[0.5,0.5,2,2,0.1,0.5],
	"weddell_seal":[5,5,25,25,11,1],
	"southern_elephant_seal":[6,6,20,20,11,1],
	"chinstrap_penguin":[4,4,20,20,1.2,1],
	"gentoo_penguin":[3,3,20,20,1.2,1],
	"antarctic_toothfish":[14,14,40,40,0.5,1],
	"mackerel_icefish":[3,3,12,12,0.6,1],
	"crystal_krill":[2,2,5,5,0.23,0.5],
	"antarctic_squid":[1,1,3,3,0.5,0.5],
	"green_sea_turtle":[25,25,70,70,2,3],
	"hawksbill_turtle":[20,20,60,60,2,3],
	"oceanic_manta":[12,12,45,45,13,3],
	"moon_jelly":[0.15,0.15,1,1,0.3,0.2],
	"common_octopus":[0.8,0.8,2,2,1,0.5],
	"tube_worm":[1,1,12,12,0.4,1],
	"marine_diatoms":[0.0005,0.0005,0.003,0.003,0.02,0.003],
	"marine_dinoflagellates":[0.0005,0.0005,0.004,0.004,0.02,0.004]
}
# Species-specific reproductive policy: kind, breeding habitat, representative
# simulated offspring min/max (not real clutch size), parental care,
# single reproductive episode, protandry. Separate from motion/visual classes.
# Non-water breeding habitats are deliberately unavailable in the current engine.
const REPRODUCTION := {
	"neon_fish":["egg","water",2,5,0.2,false,false],
	"shark":["live","water",1,2,0.2,false,false],
	"orca":["live","water",1,1,0.8,false,false],
	"blue_whale":["live","water",1,1,0.8,false,false],
	"dolphin":["live","water",1,1,0.8,false,false],
	"seal":["live","shore",1,1,0.8,false,false],
	"squid":["egg","water",2,4,0.2,false,false],
	"shrimp":["egg","water",2,4,0.2,false,false],
	"jellyfish":["egg","water",2,3,0.2,false,false],
	"clownfish":["egg","water",2,4,0.8,false,true],
	"seahorse":["male_brood","water",2,4,0.8,false,false],
	"octopus":["egg","water",2,4,0.8,true,false],
	"krill":["egg","water",2,3,0.2,false,false],
	"crab":["egg","water",2,4,0.2,false,false],
	"hermit_crab":["egg","water",2,3,0.2,false,false],
	"sea_turtle":["egg","shore",2,4,0.2,false,false],
	"coral":["bud","water",1,2,0.2,false,false],
	"sea_anemone":["bud","water",1,2,0.2,false,false],
	"starfish":["egg","water",1,3,0.2,false,false],
	"sea_snail":["egg","water",1,3,0.2,false,false],
	"seaweed":["bud","water",1,2,0.2,false,false],
	"phytoplankton":["bud","water",1,2,0.2,false,false],
	"zooplankton":["egg","water",1,3,0.2,false,false],
	"humpback_whale":["live","water",1,1,0.8,false,false],
	"pilot_whale":["live","water",1,1,0.8,false,false],
	"sperm_whale":["live","water",1,1,0.8,false,false],
	"giant_pacific_octopus":["egg","water",2,4,0.8,true,false],
	"hawaiian_monk_seal":["live","shore",1,1,0.8,false,false],
	"pacific_bluefin_tuna":["egg","water",2,5,0.2,false,false],
	"japanese_spider_crab":["egg","water",2,4,0.2,false,false],
	"atlantic_cod":["egg","water",2,5,0.2,false,false],
	"atlantic_herring":["egg","water",2,5,0.2,false,false],
	"north_atlantic_right_whale":["live","water",1,1,0.8,false,false],
	"atlantic_goliath_grouper":["egg","water",2,5,0.2,false,false],
	"queen_conch":["egg","water",1,3,0.2,false,false],
	"indian_ocean_humpback_dolphin":["live","water",1,1,0.8,false,false],
	"seychelles_anemonefish":["egg","water",2,4,0.8,false,true],
	"seagrass":["bud","water",1,2,0.2,false,false],
	"beluga":["live","water",1,1,0.8,false,false],
	"bowhead_whale":["live","water",1,1,0.8,false,false],
	"greenland_shark":["live","unknown",1,2,0.2,false,false],
	"arctic_cod":["egg","water",2,5,0.2,false,false],
	"ringed_seal":["live","ice",1,1,0.8,false,false],
	"ice_algae":["bud","water",1,2,0.2,false,false],
	"leopard_seal":["live","ice",1,1,0.8,false,false],
	"antarctic_silverfish":["egg","water",2,5,0.2,false,false],
	"antarctic_krill":["egg","water",2,3,0.2,false,false],
	"giant_squid":["egg","water",2,4,0.2,false,false],
	"cold_water_coral":["bud","water",1,2,0.2,false,false],
	"kelp":["bud","water",1,2,0.2,false,false],
	"sea_otter":["live","water",1,1,0.8,false,false],
	"wolf_eel":["egg","water",2,5,0.8,false,false],
	"american_lobster":["egg","water",2,4,0.2,false,false],
	"dugong":["live","water",1,1,0.8,false,false],
	"west_indian_ocean_coelacanth":["live","deep",1,1,0.2,false,false],
	"reef_manta_ray":["live","water",1,1,0.2,false,false],
	"whale_shark":["live","water",1,3,0.2,false,false],
	"narwhal":["live","water",1,1,0.8,false,false],
	"walrus":["live","ice",1,1,0.8,false,false],
	"emperor_penguin":["egg","ice",1,1,0.8,false,false],
	"adelie_penguin":["egg","shore",1,2,0.8,false,false],
	"crabeater_seal":["live","ice",1,1,0.8,false,false],
	"deep_sea_anglerfish":["egg","deep",2,5,0.2,false,false],
	"deep_sea_brittle_star":["egg","deep",1,3,0.2,false,false],
	"sea_cucumber":["egg","water",1,3,0.2,false,false],
	"sea_urchin":["egg","water",1,3,0.2,false,false],
	"garibaldi":["egg","water",2,5,0.8,false,false],
	"california_sheephead":["egg","water",2,5,0.2,false,false],
	"pacific_halibut":["egg","water",2,5,0.2,false,false],
	"chum_salmon":["egg","freshwater",2,5,0.2,true,false],
	"pacific_sardine":["egg","water",2,5,0.2,false,false],
	"black_rockfish":["live","water",1,3,0.2,false,false],
	"california_sea_lion":["live","shore",1,1,0.8,false,false],
	"pacific_white_sided_dolphin":["live","water",1,1,0.8,false,false],
	"crown_of_thorns":["egg","water",1,3,0.2,false,false],
	"giant_clam":["egg","water",1,2,0.2,false,false],
	"atlantic_mackerel":["egg","water",2,5,0.2,false,false],
	"haddock":["egg","water",2,5,0.2,false,false],
	"european_hake":["egg","water",2,5,0.2,false,false],
	"atlantic_bluefin_tuna":["egg","water",2,5,0.2,false,false],
	"harbor_porpoise":["live","water",1,1,0.8,false,false],
	"gray_seal":["live","shore",1,1,0.8,false,false],
	"queen_angelfish":["egg","water",2,5,0.2,false,false],
	"stoplight_parrotfish":["egg","water",2,5,0.2,false,false],
	"caribbean_spiny_lobster":["egg","water",2,4,0.2,false,false],
	"atlantic_sea_scallop":["egg","water",1,2,0.2,false,false],
	"powder_blue_tang":["egg","water",2,5,0.2,false,false],
	"regal_angelfish":["egg","water",2,5,0.2,false,false],
	"moorish_idol":["egg","water",2,5,0.2,false,false],
	"humphead_wrasse":["egg","water",2,5,0.2,false,false],
	"giant_trevally":["egg","water",2,5,0.2,false,false],
	"indian_mackerel":["egg","water",2,5,0.2,false,false],
	"longnose_butterflyfish":["egg","water",2,5,0.2,false,false],
	"indian_ocean_bottlenose":["live","water",1,1,0.8,false,false],
	"tiger_shark":["live","water",1,2,0.2,false,false],
	"giant_tiger_prawn":["egg","water",2,4,0.2,false,false],
	"shorthorn_sculpin":["egg","water",2,5,0.2,false,false],
	"arctic_char":["egg","freshwater",2,5,0.2,false,false],
	"capelin":["egg","water",2,5,0.2,false,false],
	"northern_shrimp":["egg","water",2,4,0.2,false,false],
	"bearded_seal":["live","ice",1,1,0.8,false,false],
	"harp_seal":["live","ice",1,1,0.8,false,false],
	"hooded_seal":["live","ice",1,1,0.8,false,false],
	"arctic_copepod":["egg","water",1,3,0.2,false,false],
	"weddell_seal":["live","ice",1,1,0.8,false,false],
	"southern_elephant_seal":["live","shore",1,1,0.8,false,false],
	"chinstrap_penguin":["egg","shore",1,2,0.8,false,false],
	"gentoo_penguin":["egg","shore",1,2,0.8,false,false],
	"antarctic_toothfish":["egg","water",2,5,0.2,false,false],
	"mackerel_icefish":["egg","water",2,5,0.2,false,false],
	"crystal_krill":["egg","water",2,3,0.2,false,false],
	"antarctic_squid":["egg","water",2,4,0.2,false,false],
	"green_sea_turtle":["egg","shore",2,4,0.2,false,false],
	"hawksbill_turtle":["egg","shore",2,4,0.2,false,false],
	"oceanic_manta":["live","water",1,1,0.2,false,false],
	"moon_jelly":["egg","water",2,3,0.2,false,false],
	"common_octopus":["egg","water",2,4,0.8,true,false],
	"tube_worm":["egg","deep",1,2,0.2,false,false],
	"marine_diatoms":["bud","water",1,2,0.2,false,false],
	"marine_dinoflagellates":["bud","water",1,2,0.2,false,false]
}
const START_COOLDOWN := 60.0
# Gameplay rescue window in simulation-clock seconds, not biological gestation.
const BROOD_BLOCK_LIMIT := 7.0*86400.0
# User policy is stored separately from world schema; 0 calm, 1 standard, 2 active.
var activity: int=1
var breeding_rate: int=1
var competition: int=1
func breeding_multiplier() -> float:
	return [1.6,1.0,0.6][breeding_rate]
func hunger_threshold() -> float:
	return 65.0 if mode=="pet" else 80.0
func apply_policy(a: int,b: int,c: int) -> void:
	activity=clampi(a,0,2)
	breeding_rate=clampi(b,0,2)
	competition=clampi(c,0,2)
const PROFILES := {
	"fish": ["egg", 3600, 604800, 25, 180, 2, 5],
	"clownfish": ["egg", 7200, 1209600, 35, 220, 2, 4],
	"seahorse": ["male_brood", 7200, 1209600, 55, 260, 2, 4],
	"shark": ["live", 43200, 3888000, 180, 600, 1, 2],
	"orca": ["live", 86400, 6480000, 240, 900, 1, 1],
	"whale": ["live", 86400, 7776000, 300, 1200, 1, 1],
	"humpback": ["live", 86400, 6480000, 240, 900, 1, 1],
	"pilot": ["live", 43200, 3888000, 150, 550, 1, 1],
	"sperm": ["live", 86400, 7776000, 300, 1200, 1, 1],
	"dolphin": ["live", 43200, 3888000, 160, 600, 1, 1],
	"seal": ["live", 21600, 2592000, 150, 550, 1, 1],
	"turtle": ["egg", 86400, 7776000, 180, 700, 2, 4],
	"squid": ["egg", 3600, 432000, 35, 180, 2, 4],
	"octopus": ["egg", 7200, 864000, 45, 240, 2, 4],
	"shrimp": ["egg", 1800, 432000, 20, 160, 2, 4],
	"krill": ["egg", 600, 172800, 18, 140, 2, 3],
	"crab": ["egg", 7200, 1209600, 40, 240, 2, 4],
	"hermit": ["egg", 7200, 1209600, 45, 240, 2, 3],
	"starfish": ["egg", 7200, 1814400, 60, 280, 1, 3],
	"snail": ["egg", 3600, 1209600, 45, 220, 1, 3],
	"jelly": ["egg", 1800, 432000, 40, 180, 2, 3],
	"coral": ["bud", 7200, 5184000, 70, 450, 1, 2],
	"anemone": ["bud", 7200, 3888000, 60, 350, 1, 2],
	"seaweed": ["bud", 3600, 1814400, 45, 300, 1, 2],
	"phyto": ["bud", 120, 86400, 15, 120, 1, 2],
	"zoo": ["egg", 300, 172800, 20, 140, 1, 3]
}
# Legacy growth thresholds for a one-time age migration. Reproduction retains
# short game-time intervals independently of the companion lifespan.
const LEGACY_AGE := {"fish":[300,3600],"clownfish":[360,4200],"seahorse":[400,4200],"shark":[900,9000],"orca":[1200,14400],"whale":[1400,18000],"humpback":[1200,16000],"pilot":[800,9000],"sperm":[1400,18000],"dolphin":[900,10000],"seal":[800,8500],"turtle":[1000,16000],"squid":[240,2400],"octopus":[300,3000],"shrimp":[180,2400],"krill":[160,1800],"crab":[350,4200],"hermit":[350,4200],"starfish":[400,6000],"snail":[300,4200],"jelly":[220,2400],"coral":[450,12000],"anemone":[400,10000],"seaweed":[300,8000],"phyto":[120,1800],"zoo":[150,2200]}
static func migrate_legacy_age(c: Dictionary) -> void:
	var previous: Array=LEGACY_AGE.get(c.spec.shape,LEGACY_AGE["fish"])
	var p:=legacy_profile(c)
	var age: float=maxf(0.0,float(c.age_seconds))
	if c.stage=="juvenile":
		c.age_seconds=minf(float(p[1])-1.0,age/float(previous[0])*float(p[1]))
	else:
		var relative:=clampf((age-float(previous[0]))/maxf(1.0,float(previous[1])-float(previous[0])),0.0,0.65)
		c.age_seconds=float(p[1])+relative*(float(p[2])-float(p[1]))
		c.stage="adult"
	# No resurrection or change of UUID, genome, health, parents or event history.

var rng := RandomNumberGenerator.new()
var clock: float = 0.0
var accumulator: float = 0.0
# At 30 Hz a nominal second may sum to 0.9999999999999999.
# Settle that boundary now, rather than persisting a fraction which Godot's
# JSON formatter/parser can round to 1.0 even in full-precision mode.
# This tolerance is only for the live time integrator; restore stays strict.
const CLOCK_BOUNDARY_EPSILON:float=1.0e-12
var mode: String = "pet"
# Ecology/behavior clock stays unscaled; biological age uses this multiplier.
const MAX_TIME_SCALE := 365
# Age acceleration is not a physiological reproduction acceleration beyond 30x.
const MAX_REPRODUCTION_SCALE := 30.0
var age_credit: float = 0.0
var reproduction_credit:float=0.0
var time_scale: int = 1:
	set(value):
		if value>=1 and value<=MAX_TIME_SCALE:
			time_scale=value
var breeding_enabled: bool = true
var genetics_enabled: bool = true
var natural_death: bool = false
var mutation_rate: float = 0.04
var _pairs: Array[Dictionary] = []
var pairs: Array[Dictionary]:
	get:
		return Graph.read(graph_kernel,"pairs",_pairs)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned pairs projection")
			return
		_pairs=value

var _broods: Array[Dictionary] = []
var broods: Array[Dictionary]:
	get:
		return Graph.read(graph_kernel,"broods",_broods)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned broods projection")
			return
		_broods=value

var _lineage: Dictionary = {}
var lineage: Dictionary:
	get:
		return Graph.read(graph_kernel,"lineage",_lineage)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned lineage projection")
			return
		_lineage=value

var births: int = 0
var deaths: int = 0
var mutations: int = 0
var _events: Array[Dictionary] = []
var events: Array[Dictionary]:
	get:
		return Graph.read(graph_kernel,"events",_events)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned events projection")
			return
		_events=value

var event_sequence: int=0
# Enabled only after durable runtime initialization, not deterministic fixtures or offline catch-up.
var observe_wall_time:bool=false
# Presentation-only receipt map, never a field in the authoritative event graph.
var observe_event_times:Dictionary={}
const MAX_EVENTS := 512

# Explicit command entry points; never expose the writable nested row.
func update_lineage_field(uid:String,key:String,value:Variant) -> void:
	if _lineage.has(uid):
		Graph.put(graph_kernel,"lineage",_lineage[uid],key,value)

func update_brood_field(index:int,key:String,value:Variant) -> void:
	if index>=0 and index<_broods.size():
		Graph.put(graph_kernel,"broods",_broods[index],key,value)

func reset(seed_value: int) -> void:
	graph_kernel=null
	rng.seed = seed_value
	clock = 0.0
	accumulator = 0.0
	age_credit = 0.0
	reproduction_credit=0.0
	_pairs.clear()
	_broods.clear()
	_lineage.clear()
	_events.clear()
	event_sequence=0
	observe_event_times.clear()
	native_age_revision=-1
	native_age_committed.clear()
	native_age_ids.clear()
	native_age_rows.clear()
	births = 0
	deaths = 0
	mutations = 0
	set_mode("pet")
	time_scale = 1

func set_mode(value: String) -> void:
	if not MODES.has(value):
		return
	mode = value
	breeding_enabled = value != "view"
	genetics_enabled = value != "view"
	natural_death = value == "natural"

static func reproductive_policy(c: Dictionary) -> Array:
	var id: String=str(c.spec.get("id",""))
	if REPRODUCTION.has(id):
		return REPRODUCTION[id]
	var authored:Variant=c.spec.get("reproduction")
	if authored is Dictionary:
		return [authored.kind,authored.habitat,authored.offspring[0],authored.offspring[1],authored.parentalCare,authored.singleEpisode,authored.protandry]
	# Custom packages retain the existing shape-based compatibility contract.
	var p: Array=PROFILES.get(c.spec.shape,PROFILES["fish"])
	var care:=0.8 if c.spec.shape in ["orca","whale","humpback","pilot","sperm","dolphin","seal","clownfish","seahorse","octopus"] else 0.2
	return [p[0],"water",p[5],p[6],care,false,c.spec.shape=="clownfish"]

static func legacy_profile(c: Dictionary) -> Array:
	var p: Array=PROFILES.get(c.spec.shape,PROFILES["fish"]).duplicate()
	var r:=reproductive_policy(c)
	p[0]=r[0]
	p[5]=r[2]
	p[6]=r[3]
	return p

# Pure guard for new courtship/conception. Ice/shore require an available
# modeled platform. River and deep breeding remain blocked.
# Source-backed reproductive type, distinct from the compatible runtime brood kind.
# Aplacental live birth still uses the existing maternal carrier and mass funding.
const REPRODUCTION_SOURCE_CONTEXT=["orca","blue_whale","humpback_whale","sperm_whale","giant_pacific_octopus","hawaiian_monk_seal","pacific_bluefin_tuna","japanese_spider_crab","atlantic_cod","atlantic_herring","north_atlantic_right_whale","atlantic_goliath_grouper","queen_conch","indian_ocean_humpback_dolphin","seychelles_anemonefish","beluga","bowhead_whale","greenland_shark","arctic_cod","ringed_seal","leopard_seal","antarctic_silverfish","antarctic_krill","giant_squid","sea_otter","wolf_eel","american_lobster","dugong","west_indian_ocean_coelacanth","reef_manta_ray","whale_shark","narwhal","walrus","emperor_penguin","adelie_penguin","crabeater_seal","garibaldi","california_sheephead","pacific_halibut","chum_salmon","pacific_sardine","black_rockfish","california_sea_lion","pacific_white_sided_dolphin","atlantic_mackerel","haddock","european_hake","atlantic_bluefin_tuna","harbor_porpoise","gray_seal","queen_angelfish","stoplight_parrotfish","caribbean_spiny_lobster","atlantic_sea_scallop","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","indian_mackerel","tiger_shark","giant_tiger_prawn","shorthorn_sculpin","arctic_char","capelin","northern_shrimp","bearded_seal","harp_seal","hooded_seal","weddell_seal","southern_elephant_seal","chinstrap_penguin","gentoo_penguin","antarctic_toothfish","mackerel_icefish","crystal_krill","green_sea_turtle","hawksbill_turtle","oceanic_manta"]
static func reproduction_evidence(c:Dictionary) -> String:
	return "source_context" if REPRODUCTION_SOURCE_CONTEXT.has(c.spec.id) else "game_approximation"

static func reproductive_strategy(c:Dictionary) -> String:
	var sid:String=str(c.spec.id)
	if sid in ["whale_shark","tiger_shark"]:
		return "aplacental_live_birth"
	if sid in ["reef_manta_ray","oceanic_manta"]:
		return "aplacental_histotrophy"
	if sid=="emperor_penguin":
		return "egg_ice_seasonal"
	return str(reproductive_policy(c)[0])

static func seasonal_conception(c:Dictionary,eco,life_mode:String) -> bool:
	# Match RegionalEnvironment's displayed seasons: 0=spring, .25=summer,
	# .5=autumn, .75=winter. Coarse context, not exact wild spawning dates.
	if life_mode!="natural" or not eco.habitat.active() or not eco.balance.cycle_enabled:
		return true
	var sid:String=c.spec.id
	var phase:float=fposmod(float(eco.habitat.clock)/float(eco.habitat.YEAR),1.0)
	var authored:Dictionary=c.spec.get("reproduction",{})
	if authored.has("seasonMask"):
		var southern:bool=eco.habitat.profile.oceanId in ["southern","indian"]
		var season:int=int(floor(fposmod(phase+(0.5 if southern else 0.0),1.0)*4.0))
		return (int(authored.seasonMask)&(1<<season))!=0
	if sid=="emperor_penguin":
		return eco.habitat.biome=="southern_ice" and phase>=0.0 and phase<0.25
	if eco.habitat.biome=="atlantic_shelf":
		if sid=="atlantic_cod":
			return phase>=0.75 or phase<0.10
		if sid=="haddock":
			return phase>=0.75 or phase<0.25
	return true

static func breeding_habitat(c: Dictionary, eco) -> bool:
	var kind:String=reproductive_policy(c)[1]
	if kind!="water" and (not eco.environment_enabled or not eco.habitat.nursery_for(c.spec,kind)):
		return false
	if eco.habitat.active():
		var local:Dictionary=eco.habitat.local_assessment(c.spec,Balance.thermal_bounds(c,eco.mixing_policy),float(c.pos.y),eco.temperature,eco.salinity,eco.oxygen,eco.light)
		return eco.runtime_region_spec(c.spec) and local.hard.is_empty() and local.risks.is_empty() and float(eco.quality)>=45.0
	# Retain old strict-mode generic profile behavior; mixed worlds require
	# physiological suitability before reproduction even in fantasy mode.
	if eco.mixing_policy=="strict":
		if not Balance.REGIONAL_PROFILES.has(str(c.spec.id)):
			return float(eco.oxygen)>=40.0 and float(eco.quality)>=45.0
		var strict_profile:=Balance.profile(c)
		return float(eco.temperature)>=float(strict_profile[3]) and float(eco.temperature)<=float(strict_profile[4]) and float(eco.oxygen)>=40.0 and float(eco.quality)>=45.0
	if not eco.runtime_region_spec(c.spec) or not eco.habitat.can_reside(c.spec):
		return false
	var bounds:=Balance.thermal_bounds(c,eco.mixing_policy)
	var local_temp:float=eco.habitat.temperature_at(c.pos.y,eco.temperature)
	return local_temp>=float(bounds[0]) and local_temp<=float(bounds[1]) and float(eco.oxygen)>=40.0 and float(eco.quality)>=45.0

static func single_episode(c: Dictionary) -> bool:
	return bool(reproductive_policy(c)[5])

static func is_protandrous(c: Dictionary) -> bool:
	return bool(reproductive_policy(c)[6])

# Monandric protogyny: source https://pmc.ncbi.nlm.nih.gov/articles/PMC4386901/
# Do not extend this strategy to other wrasses/parrotfish by visual shape.
static func is_protogynous(c:Dictionary) -> bool:
	return c.spec.id in ["california_sheephead","humphead_wrasse","stoplight_parrotfish"] or bool(c.spec.get("genetics",{}).get("protogyny",false))

static func real_profile(c: Dictionary) -> Array:
	var id:String=str(c.spec.get("id",""))
	if REAL_AGE.has(id):
		return REAL_AGE[id]
	var authored:Variant=c.spec.get("lifecycle")
	if authored is Dictionary:
		var year_days:float=YEAR_SECONDS/86400.0
		return [float(authored.maturityDays)/year_days,float(authored.maturityDays)/year_days,float(authored.lifespanDays)/year_days,float(authored.lifespanDays)/year_days,float(authored.gestationDays)*12.0/year_days,float(authored.interBirthDays)/year_days]
	return []

static func profile(c: Dictionary) -> Array:
	var original:=legacy_profile(c)
	var real:=real_profile(c)
	if real.is_empty():
		return original
	var p:=original
	var female: bool=c.get("sex","")=="female"
	p[1]=float(real[1] if female else real[0])*YEAR_SECONDS
	p[2]=float(real[3] if female else real[2])*YEAR_SECONDS
	return p

static func migrate_real_age(c: Dictionary) -> void:
	if real_profile(c).is_empty():
		return
	var old:=legacy_profile(c)
	var current:=profile(c)
	var age:=maxf(0.0,float(c.age_seconds))
	var old_maturity:=float(old[1])
	var maturity:=float(current[1])
	var old_end:=Balance.lifespan(c,float(old[2]))
	var new_end:=Balance.lifespan(c,float(current[2]))
	# Map the life-stage fraction once, not elapsed wall time. Retain old
	# individuals safely below the new natural-death threshold.
	if c.stage=="juvenile":
		c.age_seconds=maturity*clampf(age/old_maturity,0.0,0.999999)
	elif c.stage=="elder":
		c.age_seconds=lerpf(new_end*0.8,new_end*0.95,clampf((age-old_end*0.8)/maxf(1.0,old_end*0.2),0.0,1.0))
	else:
		c.age_seconds=lerpf(maturity,new_end*0.8,clampf((age-old_maturity)/maxf(1.0,old_end*0.8-old_maturity),0.0,0.999999))

func advance_offline_age(sim,seconds: float) -> void:
	# No hunger, hunting, breeding, event emission or removal at startup.
	# Preserve a margin for the next live tick; already old pets stay intact.
	for c in sim.creatures:
		var p:=profile(c)
		var lifespan:=Balance.lifespan(c,float(p[2]))
		var remaining:=maxf(0.0,lifespan-float(c.age_seconds))
		var safe:=maxf(0.0,remaining-age_credit-float(time_scale)-1.0)
		var delta:=minf(seconds*float(time_scale),minf(remaining*0.1,safe))
		c.age_seconds=float(c.age_seconds)+delta
		var age: float=c.age_seconds
		c.stage="juvenile" if age<float(p[1]) else ("elder" if age>=lifespan*0.8 else "adult")
		c.growth_phase=growth_stage(c)

static func uuid_v4() -> String:
	var bytes := Crypto.new().generate_random_bytes(16)
	bytes[6] = (bytes[6] & 15) | 64
	bytes[8] = (bytes[8] & 63) | 128
	var h := bytes.hex_encode()
	return h.substr(0,8)+"-"+h.substr(8,4)+"-"+h.substr(12,4)+"-"+h.substr(16,4)+"-"+h.substr(20,12)

func register(c: Dictionary, parents: Array = [], genome: Dictionary = {}, generation: int = 0,publish:bool=true) -> void:
	var p := profile(c)
	var uid := uuid_v4()
	while _lineage.has(uid):
		uid = uuid_v4()
	var sex := "asexual" if p[0] == "bud" else ("male" if int(c.id)%2 == 0 else "female")
	if p[0]!="bud" and (REPRODUCTION.has(c.spec.id) or c.spec.has("reproduction")) and not is_protandrous(c):
		if not parents.is_empty():
			sex="male" if rng.randf()<0.5 else "female"
		else:
			# Balance founder sexes per species even when manually added singly.
			var males:=0
			var females:=0
			for row in _lineage.values():
				if row.species_id==c.spec.id and row.get("death_at")==null and row.get("removed_at")==null:
					males+=int(row.sex=="male")
					females+=int(row.sex=="female")
			if males!=females:
				sex="male" if males<females else "female"
	if is_protandrous(c) or (c.spec.id=="northern_shrimp" and not parents.is_empty()):
		sex = "male"
	elif is_protogynous(c) and c.spec.id!="stoplight_parrotfish" and not parents.is_empty():
		sex="female"
	var child := not parents.is_empty()
	c.uuid = uid
	c.sex = sex
	p=profile(c)
	c.age_seconds = 0.0 if child else float(p[1])*1.25
	var explicit_founder:bool=bool(c.get("founder_age_variant",false)) and not child
	if explicit_founder:
		# Keep founder adulthood; vary age without changing parentage, sex
		# progression or species-specific lower bound applied below.
		if not is_protandrous(c) and not is_protogynous(c) and c.spec.id!="northern_shrimp":
			# Four adult cohorts, bounded below elder threshold. No orphan
			# dependent juveniles or artificial parental relationships.
			var adult_end:=Balance.lifespan(c,float(p[2]))*0.8
			var maturity:=float(p[1])
			if adult_end>maturity:
				c.age_seconds=lerpf(maturity,adult_end,[0.05,0.18,0.35,0.55][int(c.id)%4])
				# Only explicit independent post-metamorphosis cohorts.
				# Preserve two mature founders of each species before diversity.
				if c.spec.id in ["neon_fish","shrimp","crab","hermit_crab","sea_snail","starfish"]:
					var preceding:=0
					for row in _lineage.values():
						if row.species_id==c.spec.id:
							preceding+=1
					if preceding>=2:
						match preceding%5:
							2: c.age_seconds=maturity*0.75
							4: c.age_seconds=Balance.lifespan(c,float(p[2]))*0.83
	c.erase("founder_age_variant")
	if c.spec.id=="northern_shrimp" and not child and sex=="female":
		c.age_seconds=maxf(float(c.age_seconds),4.5*YEAR_SECONDS)
	c.stage = "juvenile" if child else "adult"
	if explicit_founder:
		c.stage = "juvenile" if float(c.age_seconds)<float(p[1]) else ("elder" if float(c.age_seconds)>=Balance.lifespan(c,float(p[2]))*0.8 else "adult")
	c.growth_phase=growth_stage(c)
	c.health = 100.0
	Health.ledger(c)
	c.energy = 90.0
	c.stress = 0.0
	c.protected = false
	c.companion_name=""
	c.favorite=false
	c.companion_seconds=0.0
	c.generation = generation
	c.parents = parents.duplicate()
	c.genome = genome.duplicate(true) if not genome.is_empty() else {"hue":0.0, "size":rng.randf_range(0.9,1.1), "speed":rng.randf_range(0.95,1.05), "boldness":rng.randf(), "mutated":false}
	# Registered genetic traits are lifetime read-only. Inheritance produces
	# a new dictionary; phenotype and rendering only consume a projection.
	if Genetics.valid_genome(c.genome):
		c.genome.make_read_only()
	var bold: float = float(c.genome.boldness)
	c.personality = {"aggression":clampf(0.15+bold*0.65,0.0,1.0),"territoriality":0.8 if c.spec.shape in ["octopus","crab","hermit","clownfish","seahorse"] else 0.1,"sociability":0.8 if bool(c.spec.school) else 0.25,"parental_care":float(reproductive_policy(c)[4])}
	var authored_behavior:Variant=c.spec.get("behavior")
	if authored_behavior is Dictionary:
		c.personality.aggression=float(authored_behavior.aggression)
		c.personality.territoriality=float(authored_behavior.territoriality)
	c.cooldown_until = clock + START_COOLDOWN * breeding_multiplier() + rng.randf_range(0.0,12.0)
	c.partner_uuid = ""
	c.reproduction_completed=false
	c.reproduction_policy_version=1
	c.brooding = false
	c.resting = false
	c.last_life_event = -1000.0
	c.thermal_acclimation=0.0
	c.gut_waste=0.0
	c.digest_mass=0.0
	c.next_excretion=0.0
	if publish:
		commit_registration(c)

func registration_row(c:Dictionary) -> Dictionary:
	return {"uuid":c.uuid, "species_id":c.spec.id, "parents":c.parents.duplicate(), "children":[], "generation":c.generation, "born_at":clock if not c.parents.is_empty() else null, "sex":c.sex, "genome":c.genome.duplicate(true), "death_at":null,"origin":c.get("birth_origin","birth" if not c.parents.is_empty() else "unknown")}

func commit_registration(c:Dictionary,graph_committed:bool=false) -> void:
	var uid:String=c.uuid
	var parents:Array=c.parents
	var child:bool=not parents.is_empty()
	if not graph_committed:
		Graph.put(graph_kernel,"lineage",_lineage,uid,registration_row(c))
		for parent in parents:
			if _lineage.has(parent):
				Graph.append(graph_kernel,"lineage",_lineage[parent].children,uid)
	if child:
		births += 1
		if c.genome.mutated:
			mutations += 1

func owns_reservation(row:Dictionary) -> bool:
	for brood in _broods:
		if is_same(brood,row):
			return true
	return false

# A courtship reservation is credited only during its own synchronous transfer.
func owns_pair_reservation(previous:Dictionary) -> bool:
	for pair in _pairs:
		if is_same(pair,previous):
			return true
	return false

func _reserve(sim,domain:String,row:Dictionary,previous:Dictionary={}) -> bool:
	var count:int=int(row.get("count",0))
	var credit:int=0
	if not previous.is_empty():
		if domain!="broods":
			return false
		var found:=false
		for pair in _pairs:
			if is_same(pair,previous):
				found=true
				break
		if not found:
			return false
		credit=int(previous.count)
		if count>credit:
			return false
	if count<=0 or count>available(sim)+credit:
		return false
	if not previous.is_empty() and row.get("parents",[])!=[previous.a,previous.b]:
		return false
	if graph_kernel!=null and graph_kernel.has_method("scale_reserve") and graph_kernel.graph_active():
		return graph_kernel.scale_reserve(domain,row,previous)
	# Compatibility backend: same sole simulation writer; no callbacks between
	# releasing the exact old reservation and publishing the new one.
	if not previous.is_empty():
		Graph.remove(graph_kernel,"pairs",_pairs,previous)
	var target:Array=_pairs if domain=="pairs" else _broods
	var before:=target.size()
	Graph.append(graph_kernel,domain,target,row)
	return target.size()==before+1

func reserved_count() -> int:
	var n := 0
	for brood in _broods:
		n += int(brood.count)
	for pair in _pairs:
		n += int(pair.count)
	return n

func available(sim) -> int:
	return Capacity.available(sim.creatures.size(),reserved_count(),_lineage.size(),sim.MAX_VISIBLE_CREATURES)

func prepare_event(kind:String,c:Dictionary,label:String,extra:Dictionary={}) -> Dictionary:
	var event := {"type":kind, "id":c.id, "uuid":c.uuid, "position":c.pos, "text":label, "life_time":clock}
	event.merge(extra,true)
	event.sequence=event_sequence+1
	return event

func publish_event(sim,event:Dictionary,graph_committed:bool=false) -> void:
	if event.is_empty():
		return
	event_sequence=int(event.sequence)
	if not graph_committed:
		Graph.append(graph_kernel,"events",_events,event.duplicate(true))
		if _events.size()>MAX_EVENTS:
			Graph.remove_at(graph_kernel,"events",_events,0)
	if observe_wall_time:
		observe_event_times[str(event_sequence)]={"uuid":event.uuid,"kind":event.type,"lifeTime":event.life_time,"occurredAt":Time.get_unix_time_from_system()}
		if observe_event_times.size()>MAX_EVENTS:
			observe_event_times.erase(observe_event_times.keys()[0])
	sim.ocean_event.emit(event)

func emit(sim, kind: String, c: Dictionary, label: String, extra: Dictionary = {}) -> void:
	publish_event(sim,prepare_event(kind,c,label,extra))

# Upgrade policy-only fields without remapping biological age or identities.
func reconcile_reproductive_policy(sim) -> void:
	var prior: Dictionary={}
	for brood in _broods:
		for uid in brood.parents:
			prior[uid]=true
	for c in sim.creatures:
		if not REPRODUCTION.has(c.spec.id):
			continue
		if int(c.get("reproduction_policy_version",0))<1:
			c.personality.parental_care=float(reproductive_policy(c)[4])
			if single_episode(c):
				var row: Dictionary=_lineage.get(c.uuid,{})
				c.reproduction_completed=bool(c.get("reproduction_completed",false)) or prior.has(c.uuid) or not row.get("children",[]).is_empty() or float(c.get("breeding_age_until",0.0))>0.0
			c.reproduction_policy_version=1

static func growth_stage(c:Dictionary) -> String:
	var p:=profile(c)
	var age:=float(c.age_seconds)
	if age>=Balance.lifespan(c,float(p[2]))*0.8:
		return "elder"
	if age>=float(p[1]):
		return "adult"
	return "subadult" if age>=float(p[1])*0.5 else "juvenile"

static func life_summary(c:Dictionary,scale:int) -> Dictionary:
	var p:=profile(c)
	var age:=float(c.age_seconds)
	var low:=maxf(0.0,float(p[2])*0.85-age)
	var high:=maxf(0.0,float(p[2])*1.15-age)
	return {"stage":growth_stage(c),"ageScale":scale,"reproductionScale":minf(float(scale),MAX_REPRODUCTION_SCALE),"remainingLow":low,"remainingHigh":high,"referenceKind":"representative" if real_profile(c).is_empty() or c.spec.has("lifecycle") or AUDITED_REPRESENTATIVES.has(str(c.spec.id)) else "species_model","dietStage":"juvenile_mixed" if StageDiet.immature(c) and StageDiet.JUVENILE_STOCKS.has(c.spec.id) else "standard","ageEvidence":"source_context" if SOURCE_CONTEXT_AGES.has(c.spec.id) else "game_approximation","dietEvidence":StageDiet.label(c),"temperatureEvidence":"game_approximation","stageFoodStocks":Balance.individual_stock_options(c),"stageHuntAllowed":StageDiet.can_hunt(c) and not Balance.FoodWeb.prey_ids(c.spec).is_empty(),"milkDependent":StageDiet.milk_dependent(c),"nursingFraction":StageDiet.nursing_fraction(c),"reproductionStrategy":reproductive_strategy(c),"reproductionEvidence":reproduction_evidence(c)}

static func size_factor(c: Dictionary) -> float:
	var p:=profile(c)
	var maturity:=maxf(1.0,float(p[1]))
	var full_growth:=maturity
	var birth_fraction:=0.34
	# Sexual maturity is not physical maturity. NOAA describes prolonged
	# sperm whale growth, with full size near 30y female / 50y male.
	# Render fractions remain art-scale proxies; no real kg or m asserted.
	if c.spec.id=="sperm_whale":
		var female:bool=c.get("sex","")=="female"
		full_growth=(30.0 if female else 50.0)*YEAR_SECONDS
		birth_fraction=0.37 if female else 0.25
	var progress:=clampf(float(c.age_seconds)/maxf(1.0,full_growth),0.0,1.0)
	return lerpf(birth_fraction,1.0,progress)*float(c.genome.size)

static func color_for(c: Dictionary) -> Color:
	var base := Color(str(c.spec.color))
	return Color.from_hsv(fposmod(base.h+float(c.genome.hue),1.0),base.s,base.v,base.a)

static func motion_factor(c: Dictionary) -> float:
	var factor: float = float(c.genome.speed)
	if c.stage == "juvenile":
		factor *= 0.75
	if c.stage == "elder":
		factor *= 0.8
	if c.resting:
		factor *= 0.25
	return factor

const Genetics=preload("res://core/evolution_model.gd")
const TRAIT_BOUNDS=Genetics.TRAIT_BOUNDS
static func bounded_trait(key:String,value:float) -> float:
	return Genetics.bounded_trait(key,value)

func inherit(a:Dictionary,b:Dictionary,spec:Dictionary={}) -> Dictionary:
	return Genetics.inherit(a,b,spec,rng,genetics_enabled,mutation_rate)

# Actual existing render/movement projections plus acquired state, never
# a new writable genotype or a claim that every motion proposal is committed.
func phenotype_snapshot(sim,c:Dictionary) -> Dictionary:
	if not Genetics.valid_genome(c.get("genome")) or not c.get("uuid") is String or not sim.graph_consistent():
		return {}
	# A phenotype is a detached projection, not authority to override the
	# registered genome. Check the current graph owner before reporting.
	# This is an on-demand diagnostic only, never a per-tick graph scan.
	var species:String=str(c.get("spec",{}).get("id",""))
	var authoritative:Dictionary={}
	if graph_kernel!=null and graph_kernel.has_method("graph_active") and graph_kernel.graph_active() and graph_kernel.has_method("hereditary_resident"):
		authoritative=graph_kernel.hereditary_resident(str(c.uuid),species)
	else:
		# Legacy Native ABI and reference use the existing immutable read
		# gateway. Never source a genotype from a caller's mutable copy.
		var registered:Variant=lineage.get(c.uuid)
		if not registered is Dictionary or registered.get("death_at")!=null or registered.get("removed_at")!=null or registered.get("species_id")!=species:
			return {}
		if registered.get("genome") is Dictionary:
			authoritative=registered.genome
	if not Genetics.equal_genome(authoritative,c.genome):
		return {}
	var growth:float=size_factor(c)
	var movement:float=motion_factor(c)
	var inherited_size:float=float(c.genome.size)
	var inherited_speed:float=float(c.genome.speed)
	# Read the canonical expression functions; never apply the modifier twice.
	# Thermal offset is the actual reversible owner value in degrees Celsius,
	# not a new tolerance, allele, or environmental color mutation.
	return {"version":Genetics.VERSION,"evidence":Genetics.EVIDENCE,"genotype":authoritative.duplicate(true),"expressed":{"sizeFactor":growth,"color":"#"+color_for(c).to_html(false),"baseMotionFactor":movement,"thermalOffset":Balance.thermal_offset(c),"stage":c.stage},"expressionModifiers":{"growthRatio":growth/inherited_size,"stageRestMotionRatio":movement/inherited_speed,"thermalOffsetC":Balance.thermal_offset(c)},"acquired":sim.ecology.adaptation_experiment.summary(str(c.uuid)),"inheritableFields":Genetics.KEYS.duplicate()}

# On-demand reporting must not use stale detached GDScript graph views.
# Native authority is checked at the existing graph fence. No extra scan
# during normal ticks and no second writable native genome container.
func evolution_report(sim) -> Dictionary:
	if not sim.graph_consistent():
		return {"error":"graph_owner_diverged","evidence":Genetics.EVIDENCE}
	var source:Dictionary=lineage
	if graph_kernel!=null and graph_kernel.has_method("graph_active") and graph_kernel.graph_active():
		var checkpoint:Dictionary=sim.native_graph_checkpoint()
		if not checkpoint.get("lineage") is Dictionary:
			return {"error":"graph_checkpoint_unavailable","evidence":Genetics.EVIDENCE}
		source=checkpoint.lineage
	return Genetics.cohort_report(sim.creatures,source)

func selection_report(sim) -> Dictionary:
	if not sim.graph_consistent():
		return {"error":"graph_owner_diverged","evidence":Genetics.EVIDENCE}
	var source:Dictionary=lineage
	if graph_kernel!=null and graph_kernel.has_method("graph_active") and graph_kernel.graph_active():
		var checkpoint:Dictionary=sim.native_graph_checkpoint()
		if not checkpoint.get("lineage") is Dictionary:
			return {"error":"graph_checkpoint_unavailable","evidence":Genetics.EVIDENCE}
		source=checkpoint.lineage
	return Genetics.selection_observation(sim.creatures,source)

static func compatible_mates(a:Dictionary,b:Dictionary) -> bool:
	# Never combine incompatible signed resource versions or reinterpret a brood.
	return a.spec.id==b.spec.id and (not a.spec.has("resourceVersion") and not b.spec.has("resourceVersion") or a.spec==b.spec)

func eligible(c: Dictionary) -> bool:
	return not (single_episode(c) and bool(c.get("reproduction_completed",false))) and c.stage == "adult" and float(c.health)>=(65.0 if mode=="pet" else 75.0) and float(c.satiety)>=(58.0 if mode=="pet" else 70.0) and float(c.energy)>=50.0 and float(c.stress)<60.0 and clock>=float(c.cooldown_until) and clock>=float(c.get("reproductive_ready_at",0.0)) and float(c.age_seconds)>=float(c.get("breeding_age_until",0.0)) and not c.brooding and c.partner_uuid=="" and c.action not in ["escape","retreat","challenge","surface","defend","intervene","combat_retreat","combat_rest"]

# Known ancestors through grandparents, including half relatives. Missing
# archived ancestry is unknown, not evidence of real genetic unrelatedness.
func close_ancestors(c:Dictionary) -> Dictionary:
	var result:Dictionary={}
	for parent in c.parents:
		result[parent]=true
		for grandparent in _lineage.get(parent,{}).get("parents",[]):
			result[grandparent]=true
	return result

func unrelated(a: Dictionary, b: Dictionary) -> bool:
	if a.uuid==b.uuid:
		return false
	var aa:=close_ancestors(a)
	var bb:=close_ancestors(b)
	if aa.has(b.uuid) or bb.has(a.uuid):
		return false
	for ancestor in aa:
		if bb.has(ancestor):
			return false
	return true

# Record a loss explicitly even when the carrier has died or been removed.
# These are unmaterialized offspring reservations, not living body mass.
func release_brood_carriers(sim,brood:Dictionary,carrier:Dictionary) -> void:
	if not carrier.is_empty():
		carrier.brooding=false
	if brood.has("incubator"):
		for c in sim.creatures:
			if c.uuid==brood.incubator:
				c.brooding=false

func lose_brood(sim,brood:Dictionary,carrier:Dictionary,reason:String) -> void:
	release_brood_carriers(sim,brood,carrier)
	var subject:Dictionary=carrier if not carrier.is_empty() else {"id":0,"uuid":brood.carrier,"pos":brood.pos}
	var details:Dictionary=Rendezvous.birth_details(brood,brood.parents)
	details.merge({"count":int(brood.count),"speciesId":brood.spec.id,"cause":reason})
	if brood.get("sharedGestation") is Dictionary:
		details["sharedPlanDigest"]=brood.sharedGestation.planDigest
		details["sharedChildUUID"]=brood.sharedGestation.childUUID
		if brood.has("blocked_since"): details["blockedSince"]=brood.blocked_since
	emit(sim,"creature.life.brood_loss",subject,"Brood lost",details)

func defer_brood(sim,brood:Dictionary,carrier:Dictionary,pending:Array[Dictionary],reason:String) -> void:
	if not brood.has("blocked_since"):
		Graph.put(graph_kernel,"broods",brood,"blocked_since",clock)
		Graph.put(graph_kernel,"broods",brood,"blocked_reason",reason)
		var subject:Dictionary=carrier if not carrier.is_empty() else {"id":0,"uuid":brood.carrier,"pos":brood.pos}
		emit(sim,"creature.life.brood_wait",subject,"Waiting",{"count":int(brood.count),"cause":reason})
	else:
		Graph.put(graph_kernel,"broods",brood,"blocked_reason",reason)
	if clock-float(brood.blocked_since)>=BROOD_BLOCK_LIMIT:
		lose_brood(sim,brood,carrier,reason)
	else:
		pending.append(brood)

func clear_brood_wait(sim,brood:Dictionary,carrier:Dictionary) -> void:
	if not brood.has("blocked_since"):
		return
	Graph.erase(graph_kernel,"broods",brood,"blocked_since")
	Graph.erase(graph_kernel,"broods",brood,"blocked_reason")
	var subject:Dictionary=carrier if not carrier.is_empty() else {"id":0,"uuid":brood.carrier,"pos":brood.pos}
	var remaining:int=int(brood.count)
	emit(sim,"creature.life.brood_recovered",subject,"Conditions restored",{"count":remaining} if remaining>0 else {})

func tick(sim, dt: float) -> void:
	if mode == "view":
		return
	if not is_finite(dt) or dt<=0.0:
		return
	# Preserve the rate of each fractional interval across a setting change.
	var remaining:=dt
	while remaining>0.0:
		var portion:=minf(remaining,1.0-accumulator)
		accumulator+=portion
		age_credit+=portion*float(time_scale)
		reproduction_credit+=portion*minf(float(time_scale),MAX_REPRODUCTION_SCALE)
		remaining-=portion
		if accumulator>=1.0-CLOCK_BOUNDARY_EPSILON:
			# Decimal restore may leave an ULP-sized remainder after filling
			# a nominal whole second. Settle that remainder in this interval
			# with its actual rate rather than starting a spurious next tick.
			if remaining>0.0 and remaining<=CLOCK_BOUNDARY_EPSILON:
				age_credit+=remaining*float(time_scale)
				reproduction_credit+=remaining*minf(float(time_scale),MAX_REPRODUCTION_SCALE)
				remaining=0.0
			# Use only the time actually credited at each rate. Do not mint
			# an extra biological/reproductive interval to fill rounding error.
			var biological_seconds:=age_credit
			var reproductive_seconds:=reproduction_credit
			accumulator=0.0
			age_credit=0.0
			reproduction_credit=0.0
			step(sim,biological_seconds,reproductive_seconds)
		else:
			break

func record_death(sim, c: Dictionary, cause: String,captured_mass:float=0.0,capture_members:Array=[],shared_evidence:Dictionary={}) -> bool:
	if not _lineage.has(c.uuid):
		return false
	if _lineage[c.uuid].death_at!=null:
		return true
	# An ordinary death can race an admitted cooperative capture (including
	# after its deadline). Record its unexecuted terminal before removing
	# the resident, instead of dropping the only durable pending intent.
	if shared_evidence.is_empty() and c.has("sharedCapture"):
		var pending:Variant=c.get("sharedCapture")
		if pending is Dictionary and pending.has("aggregate"):
			c.erase("sharedCapture")
			sim.ecology.cancel_shared_aggregate(sim,c,pending)
			if sim.lifecycle_fault:
				return false
	var row:Dictionary=_lineage[c.uuid].duplicate(true)
	row.death_at=clock
	row.death_cause=cause
	row.age_at_death=float(c.age_seconds)
	row.companion_seconds=float(c.get("companion_seconds",0.0))
	if c.has("health_history"):
		row.health_history=c.health_history.duplicate(true)
	if not shared_evidence.is_empty():
		row["sharedCaptureOrigin"]={"request":shared_evidence.get("sharedRequest"),"actor":shared_evidence.get("sharedActor"),"target":c.uuid}
	var details:Dictionary={"cause":cause}
	details.merge(shared_evidence)
	var event:=prepare_event("creature.life.death",c,"RIP",details)
	var body:=maxf(0.0,Balance.structural_mass(c)-clampf(captured_mass,0.0,Balance.structural_mass(c))) if mode=="natural" else 0.0
	var full:bool=sim.ecology.balance.native_death_graph(sim,c,body,mode!="natural",row,event,capture_members)
	if not full and (not capture_members.is_empty() or shared_evidence.has("sharedAggregate")):
		sim.lifecycle_fault=true
		push_error("atomic predation settlement rejected; world fenced")
		return false
	if not full and graph_kernel!=null and graph_kernel.has_method("scale_reserve") and graph_kernel.graph_active():
		# Do not fall through to a second settlement after a native refusal.
		# A predation debit may already exist; fence further ticks and saves.
		sim.lifecycle_fault=true
		push_error("native death transaction rejected; world fenced")
		return false
	if not full and graph_kernel!=null and graph_kernel.has_method("graph_faulted") and graph_kernel.graph_faulted():
		return false
	deaths+=1
	sim.ecology.balance.body_shadow.add("deaths",Balance.structural_mass(c))
	if full:
		if mode=="natural":
			sim.ecology.balance.record_death(c,cause)
			sim.ecology.balance.body_shadow.add("carcassTransfer",body)
		else:
			sim.ecology.balance.body_shadow.add("explicitDeathExport",Balance.structural_mass(c))
		sim.ecology.adaptation_experiment.forget_resident(str(c.uuid))
		publish_event(sim,event,true)
		return true
	Graph.put(graph_kernel,"lineage",_lineage,c.uuid,row)
	var native_reserves:float=sim.ecology.balance.native_death_remove(sim,c,body,mode!="natural")
	if native_reserves<0.0:
		sim.commit_native_member(str(c.uuid),false)
	if mode=="natural":
		sim.ecology.balance.record_death(c,cause)
		sim.ecology.balance.body_shadow.add("carcassTransfer",body)
		var reserves:float=native_reserves
		if reserves<0.0:
			sim.ecology.balance.material.add("bodyInput",body)
			sim.ecology.balance.material.add("externalInput",body)
			reserves=sim.ecology.balance.drain_reserves(c,false)
		sim.ecology.add_waste(c.pos,body+reserves,"carcass",true)
	else:
		sim.ecology.balance.body_shadow.add("explicitDeathExport",Balance.structural_mass(c))
		if native_reserves<0.0:
			sim.ecology.balance.drain_reserves(c,true)
		sim.ecology.add_waste(c.pos,5.0,"carcass")
	if native_reserves<0.0:
		sim.remove_native_vitals(str(c.uuid))
	# No death notification before the resource/identity commit and carcass.
	sim.ecology.adaptation_experiment.forget_resident(str(c.uuid))
	publish_event(sim,event)
	return true

func death_reason(c: Dictionary,old: bool,eco) -> String:
	if float(c.health)<=0.0 and bool(c.get("fatal_air_deprivation",false)):
		return "air_deprivation"
	if old and float(c.health)>0.0:
		return "age"
	var attributed:=Health.cause(c)
	if float(c.health)<=0.0 and not attributed.is_empty():
		return attributed
	if old:
		return "age"
	if float(c.get("illness",0.0))>0.0:
		return "disease"
	if float(c.satiety)<12.0:
		return "starvation"
	if eco.oxygen<40.0:
		return "hypoxia"
	if eco.quality<45.0:
		return "water_quality"
	return "health"

const NATIVE_AGE_PHASES := ["juvenile","adult","elder","subadult"]
var native_age_rows:=PackedFloat64Array()
var native_age_ids:=PackedStringArray()
var native_age_revision:int=-1
var native_age_committed:=PackedFloat64Array()
# Optional persisted layout only. Age and maturity values come from canonical residents.
var restored_age_layout: Dictionary={}

# Default-on native age commit; canonical ecology owns lifecycle transactions.
# Reference backend remains available with NEONOCEAN_NATIVE_LIFE=0.
func age_plan(sim,biological_seconds:float) -> PackedFloat64Array:
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")=="0" or not sim.native_motion.active() or not sim.native_motion.kernel.has_method("age_batch"):
		return PackedFloat64Array()
	var kernel=sim.native_motion.kernel
	var result:=PackedFloat64Array()
	if kernel.has_method("resident_sync") and kernel.has_method("resident_age_plan"):
		var revision: int=refresh_age_residents(sim,kernel)
		if revision>=0:
			if kernel.has_method("resident_advance") and kernel.has_method("resident_delta"):
				var committed: Dictionary=kernel.resident_advance(revision,biological_seconds)
				result=consume_age_delta(kernel,revision,committed)
				if result.size()==native_age_ids.size()*6:
					native_age_revision=int(committed.get("revision",-1))
					native_age_committed=result
				else:
					native_age_revision=-1
			else:
				result=kernel.resident_age_plan(revision,biological_seconds)
	else:
		collect_native_age_rows(sim)
		result=kernel.age_batch(native_age_rows,biological_seconds)
	return result if result.size()==sim.creatures.size()*6 else PackedFloat64Array()

# Consume native dirty rows by UUID, not by slot or positional coincidence.
# The dense plan still carries derived stage metadata for the existing events.
# The age and companion fields in the applied result come from the commit delta.
func consume_age_delta(kernel,base:int,committed:Dictionary) -> PackedFloat64Array:
	var version:int=int(committed.get("revision",-1))
	var plan: PackedFloat64Array=committed.get("plan",PackedFloat64Array())
	if version<=base or plan.size()!=native_age_ids.size()*6:
		return PackedFloat64Array()
	var delta: Dictionary=kernel.resident_delta(base,version)
	var ids: PackedStringArray=delta.get("ids",PackedStringArray())
	var rows: PackedFloat64Array=delta.get("rows",PackedFloat64Array())
	if int(delta.get("base",-1))!=base or int(delta.get("revision",-1))!=version or rows.size()!=ids.size()*2:
		return PackedFloat64Array()
	var by_uuid: Dictionary={}
	for i in range(native_age_ids.size()):
		by_uuid[native_age_ids[i]]=i
	var seen: Dictionary={}
	for i in range(ids.size()):
		if not by_uuid.has(ids[i]) or seen.has(ids[i]) or not is_finite(rows[i*2]) or not is_finite(rows[i*2+1]):
			return PackedFloat64Array()
		seen[ids[i]]=true
		var index:int=by_uuid[ids[i]]
		if rows[i*2]!=plan[index*6] or rows[i*2+1]!=plan[index*6+1]:
			return PackedFloat64Array()
		plan[index*6]=rows[i*2]
		plan[index*6+1]=rows[i*2+1]
	for i in range(native_age_ids.size()):
		if not seen.has(native_age_ids[i]):
			if plan[i*6]!=native_age_rows[i*4] or plan[i*6+1]!=native_age_rows[i*4+1]:
				return PackedFloat64Array()
			plan[i*6]=native_age_rows[i*4]
			plan[i*6+1]=native_age_rows[i*4+1]
	return plan

# Compare existing receipt buffers to the live read view. Only changed
# rows cross the bridge; ordinary age advancement reads the resident store.
# Legacy tools may edit age/profile (offline age, migration, sex change).
func refresh_age_residents(sim,kernel) -> int:
	var previous_ids:=native_age_ids.duplicate()
	var previous_rows:=native_age_rows.duplicate()
	if native_age_committed.size()==previous_ids.size()*6:
		for i in range(previous_ids.size()):
			previous_rows[i*4]=native_age_committed[i*6]
			previous_rows[i*4+1]=native_age_committed[i*6+1]
	native_age_committed.clear()
	collect_native_age_rows(sim)
	if native_age_revision<0 or not kernel.has_method("resident_reconcile"):
		native_age_revision=kernel.resident_sync(native_age_ids,native_age_rows)
		return native_age_revision
	var old:Dictionary={}
	for i in range(previous_ids.size()):
		old[previous_ids[i]]=i
	var edited:=PackedStringArray()
	var rows:=PackedFloat64Array()
	for i in range(native_age_ids.size()):
		var uid:String=native_age_ids[i]
		var k:int=int(old.get(uid,-1))
		var changed:bool=k<0
		if not changed:
			for j in range(4):
				if native_age_rows[i*4+j]!=previous_rows[k*4+j]:
					changed=true
					break
		if changed:
			edited.append(uid)
			rows.append_array(native_age_rows.slice(i*4,i*4+4))
	if not edited.is_empty() or previous_ids!=native_age_ids:
		native_age_revision=kernel.resident_reconcile(native_age_revision,native_age_ids,edited,rows)
		# Rejected edit disables this native phase. Rebind at next boundary.
	return native_age_revision

func collect_native_age_rows(sim) -> void:
	native_age_rows.resize(sim.creatures.size()*4)
	native_age_ids.resize(sim.creatures.size())
	for i in range(sim.creatures.size()):
		var c: Dictionary=sim.creatures[i]
		var p:=profile(c)
		native_age_ids[i]=str(c.uuid)
		native_age_rows[i*4]=float(c.age_seconds)
		native_age_rows[i*4+1]=float(c.get("companion_seconds",0.0))
		native_age_rows[i*4+2]=float(p[1])
		native_age_rows[i*4+3]=Balance.lifespan(c,float(p[2]))
func rebuild_native_age(sim) -> void:
	var layout:=restored_age_layout
	restored_age_layout={}
	native_age_revision=-1
	native_age_committed.clear()
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")=="0" or not sim.native_motion.active() or not sim.native_motion.kernel.has_method("resident_sync"):
		return
	collect_native_age_rows(sim)
	var kernel=sim.native_motion.kernel
	# Layout is a cache hint only. Never accept serialized age, stage or revision
	# as a competing source of truth. Missing/invalid hints get fresh slots.
	if kernel.has_method("resident_restore") and layout.size()==native_age_ids.size():
		var slots:=PackedInt32Array()
		var used: Dictionary={}
		var valid:=true
		for uid in native_age_ids:
			var slot: Variant=layout.get(uid,-1)
			if not (slot is int or slot is float) or not is_finite(float(slot)) or slot<0 or slot>=sim.MAX_VISIBLE_CREATURES or slot!=int(slot) or used.has(int(slot)):
				valid=false
				break
			slots.append(int(slot))
			used[int(slot)]=true
		if valid:
			var restored: int=kernel.resident_restore(1,native_age_ids,native_age_rows,slots)
			if restored>=0:
				native_age_revision=restored
				return
	var revision: int=kernel.resident_sync(native_age_ids,native_age_rows)
	native_age_revision=revision
	if revision<0 and kernel.has_method("resident_clear"):
		kernel.resident_clear()

func capture_native_age_layout(sim) -> Dictionary:
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")=="0" or not sim.native_motion.active():
		return {}
	var kernel=sim.native_motion.kernel
	if not kernel.has_method("resident_sync") or not kernel.has_method("resident_checkpoint") or not kernel.has_method("resident_restore"):
		return {}
	# Capture reconciles only edits at the existing worker fence.
	var revision: int=refresh_age_residents(sim,kernel)
	if revision<0:
		return {}
	var checkpoint: Dictionary=kernel.resident_checkpoint(revision)
	var slots: PackedInt32Array=checkpoint.get("slots",PackedInt32Array())
	if slots.size()!=native_age_ids.size():
		return {}
	var layout: Dictionary={}
	for i in range(slots.size()):
		layout[native_age_ids[i]]=slots[i]
	return layout

func step(sim, biological_seconds: float=1.0,reproductive_seconds:float=-1.0) -> void:
	if mode == "view" or not is_finite(biological_seconds) or biological_seconds<=0.0:
		return
	# The resident dictionaries are compatibility projections. Reject a
	# replaced genome or ancestry before age, vital, resource or RNG writes.
	# Legacy native ABI retains its prior script validation path.
	if mode=="natural" and graph_kernel!=null and graph_kernel.has_method("hereditary_verify_roster") and graph_kernel.graph_active() and not graph_kernel.hereditary_verify_roster(sim.creatures):
		sim.lifecycle_fault=true
		return
	clock += 1.0
	var gestation_seconds:=minf(biological_seconds,MAX_REPRODUCTION_SCALE) if reproductive_seconds<0.0 else clampf(reproductive_seconds,0.0,MAX_REPRODUCTION_SCALE)
	var by_id: Dictionary = {}
	var dead: Array[String] = []
	var groups: Dictionary = {}
	var age_rows:=age_plan(sim,biological_seconds)
	var age_index:=-1
	for c in sim.creatures:
		age_index+=1
		by_id[c.uuid] = c
		var p := profile(c)
		var lifespan: float=Balance.lifespan(c,float(p[2]))
		var native_row: bool=age_rows.size()>age_index*6+5 and native_age_ids[age_index]==str(c.uuid) and native_age_rows[age_index*4]==float(c.age_seconds) and native_age_rows[age_index*4+1]==float(c.get("companion_seconds",0.0)) and native_age_rows[age_index*4+2]==float(p[1]) and native_age_rows[age_index*4+3]==lifespan
		var previous_growth: String
		var next_stage: String
		if native_row:
			previous_growth=NATIVE_AGE_PHASES[int(age_rows[age_index*6+3])]
			c.companion_seconds=age_rows[age_index*6+1]
			c.age_seconds=age_rows[age_index*6]
			next_stage=NATIVE_AGE_PHASES[int(age_rows[age_index*6+2])]
		else:
			c.companion_seconds=minf(1e12,float(c.get("companion_seconds",0.0))+1.0)
			previous_growth=growth_stage(c)
			c.age_seconds += biological_seconds
			next_stage="juvenile" if float(c.age_seconds)<float(p[1]) else ("elder" if float(c.age_seconds)>=lifespan*0.8 else "adult")
		var age: float = c.age_seconds
		if natural_death and not c.protected and (age>=lifespan or float(c.health)<=0.0):
			record_death(sim,c,death_reason(c,age>=lifespan,sim.ecology))
			if _lineage.get(c.uuid,{}).get("death_at")!=null:
				dead.append(c.uuid)
			elif sim.lifecycle_fault:
				for uid in dead:
					sim.cognition.forget_resident(uid)
					sim.ecology.adaptation_experiment.forget_resident(str(uid))
					sim.micro_runtime.objects.release(str(uid),sim.decision_tick)
				sim.creatures=sim.creatures.filter(func(resident:Dictionary)->bool: return not dead.has(resident.uuid))
				return
			continue
		# Freeze legacy mass before a stage change; actual tissue is resource-funded.
		if not c.has("structural_mass"):
			c.structural_mass=Balance.structural_mass(c)
		c.stage = next_stage
		c.body_growth_target=minf(0.85 if c.stage=="elder" else 1.0,size_factor(c)/maxf(0.001,float(c.genome.size)))
		if mode=="natural":
			sim.ecology.balance.reduce_body(c,sim.ecology)
		var growth: String=NATIVE_AGE_PHASES[int(age_rows[age_index*6+4])] if native_row else growth_stage(c)
		c.growth_phase=growth
		if growth!=previous_growth:
			emit(sim,"creature.life.milestone",c,"Growth",{"stage":growth})
		var stock_proxy:bool=mode=="natural" and not Balance.proxy_stock(c.spec).is_empty()
		var passive:bool=c.spec.food.is_empty() or stock_proxy
		# Pet mode includes background micro-food; no artificial feeding events or forced births.
		var nutrition: float=0.12 if passive else -0.025
		var reserve_credit:float=0.0
		if stock_proxy:
			nutrition=sim.ecology.balance.proxy_nutrition(c.spec)
		elif mode=="natural" and not passive:
			nutrition=sim.ecology.balance.digest(c,sim.ecology)-Balance.metabolism(c)
			if sim.ecology.environment_enabled and sim.ecology.AdaptationExperiment.allocation_enabled():
				reserve_credit=sim.ecology.adaptation_experiment.reserve_credit(c,sim.bundled_region_specs.get(c.spec.id,{})==c.spec,sim.ecology.mixing_policy,mode,nutrition)
				nutrition-=reserve_credit
		if mode=="pet" and not passive and float(c.satiety)<72.0:
			nutrition=0.09
			# Background micro-food is also ingested organic matter.
			sim.ecology.balance.queue_waste(c,0.002,true,sim.ecology)
		Vitals.adjust(c,Vitals.SATIETY,nutrition,sim.vitals_kernel)
		Vitals.adjust(c,Vitals.STRESS,1.0 if c.action in ["escape","defend","intervene","combat_retreat"] else (-0.8 if c.action=="combat_rest" else -0.35),sim.vitals_kernel)
		if float(c.energy)<22.0:
			if not c.resting:
				c.resting = true
				emit(sim,"creature.life.rest",c,"zZz")
		elif float(c.energy)>72.0:
			c.resting = false
		Vitals.adjust(c,Vitals.ENERGY,0.65 if c.resting or passive or c.action=="combat_rest" else (-0.32 if c.action in ["escape","pursuit","defend","intervene","combat_retreat"] else (0.12 if mode=="pet" and c.action in ["cruise","territory","courtship","follow","combat_rest"] else -0.04)),sim.vitals_kernel)
		if reserve_credit>0.0:
			Vitals.adjust(c,Vitals.ENERGY,reserve_credit,sim.vitals_kernel)
		if float(c.satiety)<12.0 or float(c.stress)>85.0:
			Health.injury(c,"starvation" if float(c.satiety)<12.0 else "stress",0.002 if mode=="natural" else 0.15,0.0 if natural_death and not c.protected else 1.0,sim.vitals_kernel)
		elif float(c.satiety)>60.0 and (not sim.ecology.environment_enabled or not bool(c.get("environment_risk",false))) and not bool(c.get("air_risk",false)) and float(c.get("illness",0.0))<=0.0 and float(c.get("parasite_load",0.0))<0.15 and not bool(c.get("fatal_air_deprivation",false)):
			Health.heal(c,0.18 if mode=="pet" else 0.015,sim.vitals_kernel)
		Health.decay(c,1.0)
		if float(c.satiety)<20.0 and clock-float(c.last_life_event)>60.0:
			c.last_life_event = clock
			emit(sim,"creature.life.hungry",c,"Hungry!")
		if natural_death and not c.protected and (age>=lifespan or float(c.health)<=0.0):
			record_death(sim,c,death_reason(c,age>=lifespan,sim.ecology))
			if _lineage.get(c.uuid,{}).get("death_at")!=null:
				dead.append(c.uuid)
			elif sim.lifecycle_fault:
				for uid in dead:
					sim.cognition.forget_resident(uid)
					sim.ecology.adaptation_experiment.forget_resident(str(uid))
					sim.micro_runtime.objects.release(str(uid),sim.decision_tick)
				sim.creatures=sim.creatures.filter(func(resident:Dictionary)->bool: return not dead.has(resident.uuid))
				return
			continue
		if not natural_death or c.protected:
			Vitals.minimum(c,Vitals.HEALTH,1.0,sim.vitals_kernel)
			c.erase("fatal_air_deprivation")
		if not groups.has(c.spec.id):
			groups[c.spec.id] = []
		groups[c.spec.id].append(c)
	for uid in dead:
		by_id.erase(uid)
		sim.cognition.forget_resident(uid)
		sim.ecology.adaptation_experiment.forget_resident(str(uid))
		sim.micro_runtime.objects.release(str(uid),sim.decision_tick)
	if not dead.is_empty():
		sim.creatures = sim.creatures.filter(func(c: Dictionary) -> bool: return not dead.has(c.uuid))
	# After survival checks; dead or removed mothers cannot feed.
	if mode=="natural":
		for calf in sim.creatures:
			if StageDiet.nursing_fraction(calf)>0.0:
				var nursing_mother:=StageDiet.mother(calf,by_id)
				if not nursing_mother.is_empty():
					sim.ecology.balance.nurse(nursing_mother,calf)
	# Simplified, one-way sex change for explicitly modeled species only.
	for sid in groups:
		var members: Array = groups[sid]
		# Northern shrimp mature as males, then transition by age rather than
		# the absence of a dominant female. 4.5 years is a game proxy.
		if sid=="northern_shrimp":
			for c in members:
				if c.sex=="male" and c.stage=="adult" and float(c.age_seconds)>=4.5*YEAR_SECONDS and not c.brooding and c.partner_uuid=="" and conception_condition(c):
					c.sex="female"
					Graph.put(graph_kernel,"lineage",_lineage[c.uuid],"sex","female")
					c.cooldown_until=maxf(float(c.cooldown_until),clock+86400.0)
					emit(sim,"creature.life.sex_change",c,"Sex change",{"kind":"protandry"})
			continue
		# Sex-transition rules are pinned to each resident's resource version.
		# A mixed-version group cannot supply a reliable dominance context.
		var mixed_profiles:=false
		for member in members:
			if not compatible_mates(members[0],member):
				mixed_profiles=true
				break
		if mixed_profiles:
			continue
		var protandry:bool=is_protandrous(members[0])
		var protogyny:bool=is_protogynous(members[0])
		if not protandry and not protogyny:
			continue
		var from_sex:String="male" if protandry else "female"
		var to_sex:String="female" if protandry else "male"
		var existing:=false
		var candidates:=0
		var candidate: Dictionary = {}
		for c in members:
			existing=existing or c.sex==to_sex
			if c.stage=="adult" and c.sex==from_sex and not c.brooding and c.partner_uuid=="":
				candidates+=1
				if candidate.is_empty() or size_factor(c)>size_factor(candidate):
					candidate=c
		if not existing and not candidate.is_empty() and (protandry or (candidates>=2 and conception_condition(candidate))):
			candidate.sex=to_sex
			Graph.put(graph_kernel,"lineage",_lineage[candidate.uuid],"sex",to_sex)
			if protogyny:
				# Provisional simulation-clock recovery before reproduction.
				candidate.cooldown_until=maxf(float(candidate.cooldown_until),clock+86400.0)
			emit(sim,"creature.life.sex_change",candidate,"Sex change",{"kind":"protandry" if protandry else "protogyny"})
	# Finish existing broods first; eggs survive parental loss, carried brood does not.
	var pending: Array[Dictionary] = []
	var incubation_input:=PackedFloat64Array()
	var incubation_result:=PackedFloat64Array()
	if sim.native_motion.active() and OS.get_environment("NEONOCEAN_NATIVE_LIFE")!="0" and sim.native_motion.kernel.has_method("remaining_batch"):
		for brood in _broods:
			incubation_input.append(float(brood.get("remaining_biological",0.0)))
		incubation_result=sim.native_motion.kernel.remaining_batch(incubation_input,gestation_seconds)
	var brood_index:=-1
	for brood in _broods:
		brood_index+=1
		var carrier: Dictionary = by_id.get(brood.carrier,{})
		if dead.has(brood.carrier):
			carrier={}
		if brood.kind in ["live","male_brood"] and carrier.is_empty():
			lose_brood(sim,brood,carrier,"carrier_lost")
			continue
		var nursery:String=str(brood.get("nursery",""))
		# Emperor penguin egg handoff: only the female lays; the male
		# incubates. Both must reach the ice platform before the handoff.
		var incubator:Dictionary=by_id.get(brood.get("incubator",""),{})
		if brood.has("incubator") and incubator.is_empty():
			lose_brood(sim,brood,carrier,"incubator_lost")
			continue
		if nursery!="" and brood.kind=="egg" and not bool(brood.get("laid",false)):
			if carrier.is_empty():
				lose_brood(sim,brood,carrier,"carrier_lost_before_laying")
				continue
			if not sim.ecology.environment_enabled or not sim.ecology.habitat.at_nursery(carrier,nursery) or (not incubator.is_empty() and not sim.ecology.habitat.at_nursery(incubator,nursery)):
				defer_brood(sim,brood,carrier,pending,"nursery_unavailable")
				continue
			clear_brood_wait(sim,brood,carrier)
			Graph.put(graph_kernel,"broods",brood,"laid",true)
			Graph.put(graph_kernel,"broods",brood,"pos",sim.ecology.habitat.nursery_target(nursery,brood.spec))
			if not incubator.is_empty():
				carrier.brooding=false
				carrier=incubator
				Graph.put(graph_kernel,"broods",brood,"carrier",incubator.uuid)
				emit(sim,"creature.life.egg_handoff",carrier,"Incubating",{"parents":brood.parents.duplicate(),"count":int(brood.count),"kind":"egg"})
		if nursery!="" and brood.kind=="egg" and (not sim.ecology.environment_enabled or not sim.ecology.habitat.nursery_for(brood.spec,nursery) or (not incubator.is_empty() and not sim.ecology.habitat.at_nursery(incubator,nursery))):
			defer_brood(sim,brood,carrier,pending,"nursery_unavailable")
			continue
		if not carrier.is_empty() and brood.kind in ["live","male_brood"]:
			Graph.put(graph_kernel,"broods",brood,"pos",carrier.pos)
		var ready_to_birth: bool=clock>=float(brood.due)
		if brood.has("remaining_biological"):
			var old_remaining: float=float(brood.remaining_biological)
			if incubation_result.size()==incubation_input.size() and brood_index<incubation_result.size() and old_remaining==incubation_input[brood_index] and is_finite(incubation_result[brood_index]):
				Graph.put(graph_kernel,"broods",brood,"remaining_biological",incubation_result[brood_index])
			else:
				Graph.put(graph_kernel,"broods",brood,"remaining_biological",maxf(0.0,old_remaining-gestation_seconds))
			# Estimated simulation-clock due time, not an absolute wall timestamp.
			Graph.put(graph_kernel,"broods",brood,"due",clock+float(brood.remaining_biological)/minf(float(time_scale),MAX_REPRODUCTION_SCALE))
			ready_to_birth=float(brood.remaining_biological)<=0.0
		# Breeding setting stops new conceptions, not existing pregnancies.
		# View mode freezes the entire biological clock before reaching this.
		# A distributed reservation can advance its countdown in a detached
		# engine, but only a future signed funding executor may deliver it.
		if brood.has("sharedGestation"):
			pending.append(brood)
			continue
		if not ready_to_birth:
			clear_brood_wait(sim,brood,carrier)
			pending.append(brood)
			continue
		if nursery!="" and (not sim.ecology.environment_enabled or not sim.ecology.habitat.nursery_for(brood.spec,nursery) or (brood.kind!="egg" and not sim.ecology.habitat.at_nursery(carrier,nursery))):
			defer_brood(sim,brood,carrier,pending,"nursery_unavailable")
			continue
		if nursery!="":
			Graph.put(graph_kernel,"broods",brood,"pos",sim.ecology.habitat.nursery_target(nursery,brood.spec))
		var delivered:=0
		for i in range(int(brood.count)):
			if sim.creatures.size()>=sim.MAX_VISIBLE_CREATURES or _lineage.size()>=MAX_LINEAGE:
				break
			if mode=="natural" and not Genetics.valid_parent_sources(brood,_lineage):
				break # preserve the reserved brood; no RNG or material debit
			var opening_rng:int=rng.state
			var genes := inherit(brood.genome_a,brood.genome_b,brood.spec)
			var child: Dictionary = sim.spawn_child(brood.spec,brood.pos,brood.parents,genes,int(brood.generation),"Hello!" if brood.kind in ["live","male_brood"] else "Hatch!",brood)
			if not child.is_empty():
				delivered+=1
				if genes.mutated:
					emit(sim,"creature.life.mutation",child,"Rare!")
			else:
				rng.state=opening_rng
		# Every successful spawn has already consumed one reservation before its event.
		if int(brood.count)>0:
			if delivered>0:
				clear_brood_wait(sim,brood,carrier)
			defer_brood(sim,brood,carrier,pending,"birth_resources_or_placement")
		else:
			clear_brood_wait(sim,brood,carrier)
			release_brood_carriers(sim,brood,carrier)
	Graph.replace(graph_kernel,"broods",_broods,pending)
	# Remove each resolved reservation before creating its brood; other pairs
	# retain their own slots, including when the aquarium is at capacity.
	var previous_pairs: Array[Dictionary]=_pairs.duplicate()
	for pair in previous_pairs:
		var a: Dictionary = by_id.get(pair.a,{})
		var b: Dictionary = by_id.get(pair.b,{})
		var valid: bool = not a.is_empty() and not b.is_empty()
		if valid:
			valid = compatible_mates(a,b) and a.sex=="female" and b.sex=="male" and unrelated(a,b) and breeding_habitat(a,sim.ecology) and breeding_habitat(b,sim.ecology) and seasonal_conception(a,sim.ecology,mode) and seasonal_conception(b,sim.ecology,mode) and float(a.health)>=55.0 and float(b.health)>=55.0 and float(a.satiety)>=45.0 and float(b.satiety)>=45.0 and a.stage=="adult" and b.stage=="adult"
		if not valid or clock>=float(pair.expires) or not breeding_enabled:
			Graph.remove(graph_kernel,"pairs",_pairs,pair)
			for c in [a,b]:
				if not c.is_empty():
					c.partner_uuid = ""
					c.cooldown_until = clock+25.0
			continue
		if clock>=float(pair.ready) and a.action not in ["escape","retreat","surface","challenge"] and b.action not in ["escape","retreat","surface","challenge"] and a.pos.distance_to(b.pos)<=65.0:
			if not start_brood(sim,a,b,int(pair.count),pair):
				Graph.remove(graph_kernel,"pairs",_pairs,pair)
			a.partner_uuid = ""
			b.partner_uuid = ""
	if not breeding_enabled:
		return
	# Rotate species order per second, and reserve space for rarer sexual species.
	for resident in sim.creatures:
		Rendezvous.target(resident,"breeding",clock,by_id,mode=="natural" and breeding_enabled and sim.ecology.environment_enabled)
	var species_order: Array=groups.keys()
	if species_order.is_empty():
		return
	var offset: int=int(clock)%species_order.size()
	for k in range(species_order.size()):
		var sid: String=species_order[(offset+k)%species_order.size()]
		var members: Array=groups[sid]
		# First consider valid imported rendezvous using the ordinary local
		# pairing gates. This does not reserve a mate or bypass native checks.
		var preferred_females:Dictionary={}
		var search_radius:float=[420.0,1500.0,2400.0][activity]
		for male in members:
			var intended:String=Rendezvous.target(male,"breeding",clock,by_id,mode=="natural" and breeding_enabled and sim.ecology.environment_enabled)
			if intended.is_empty() or male.sex!="male" or not eligible(male):
				continue
			var female:Dictionary=by_id.get(intended,{})
			if female.is_empty() or female.sex!="female" or not compatible_mates(female,male) or not eligible(female) or not unrelated(female,male):
				continue
			if female.pos.distance_to(male.pos)>=search_radius or not breeding_habitat(female,sim.ecology) or not breeding_habitat(male,sim.ecology) or not seasonal_conception(female,sim.ecology,mode) or not seasonal_conception(male,sim.ecology,mode):
				continue
			preferred_females[intended]=true
		var ordered_members:Array=[]
		for member in members:
			if preferred_females.has(member.uuid):
				ordered_members.append(member)
		for member in members:
			if not preferred_females.has(member.uuid):
				ordered_members.append(member)
		for a in ordered_members:
			if available(sim)<=0:
				return
			if not eligible(a) or not breeding_habitat(a,sim.ecology) or not seasonal_conception(a,sim.ecology,mode):
				continue
			var p := profile(a)
			var room: int=species_room(sim,a,members.size())
			if room<=0:
				continue
			if p[0]=="bud":
				start_brood(sim,a,{},mini(room,rng.randi_range(int(p[5]),int(p[6]))))
				continue
			if a.sex!="female":
				continue
			var best: Dictionary = {}
			var distance: float=search_radius
			var best_is_intended:bool=false
			for b in members:
				if b.sex!="male" or not compatible_mates(a,b) or not eligible(b) or not breeding_habitat(b,sim.ecology) or not seasonal_conception(b,sim.ecology,mode) or not unrelated(a,b):
					continue
				var d: float = a.pos.distance_to(b.pos)
				# Keep the existing physical search radius; preference
				# cannot admit a distant or biologically unready mate.
				if d>=search_radius:
					continue
				var intended:bool=Rendezvous.target(b,"breeding",clock,by_id,mode=="natural" and breeding_enabled and sim.ecology.environment_enabled)==a.uuid
				if (intended and not best_is_intended) or (intended==best_is_intended and d<distance):
					distance = d
					best = b
					best_is_intended=intended
			if not best.is_empty():
				var count: int = mini(room,rng.randi_range(int(p[5]),int(p[6])))
				if sim.scale_region_budget_enabled:
					count=sim.ecology.balance.regional_birth_room(sim,best,count)
				if count<=0:
					continue
				var pair_row:Dictionary={"a":a.uuid,"b":best.uuid,"ready":clock+5.0,"expires":clock+90.0,"count":count}
				var origin:Dictionary=Rendezvous.breeding_origin(best,str(a.uuid),clock,by_id,mode=="natural" and breeding_enabled and sim.ecology.environment_enabled)
				if not origin.is_empty():
					pair_row["sharedBreedingOrigin"]=origin
				if not _reserve(sim,"pairs",pair_row):
					continue
				a.partner_uuid = best.uuid
				best.partner_uuid = a.uuid
				var details:Dictionary={"partner_uuid":best.uuid}
				details.merge(Rendezvous.complete(best,"breeding",str(a.uuid),clock,by_id,mode=="natural" and breeding_enabled and sim.ecology.environment_enabled))
				emit(sim,"creature.life.courtship",a,"<3 <3",details)

# Shared quota for automatic courtship and direct natural conception.
# Only the exact transferred pair can credit an existing reservation.
func species_quota_room(sim,c:Dictionary,population:int,previous:Dictionary={}) -> int:
	var sid: String=c.spec.id
	var credit:int=0
	if not previous.is_empty() and owns_pair_reservation(previous) and _lineage.get(previous.get("a",""),{}).get("species_id","")==sid:
		credit=int(previous.count)
	var reserved:=0
	var asexual_reserved:=0
	var asexual_young:=0
	for brood in _broods:
		if brood.spec.id==sid:
			reserved+=int(brood.count)
		if brood.kind=="bud":
			asexual_reserved+=int(brood.count)
	for pair in _pairs:
		# Pair format remains backward-compatible with previous saves.
		if _lineage.get(pair.a,{}).get("species_id","")==sid:
			reserved+=int(pair.count)
	var founder_count:=maxi(2,int(c.spec.get("count",2)))
	var quota:=founder_count+maxi(2,ceili(float(founder_count)*0.25))
	var room:=mini(available(sim)+credit,maxi(0,quota-population-reserved+credit))
	if profile(c)[0]=="bud":
		for individual in sim.creatures:
			if profile(individual)[0]=="bud" and int(individual.generation)>0:
				asexual_young+=1
		room=mini(room,maxi(0,8-asexual_young-asexual_reserved))
		# Do not reserve the final few slots for buds in a mixed world.
		if sim.creatures.size()>10:
			room=mini(room,maxi(0,available(sim)+credit-5))
	return room

func species_room(sim,c:Dictionary,population:int) -> int:
	return sim.ecology.balance.regional_birth_room(sim,c,species_quota_room(sim,c,population))

# Revalidate actual conception even when invoked outside courtship.
# Pet mode retains relaxed nutrition; natural mode requires healthy parents.
func conception_condition(c:Dictionary) -> bool:
	return float(c.health)>=(55.0 if mode=="pet" else 75.0) and float(c.satiety)>=(45.0 if mode=="pet" else 70.0) and float(c.energy)>=40.0 and float(c.stress)<70.0

func start_brood(sim, a: Dictionary, b: Dictionary, count: int,previous:Dictionary={}) -> bool:
	if not conception_condition(a) or (not b.is_empty() and not conception_condition(b)):
		return false
	if count<=0 or not breeding_enabled or mode=="view" or not breeding_habitat(a,sim.ecology) or not seasonal_conception(a,sim.ecology,mode):
		return false
	var p := profile(a)
	var kind: String = p[0]
	if (kind=="bud" and not b.is_empty()) or (kind!="bud" and (b.is_empty() or a.uuid==b.uuid or not compatible_mates(a,b) or a.sex!="female" or b.sex!="male" or not unrelated(a,b) or not breeding_habitat(b,sim.ecology) or not seasonal_conception(b,sim.ecology,mode))):
		return false
	if a.stage!="adult" or bool(a.brooding) or clock<float(a.get("reproductive_ready_at",0.0)) or float(a.age_seconds)<float(a.get("breeding_age_until",0.0)):
		return false
	if not b.is_empty() and (b.stage!="adult" or bool(b.brooding) or clock<float(b.get("reproductive_ready_at",0.0)) or float(b.age_seconds)<float(b.get("breeding_age_until",0.0))):
		return false
	if single_episode(a) and bool(a.get("reproduction_completed",false)):
		return false
	if not b.is_empty() and single_episode(b) and bool(b.get("reproduction_completed",false)):
		return false
	# Transfer the exact courtship's reserved capacity, not another pair's.
	if not previous.is_empty() and (not owns_pair_reservation(previous) or b.is_empty() or previous.get("a")!=a.uuid or previous.get("b")!=b.uuid):
		return false
	var credit:int=int(previous.get("count",0))
	count=mini(count,mini(int(p[6]),available(sim)+credit))
	if mode=="natural":
		var population:int=0
		for resident in sim.creatures:
			population+=int(resident.spec.id==a.spec.id)
		count=mini(count,species_quota_room(sim,a,population,previous))
	count=sim.ecology.balance.regional_birth_room(sim,a,count,credit,previous)
	if not b.is_empty():
		count=sim.ecology.balance.regional_birth_room(sim,b,count,credit,previous)
	if count<=0:
		return false
	var carrier: Dictionary = b if kind=="male_brood" else a
	var parents: Array = [a.uuid] if b.is_empty() else [a.uuid,b.uuid]
	var generation: int = int(a.generation)+1 if b.is_empty() else maxi(int(a.generation),int(b.generation))+1
	var row:Dictionary={"kind":kind,"carrier":carrier.uuid,"parents":parents,"generation":generation,"count":count,"due":clock+float(p[3])*breeding_multiplier(),"pos":carrier.pos,"spec":a.spec.duplicate(true),"genome_a":a.genome.duplicate(true),"genome_b":a.genome.duplicate(true) if b.is_empty() else b.genome.duplicate(true)}
	if mode=="natural":
		if not Genetics.valid_parent_sources(row,_lineage):
			return false
		row["geneticsVersion"]=Genetics.VERSION
	var nursery:String=reproductive_policy(a)[1]
	if nursery in ["shore","ice","deep","freshwater"]:
		row.nursery=nursery
		row.laid=false
		if not b.is_empty() and ((mode=="natural" and a.spec.id=="emperor_penguin") or a.spec.get("reproduction",{}).get("eggIncubation")=="father"):
			row.incubator=b.uuid
	var real:=real_profile(a)
	var duration:float=0.0
	if not real.is_empty():
		duration=float(real[4])*YEAR_SECONDS/12.0
		row.remaining_biological=duration
		row.due=clock+duration/minf(float(time_scale),MAX_REPRODUCTION_SCALE)
	if previous.has("sharedBreedingOrigin"):
		if b.is_empty() or not Rendezvous.valid_origin(previous.sharedBreedingOrigin,a.uuid,b.uuid):
			return false
		row["sharedBreedingOrigin"]=previous.sharedBreedingOrigin.duplicate(true)
	# Reservation publication precedes parent side effects. Native transfer
	# replaces both graph roots in one command and one journal revision.
	if not _reserve(sim,"broods",row,previous):
		return false
	for c in [a,b]:
		if not c.is_empty():
			c.cooldown_until = clock+float(p[4])*breeding_multiplier()
			Vitals.adjust(c,Vitals.ENERGY,-12.0,sim.vitals_kernel)
			Vitals.adjust(c,Vitals.SATIETY,-8.0,sim.vitals_kernel)
			if single_episode(c):
				c.reproduction_completed=true
	carrier.brooding=kind in ["live","male_brood"] or row.has("nursery")
	if row.has("incubator"):
		b.brooding=true
	if not real.is_empty():
		a.breeding_age_until=maxf(float(a.get("breeding_age_until",0.0)),float(a.age_seconds)+maxf(float(real[5])*YEAR_SECONDS,duration))
		carrier.breeding_age_until=maxf(float(carrier.get("breeding_age_until",0.0)),float(carrier.age_seconds)+duration)
		a.reproductive_ready_at=maxf(float(a.get("reproductive_ready_at",0.0)),clock+maxf(float(real[5])*YEAR_SECONDS,duration)/MAX_REPRODUCTION_SCALE)
		carrier.reproductive_ready_at=maxf(float(carrier.get("reproductive_ready_at",0.0)),clock+duration/MAX_REPRODUCTION_SCALE)
	var label := "Eggs!" if kind=="egg" else ("Bud!" if kind=="bud" else ("Brooding" if kind=="male_brood" else "Expecting"))
	var details:Dictionary=Rendezvous.birth_details(row,parents)
	details.merge({"count":count,"kind":kind})
	emit(sim,"creature.life.brood",carrier,label,details)
	return true

# Movement priority is below urgent escape/breathing; no teleported parents.
func nursery_goal(c:Dictionary,eco) -> Dictionary:
	if mode=="view" or not eco.environment_enabled:
		return {}
	for brood in _broods:
		var kind:String=str(brood.get("nursery",""))
		if kind=="" or (brood.carrier!=c.uuid and brood.get("incubator","")!=c.uuid) or not eco.habitat.nursery_for(c.spec,kind):
			continue
		if brood.kind=="egg" and bool(brood.get("laid",false)) and brood.get("incubator","")!=c.uuid:
			continue
		if brood.kind!="egg" and float(brood.get("remaining_biological",maxf(0.0,float(brood.due)-clock)*time_scale))>86400.0:
			continue
		return {"pos":eco.habitat.nursery_target(kind,c.spec),"kind":kind}
	return {}


func stage_shared_gestation(sim,brood:Dictionary) -> bool:
	if OS.get_environment("NEONOCEAN_SHARED_GESTATION_DIR").is_empty() or mode!="natural" or not breeding_enabled or graph_kernel==null or not graph_kernel.graph_active() or not graph_kernel.has_method("scale_reserve") or not brood.has("sharedGestation") or not Genetics.valid_parent_sources(brood,_lineage):
		return false
	var mother:Dictionary={}
	for resident in sim.creatures:
		if resident.uuid==brood.carrier:
			mother=resident
		if resident.uuid==brood.sharedGestation.father or resident.uuid==brood.sharedGestation.childUUID:
			return false
	if mother.is_empty() or mother.sex!="female" or mother.spec!=brood.spec or mother.brooding or mother.partner_uuid!="" or mother.stage!="adult" or not conception_condition(mother):
		return false
	if not _reserve(sim,"broods",brood):
		return false
	mother.brooding=true
	return true


# Detached worker only: a mature, owned reservation funds the single calf
# through the same atomic native material / identity / graph commit as local
# birth. Remote paternal identity contributes genetics, not local mass.
# Detached executor uses the normal mature-brood waiting policy. A
# failed native material admission is not itself a miscarriage, and no
# synthetic child or refund is created. Only a real elapsed blocked interval
# can end this exact reservation with a local loss event.
func attempt_shared_delivery(sim,brood:Dictionary) -> Dictionary:
	if OS.get_environment("NEONOCEAN_SHARED_GESTATION_DIR").is_empty() or OS.get_environment("NEONOCEAN_SHARED_GESTATION_BIRTH")!="1" or mode!="natural" or graph_kernel==null or not graph_kernel.graph_active() or not owns_reservation(brood) or not brood.has("sharedGestation") or float(brood.get("remaining_biological",-1))!=0.0 or not Genetics.valid_parent_sources(brood,_lineage):
		return {}
	var mother:Dictionary={}
	for resident in sim.creatures:
		if resident.uuid==brood.carrier: mother=resident
		if resident.uuid==brood.sharedGestation.father or resident.uuid==brood.sharedGestation.childUUID: return {}
	if mother.is_empty() or not mother.brooding or float(mother.health)<=0.0:
		return {}
	var child:Dictionary=deliver_shared_gestation(sim,brood)
	if not child.is_empty(): return child
	if sim.lifecycle_fault: return {}
	var pending:Array[Dictionary]=[]
	defer_brood(sim,brood,mother,pending,"birth_resources_or_placement")
	if pending.is_empty():
		Graph.remove(graph_kernel,"broods",_broods,brood)
	return {}

func deliver_shared_gestation(sim,brood:Dictionary) -> Dictionary:
	if OS.get_environment("NEONOCEAN_SHARED_GESTATION_DIR").is_empty() or OS.get_environment("NEONOCEAN_SHARED_GESTATION_BIRTH")!="1" or mode!="natural" or not owns_reservation(brood) or not brood.has("sharedGestation") or float(brood.get("remaining_biological",-1))!=0.0 or not Genetics.valid_parent_sources(brood,_lineage):
		return {}
	var mother:Dictionary={}
	for resident in sim.creatures:
		if resident.uuid==brood.carrier:
			mother=resident
		if resident.uuid==brood.sharedGestation.father or resident.uuid==brood.sharedGestation.childUUID:
			return {}
	if mother.is_empty() or not mother.brooding or float(mother.health)<=0.0 or not breeding_habitat(mother,sim.ecology):
		return {}
	var opening_rng:int=rng.state
	var genes:=inherit(brood.genome_a,brood.genome_b,brood.spec)
	var child:Dictionary=sim.spawn_child(brood.spec,mother.pos,brood.parents,genes,int(brood.generation),"Hello!",brood)
	if child.is_empty():
		rng.state=opening_rng
		return {}
	# Native commit consumed the exact single slot. Remove its zero-count
	# projection before capture. Other reservations retain their identity.
	Graph.remove(graph_kernel,"broods",_broods,brood)
	release_brood_carriers(sim,brood,mother)
	return child
