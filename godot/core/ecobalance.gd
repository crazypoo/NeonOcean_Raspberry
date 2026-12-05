extends RefCounted
const Graph=preload("res://core/world_graph.gd")
var graph_kernel=null
var aux_kernel=null
const Vitals=preload("res://core/vital_state.gd")
## Game-scale resource stocks. Visible plankton represent, rather than enumerate, stocks.
const StageDiet=preload("res://core/life_stage_diet.gd")
const Health=preload("res://core/health_history.gd")
const PROFILES := {
	"phyto":[0.1,0.5,1,2,28],"seaweed":[1.0,0.5,1,4,29],
	"zoo":[0.2,1.3,2,2,28],"krill":[0.4,1.2,2,-2,24],
	"shrimp":[0.8,1.1,2,15,30],"hermit":[1.0,0.8,2,15,30],
	"snail":[0.6,0.6,2,10,30],"fish":[1.0,1.0,3,18,29],
	"clownfish":[1.1,1.0,3,22,31],"seahorse":[0.8,0.9,3,15,29],
	"jelly":[1.2,0.6,3,5,29],"coral":[1.0,0.5,3,22,30],
	"anemone":[1.0,0.6,3,18,30],"starfish":[1.0,0.7,3,5,28],
	"crab":[1.8,0.8,3,8,30],"squid":[3.0,1.3,4,3,29],
	"octopus":[3.5,1.0,4,5,29],"turtle":[8.0,0.7,3,18,30],
	"seal":[12.0,1.1,4,-2,25],"dolphin":[14.0,1.2,4,8,30],
	"shark":[18.0,1.0,4,10,30],"pilot":[25.0,1.1,4,5,28],
	"orca":[40.0,1.2,5,-2,28],"whale":[65.0,0.8,3,-2,27],
	"humpback":[50.0,0.9,3,-2,28],"sperm":[48.0,1.0,4,2,28]
}
# Optional species have independent approximate ecological profiles.
const REPRESENTATIVE_IDS=["neon_fish","shark","dolphin","seal","squid","shrimp","jellyfish","clownfish","seahorse","octopus","krill","crab","hermit_crab","sea_turtle","coral","sea_anemone","starfish","sea_snail","seaweed","phytoplankton","zooplankton","pilot_whale","marine_diatoms","marine_dinoflagellates","ice_algae"]
# Initial 24 IDs previously selected these game profiles by render shape.
# Pin their existing parameters to identity, without claiming measured tolerances.
const BASE_SPECIES_PROFILES={
	"neon_fish":PROFILES.fish,"shark":PROFILES.shark,"orca":PROFILES.orca,"blue_whale":PROFILES.whale,
	"dolphin":PROFILES.dolphin,"seal":PROFILES.seal,"squid":PROFILES.squid,"shrimp":PROFILES.shrimp,
	"jellyfish":PROFILES.jelly,"clownfish":PROFILES.clownfish,"seahorse":PROFILES.seahorse,"octopus":PROFILES.octopus,
	"krill":PROFILES.krill,"crab":PROFILES.crab,"hermit_crab":PROFILES.hermit,"sea_turtle":PROFILES.turtle,
	"coral":PROFILES.coral,"sea_anemone":PROFILES.anemone,"starfish":PROFILES.starfish,"sea_snail":PROFILES.snail,
	"seaweed":PROFILES.seaweed,"humpback_whale":PROFILES.humpback,"pilot_whale":PROFILES.pilot,"sperm_whale":PROFILES.sperm
}
const REGIONAL_PROFILES := {
	"giant_pacific_octopus":[6,1,4,5,16],
	"hawaiian_monk_seal":[12,1.1,4,19,29],
	"pacific_bluefin_tuna":[7,1.4,4,8,27],
	"japanese_spider_crab":[4,0.8,3,5,18],
	"atlantic_cod":[3,1,4,2,16],
	"atlantic_herring":[0.8,1.1,3,3,18],
	"north_atlantic_right_whale":[50,0.8,3,3,23],
	"atlantic_goliath_grouper":[6,1,4,20,30],
	"queen_conch":[1,0.6,2,22,31],
	"indian_ocean_humpback_dolphin":[14,1.2,4,20,31],
	"seychelles_anemonefish":[1,1,3,23,30],
	"seagrass":[1,0.5,1,18,32],
	"beluga":[16,1.1,4,-2,12],
	"bowhead_whale":[65,0.8,3,-2,10],
	"greenland_shark":[20,0.65,4,-2,10],
	"arctic_cod":[0.7,1,3,-2,7],
	"ringed_seal":[10,1.1,4,-2,12],
	"ice_algae":[0.1,0.5,1,-2,4],
	"leopard_seal":[16,1.2,4,-2,12],
	"antarctic_silverfish":[0.8,1,3,-2,5],
	"antarctic_krill":[0.4,1.2,2,-2,5],
	"giant_squid":[9,1.3,4,2,16],
	"cold_water_coral":[1,0.5,3,2,15],
	"kelp":[1.5,0.5,1,4,18],
	"sea_otter":[8.7,1,4,2,18],
	"wolf_eel":[4.4,1,4,3,17],
	"american_lobster":[2.9,1,3,0,20],
	"dugong":[20.3,1,2,20,32],
	"west_indian_ocean_coelacanth":[3.6,1,4,12,23],
	"reef_manta_ray":[6.3,1,3,22,30],
	"whale_shark":[10.9,1,3,20,31],
	"narwhal":[17.2,1,4,-2,10],
	"walrus":[17.2,1,4,-2,12],
	"emperor_penguin":[8.3,1,4,-2,6],
	"adelie_penguin":[5,1,4,-2,6],
	"crabeater_seal":[13.5,1,3,-2,8],
	"deep_sea_anglerfish":[2,1,4,1,9],
	"deep_sea_brittle_star":[1.7,1,3,1,12],
	"sea_cucumber":[1.7,1,3,-2,28],
	"sea_urchin":[2,1,2,2,25],
	"garibaldi":[1.3,1,3,12,23],
	"california_sheephead":[2.4,1,4,12,24],
	"pacific_halibut":[3.2,1,4,2,16],
	"chum_salmon":[2.6,1,4,2,18],
	"pacific_sardine":[0.7,1,3,9,24],
	"black_rockfish":[2.2,1,4,5,18],
	"california_sea_lion":[12.2,1,4,10,25],
	"pacific_white_sided_dolphin":[12.5,1,4,6,21],
	"crown_of_thorns":[2.6,1,4,23,31],
	"giant_clam":[2.9,1,3,23,31],
	"atlantic_mackerel":[1.8,1,3,5,20],
	"haddock":[2.3,1,4,2,15],
	"european_hake":[2.4,1,4,6,20],
	"atlantic_bluefin_tuna":[5.3,1,4,8,27],
	"harbor_porpoise":[9,1,4,2,20],
	"gray_seal":[14.1,1,4,0,18],
	"queen_angelfish":[1.6,1,3,23,30],
	"stoplight_parrotfish":[2.3,1,2,23,30],
	"caribbean_spiny_lobster":[2.8,1,3,22,30],
	"atlantic_sea_scallop":[1.7,1,3,2,18],
	"powder_blue_tang":[1.3,1,2,24,30],
	"regal_angelfish":[1.4,1,3,24,30],
	"moorish_idol":[1.7,1,3,23,30],
	"humphead_wrasse":[5,1,4,23,30],
	"giant_trevally":[3.6,1,4,22,31],
	"indian_mackerel":[1.1,1,3,22,31],
	"longnose_butterflyfish":[1.2,1,3,23,30],
	"indian_ocean_bottlenose":[12.2,1,4,20,31],
	"tiger_shark":[6.8,1,4,20,30],
	"giant_tiger_prawn":[1.3,1,3,20,32],
	"shorthorn_sculpin":[1.7,1,4,-2,12],
	"arctic_char":[1.7,1,4,-2,12],
	"capelin":[0.7,1,3,-2,10],
	"northern_shrimp":[0.8,1,3,-2,10],
	"bearded_seal":[14.3,1,4,-2,8],
	"harp_seal":[11.7,1,4,-2,12],
	"hooded_seal":[16.3,1,4,-2,10],
	"arctic_copepod":[0.2,1,2,-2,5],
	"weddell_seal":[15.2,1,4,-2,6],
	"southern_elephant_seal":[23.7,1,4,-2,12],
	"chinstrap_penguin":[5.8,1,4,-2,8],
	"gentoo_penguin":[7.3,1,4,-2,9],
	"antarctic_toothfish":[4.8,1,4,-2,5],
	"mackerel_icefish":[1.5,1,4,-2,5],
	"crystal_krill":[0.3,1,2,-2,3],
	"antarctic_squid":[1.7,1,4,-2,6],
	"green_sea_turtle":[17.2,1,2,20,31],
	"hawksbill_turtle":[13.5,1,3,22,31],
	"oceanic_manta":[9.6,1,3,20,30],
	"moon_jelly":[2.3,1,4,5,25],
	"common_octopus":[2.8,1,4,10,28],
	"tube_worm":[1.4,1,3,2,14],
	"marine_diatoms":[0.1,1,1,-2,30],
	"marine_dinoflagellates":[0.1,1,1,18,31]
}
const REGIONAL_STOCK_DIET := {
	"giant_pacific_octopus":["benthos"],
	"hawaiian_monk_seal":["forage"],
	"pacific_bluefin_tuna":["forage","krill"],
	"japanese_spider_crab":["benthos"],
	"atlantic_cod":["forage","benthos"],
	"atlantic_herring":["zoo","krill"],
	"north_atlantic_right_whale":["zoo","krill"],
	"atlantic_goliath_grouper":["forage","benthos"],
	"queen_conch":["seaweed"],
	"indian_ocean_humpback_dolphin":["forage"],
	"seychelles_anemonefish":["zoo"],
	"seagrass":[],
	"beluga":["forage","benthos"],
	"bowhead_whale":["zoo","krill"],
	"greenland_shark":["forage"],
	"arctic_cod":["zoo","krill"],
	"ringed_seal":["forage","krill"],
	"ice_algae":[],
	"leopard_seal":["forage","krill"],
	"antarctic_silverfish":["zoo","krill"],
	"antarctic_krill":["phyto"],
	"giant_squid":["forage"],
	"cold_water_coral":["zoo"],
	"kelp":[],
	"sea_otter":["benthos"],
	"wolf_eel":["benthos","forage"],
	"american_lobster":["benthos"],
	"dugong":["seaweed"],
	"west_indian_ocean_coelacanth":["forage","benthos"],
	"reef_manta_ray":["zoo","krill"],
	"whale_shark":["zoo","krill"],
	"narwhal":["forage","benthos"],
	"walrus":["benthos"],
	"emperor_penguin":["forage","benthos"],
	"adelie_penguin":["forage","benthos"],
	"crabeater_seal":["krill"],
	"deep_sea_anglerfish":["forage","benthos"],
	"deep_sea_brittle_star":["benthos"],
	"sea_cucumber":["benthos"],
	"sea_urchin":["seaweed"],
	"garibaldi":["zoo","krill"],
	"california_sheephead":["forage","benthos"],
	"pacific_halibut":["forage","benthos"],
	"chum_salmon":["forage","benthos"],
	"pacific_sardine":["zoo","krill"],
	"black_rockfish":["forage","benthos"],
	"california_sea_lion":["forage","benthos"],
	"pacific_white_sided_dolphin":["forage","benthos"],
	"crown_of_thorns":["benthos"],
	"giant_clam":["zoo"],
	"atlantic_mackerel":["zoo","krill"],
	"haddock":["forage","benthos"],
	"european_hake":["forage","benthos"],
	"atlantic_bluefin_tuna":["forage","benthos"],
	"harbor_porpoise":["forage","benthos"],
	"gray_seal":["forage","benthos"],
	"queen_angelfish":["zoo","krill"],
	"stoplight_parrotfish":["seaweed"],
	"caribbean_spiny_lobster":["benthos"],
	"atlantic_sea_scallop":["zoo"],
	"powder_blue_tang":["seaweed"],
	"regal_angelfish":["zoo","krill"],
	"moorish_idol":["zoo","krill"],
	"humphead_wrasse":["forage","benthos"],
	"giant_trevally":["forage","benthos"],
	"indian_mackerel":["zoo","krill"],
	"longnose_butterflyfish":["zoo","krill"],
	"indian_ocean_bottlenose":["forage","benthos"],
	"tiger_shark":["forage","benthos"],
	"giant_tiger_prawn":["benthos"],
	"shorthorn_sculpin":["forage","benthos"],
	"arctic_char":["forage","benthos"],
	"capelin":["zoo","krill"],
	"northern_shrimp":["benthos"],
	"bearded_seal":["forage","benthos"],
	"harp_seal":["forage","benthos"],
	"hooded_seal":["forage","benthos"],
	"arctic_copepod":["phyto"],
	"weddell_seal":["forage","benthos"],
	"southern_elephant_seal":["forage","benthos"],
	"chinstrap_penguin":["forage","benthos"],
	"gentoo_penguin":["forage","benthos"],
	"antarctic_toothfish":["forage","benthos"],
	"mackerel_icefish":["forage","benthos"],
	"crystal_krill":["phyto"],
	"antarctic_squid":["forage","benthos"],
	"green_sea_turtle":["seaweed"],
	"hawksbill_turtle":["benthos"],
	"oceanic_manta":["zoo","krill"],
	"moon_jelly":["forage","benthos"],
	"common_octopus":["forage","benthos"],
	"tube_worm":["zoo"],
	"marine_diatoms":[],
	"marine_dinoflagellates":[]
}
const STOCK_KEYS=["phyto","zoo","krill","seaweed","forage","benthos"]
const DEFAULT_STOCKS={"phyto":650.0,"zoo":360.0,"krill":300.0,"seaweed":400.0,"forage":250.0,"benthos":220.0}
const BUILTIN_STOCKS={
	"neon_fish":["zoo"],
	"shark":["forage"],
	"orca":["forage"],
	"blue_whale":["krill"],
	"dolphin":["forage"],
	"seal":["forage"],
	"squid":["forage","krill"],
	"shrimp":["phyto","benthos"],
	"jellyfish":["krill","zoo"],
	"clownfish":["zoo"],
	"seahorse":["krill","zoo"],
	"octopus":["benthos"],
	"krill":["phyto"],
	"crab":["benthos"],
	"hermit_crab":["seaweed","benthos"],
	"sea_turtle":["seaweed"],
	"coral":["zoo"],
	"sea_anemone":["zoo"],
	"starfish":["benthos"],
	"sea_snail":["seaweed"],
	"seaweed":[],
	"phytoplankton":[],
	"zooplankton":["phyto"],
	"humpback_whale":["krill","zoo","forage"],
	"pilot_whale":["forage"],
	"sperm_whale":["forage"],
	"giant_pacific_octopus":["benthos"],
	"hawaiian_monk_seal":["forage"],
	"pacific_bluefin_tuna":["forage","krill"],
	"japanese_spider_crab":["benthos"],
	"atlantic_cod":["forage","benthos"],
	"atlantic_herring":["zoo","krill"],
	"north_atlantic_right_whale":["zoo","krill"],
	"atlantic_goliath_grouper":["forage","benthos"],
	"queen_conch":["seaweed"],
	"indian_ocean_humpback_dolphin":["forage"],
	"seychelles_anemonefish":["zoo"],
	"seagrass":[],
	"beluga":["forage","benthos"],
	"bowhead_whale":["zoo","krill"],
	"greenland_shark":["forage"],
	"arctic_cod":["zoo","krill"],
	"ringed_seal":["forage","krill"],
	"ice_algae":[],
	"leopard_seal":["forage","krill"],
	"antarctic_silverfish":["zoo","krill"],
	"antarctic_krill":["phyto"],
	"giant_squid":["forage"],
	"cold_water_coral":["zoo"],
	"kelp":[],
	"sea_otter":["benthos"],
	"wolf_eel":["benthos","forage"],
	"american_lobster":["benthos"],
	"dugong":["seaweed"],
	"west_indian_ocean_coelacanth":["forage","benthos"],
	"reef_manta_ray":["zoo","krill"],
	"whale_shark":["zoo","krill"],
	"narwhal":["forage","benthos"],
	"walrus":["benthos"],
	"emperor_penguin":["forage","benthos"],
	"adelie_penguin":["forage","benthos"],
	"crabeater_seal":["krill"],
	"deep_sea_anglerfish":["forage","benthos"],
	"deep_sea_brittle_star":["benthos"],
	"sea_cucumber":["benthos"],
	"sea_urchin":["seaweed"],
	"garibaldi":["zoo","krill"],
	"california_sheephead":["forage","benthos"],
	"pacific_halibut":["forage","benthos"],
	"chum_salmon":["forage","benthos"],
	"pacific_sardine":["zoo","krill"],
	"black_rockfish":["forage","benthos"],
	"california_sea_lion":["forage","benthos"],
	"pacific_white_sided_dolphin":["forage","benthos"],
	"crown_of_thorns":["benthos"],
	"giant_clam":["zoo"],
	"atlantic_mackerel":["zoo","krill"],
	"haddock":["forage","benthos"],
	"european_hake":["forage","benthos"],
	"atlantic_bluefin_tuna":["forage","benthos"],
	"harbor_porpoise":["forage","benthos"],
	"gray_seal":["forage","benthos"],
	"queen_angelfish":["zoo","krill"],
	"stoplight_parrotfish":["seaweed"],
	"caribbean_spiny_lobster":["benthos"],
	"atlantic_sea_scallop":["zoo"],
	"powder_blue_tang":["seaweed"],
	"regal_angelfish":["zoo","krill"],
	"moorish_idol":["zoo","krill"],
	"humphead_wrasse":["forage","benthos"],
	"giant_trevally":["forage","benthos"],
	"indian_mackerel":["zoo","krill"],
	"longnose_butterflyfish":["zoo","krill"],
	"indian_ocean_bottlenose":["forage","benthos"],
	"tiger_shark":["forage","benthos"],
	"giant_tiger_prawn":["benthos"],
	"shorthorn_sculpin":["forage","benthos"],
	"arctic_char":["forage","benthos"],
	"capelin":["zoo","krill"],
	"northern_shrimp":["benthos"],
	"bearded_seal":["forage","benthos"],
	"harp_seal":["forage","benthos"],
	"hooded_seal":["forage","benthos"],
	"arctic_copepod":["phyto"],
	"weddell_seal":["forage","benthos"],
	"southern_elephant_seal":["forage","benthos"],
	"chinstrap_penguin":["forage","benthos"],
	"gentoo_penguin":["forage","benthos"],
	"antarctic_toothfish":["forage","benthos"],
	"mackerel_icefish":["forage","benthos"],
	"crystal_krill":["phyto"],
	"antarctic_squid":["forage","benthos"],
	"green_sea_turtle":["seaweed"],
	"hawksbill_turtle":["benthos"],
	"oceanic_manta":["zoo","krill"],
	"moon_jelly":["zoo","krill"],
	"common_octopus":["forage","benthos"],
	"tube_worm":[],
	"marine_diatoms":[],
	"marine_dinoflagellates":[]
}
const STOCK_DIET={"zoo":["phyto"],"krill":["phyto"],"shrimp":["phyto","benthos"],"whale":["krill","zoo"],"humpback":["krill","zoo","forage"],"seahorse":["krill","zoo"],"jelly":["krill","zoo"],"fish":["zoo"],"clownfish":["zoo"],"coral":["zoo"],"anemone":["zoo"],"snail":["seaweed"],"hermit":["seaweed","benthos"],"turtle":["seaweed"],"shark":["forage"],"orca":["forage"],"dolphin":["forage"],"seal":["forage"],"pilot":["forage"],"sperm":["forage"],"squid":["forage","krill"],"octopus":["benthos"],"crab":["benthos"],"starfish":["benthos"]}
const LIMIT=1000.0
const Ledger=preload("res://core/resource_ledger.gd")
const FoodWeb=preload("res://core/food_web.gd")
const Adaptation=preload("res://core/adaptation_model.gd")
var ledger=Ledger.new()
const MaterialLedger=preload("res://core/material_ledger.gd")
var material=MaterialLedger.new()
const BodyLedger=preload("res://core/body_shadow_ledger.gd")
var body_shadow=BodyLedger.new()
# Independent oxygen INDEX, not organic or nitrogen mass.
const OXYGEN_KEYS=["opening","gasExchange","aeration","photosynthesis","respiration","decomposition","weather"]
var _oxygen_flow: Dictionary = {}
var oxygen_flow: Dictionary:
	get:
		return Graph.read(graph_kernel,"oxygenFlow",_oxygen_flow)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned oxygenFlow projection")
			return
		_oxygen_flow=value

func reset_oxygen(opening:float) -> void:
	Graph.clear(graph_kernel,"oxygenFlow",_oxygen_flow)
	for key in OXYGEN_KEYS:
		Graph.put(graph_kernel,"oxygenFlow",_oxygen_flow,key,0.0)
	Graph.put(graph_kernel,"oxygenFlow",_oxygen_flow,"opening",opening)
func restore_oxygen(raw:Variant,current:float) -> bool:
	if raw==null:
		reset_oxygen(current)
		return true
	if not raw is Dictionary or raw.size()!=OXYGEN_KEYS.size():
		return false
	for key in OXYGEN_KEYS:
		var v:Variant=raw.get(key)
		if not (v is int or v is float) or not is_finite(float(v)) or v<0.0:
			return false
	Graph.clear(graph_kernel,"oxygenFlow",_oxygen_flow)
	Graph.merge(graph_kernel,"oxygenFlow",_oxygen_flow,raw.duplicate(true))
	return true
func oxygen_adjust(eco,delta:float,reason:String) -> void:
	if not _oxygen_flow.has(reason) or reason=="opening" or not is_finite(delta):
		return
	var before:float=eco.oxygen
	if graph_kernel!=null and graph_kernel==eco.environment_kernel and graph_kernel.has_method("oxygen_account_commit"):
		var result:float=graph_kernel.oxygen_account_commit(before,delta,reason,float(_oxygen_flow[reason]))
		if is_finite(result):
			eco.apply_native_oxygen(result)
			return
	eco.oxygen=clampf(before+delta,0.0,100.0)
	Graph.put(graph_kernel,"oxygenFlow",_oxygen_flow,reason,float(_oxygen_flow[reason])+absf(float(eco.oxygen)-before))
var parasite_eggs:=0.0
var parasite_larvae:=0.0
var parasite_attached:=0.0
var parasite_cleaned:=0.0
var stocks: Dictionary={}
var stock_kernel=null
var physiology_kernel=null
var clock:=0.0
var production:=0.0
var recycling:=0.0
var consumed:=0.0
var respiration:=0.0
var stock_imported:=0.0
# Total external resource input budget per simulated environmental hour.
const IMPORT_LIMIT:=3600.0
var import_window:=0
var import_used:=0.0
func reserve_import(amount:float,environment_clock:float) -> float:
	if not is_finite(amount) or not is_finite(environment_clock) or amount<=0.0 or environment_clock<0.0:
		return 0.0
	var window:=int(environment_clock/3600.0)
	# A restored or out-of-order caller may never reopen an expired window.
	if window<import_window:
		return 0.0
	if window>import_window:
		import_window=window
		import_used=0.0
	var allowed:=minf(maxf(0.0,amount),maxf(0.0,IMPORT_LIMIT-import_used))
	import_used+=allowed
	return allowed
var fecal_mass:=0.0
var excretions:=0
var immigrants:=0
var last_migration:=0.0
var last_sample:=0.0
var history: Array=[]
var extinct: Dictionary={}
var deaths: Dictionary={}
var disease_cases:=0
var migration_enabled:=true
var semi_open_enabled:=false
var disease_enabled:=false
var cycle_enabled:=true
var events_enabled:=false
var hazard_until:float=0.0:
	set(value):
		if aux_kernel!=null and not aux_kernel.aux_commit("hazard_until",hazard_until,value):
			aux_kernel=null
		hazard_until=value
var hazard_kind:String="":
	set(value):
		if aux_kernel!=null and not aux_kernel.aux_commit("hazard_kind",hazard_kind,value):
			aux_kernel=null
		hazard_kind=value
var hazard_count:int=0:
	set(value):
		if aux_kernel!=null and not aux_kernel.aux_commit("hazard_count",hazard_count,value):
			aux_kernel=null
		hazard_count=value

func flags() -> int:
	return int(migration_enabled)|int(disease_enabled)<<1|int(cycle_enabled)<<2|int(events_enabled)<<3|int(semi_open_enabled)<<4
func set_flags(value: int) -> void:
	migration_enabled=(value&1)!=0
	semi_open_enabled=(value&16)!=0 and not migration_enabled
	disease_enabled=(value&2)!=0
	cycle_enabled=(value&4)!=0
	events_enabled=(value&8)!=0

static func profile(c: Dictionary) -> Array:
	if c.spec.id=="phytoplankton":
		return [0.1,0.5,1,-2,30] # representative functional group, not a specific taxon
	if c.spec.id=="zooplankton":
		return [0.2,1.3,2,-2,30]
	var base:Array=REGIONAL_PROFILES.get(c.spec.id,BASE_SPECIES_PROFILES.get(c.spec.id,PROFILES.get(c.spec.shape,PROFILES["fish"])))
	var declared:Variant=c.spec.get("habitat")
	if not FoodWeb.DIET.has(c.spec.id) and declared is Dictionary and declared.get("temperatureC") is Array and declared.temperatureC.size()==2:
		base=base.duplicate()
		base[3]=float(declared.temperatureC[0])
		base[4]=float(declared.temperatureC[1])
	return base
static func biomass(c: Dictionary) -> float:
	if c.has("structural_mass") and proxy_stock(c.spec).is_empty():
		return maxf(0.001,float(c.structural_mass))
	return float(profile(c)[0])*(0.35 if c.stage=="juvenile" else 0.85 if c.stage=="elder" else 1.0)*float(c.genome.get("size",1.0))
# Visible proxies represent a portion of a virtual resource population,
# not independent structural mass in the shadow balance.
const PROXY_STOCKS={"phytoplankton":"phyto","ice_algae":"phyto","marine_diatoms":"phyto","marine_dinoflagellates":"phyto","seaweed":"seaweed","kelp":"seaweed","seagrass":"seaweed","zooplankton":"zoo","arctic_copepod":"zoo","krill":"krill","antarctic_krill":"krill","crystal_krill":"krill"}
static func proxy_stock(spec:Dictionary) -> String:
	return str(PROXY_STOCKS.get(spec.id,""))
func proxy_nutrition(spec:Dictionary) -> float:
	var key:=proxy_stock(spec)
	if key.is_empty():
		return 0.0
	# Visual abundance/condition reflects the existing stock; no extra take.
	return lerpf(-0.025,0.12,clampf(float(stocks.get(key,0.0))/35.0,0.0,1.0))
static func structural_mass(c:Dictionary) -> float:
	return float(c.get("structural_mass",biomass(c))) if proxy_stock(c.spec).is_empty() else 0.0
# Actual body mass is independent of render size and biological age.
static func body_target(c:Dictionary) -> float:
	if not proxy_stock(c.spec).is_empty():
		return 0.0
	var ratio:float=clampf(float(c.get("body_growth_target",0.35 if c.stage=="juvenile" else 0.85 if c.stage=="elder" else 1.0)),0.0,1.0)
	return float(profile(c)[0])*float(c.genome.get("size",1.0))*ratio
func body_growth(c:Dictionary,available:float,eco) -> float:
	var current:=structural_mass(c)
	var desired:=body_target(c)
	var gain:=minf(maxf(0.0,desired-current),maxf(0.0,available)*0.25)
	if gain>0.0:
		Vitals.set_physiology(c,"structural_mass",current+gain,physiology_kernel)
		body_shadow.add("growth",gain)
		body_shadow.add("digestFunding",gain)
		# Export across the old five-pool boundary, internal in the shadow six-pool.
		material.add("externalOutput",gain)
	return gain
func reduce_body(c:Dictionary,eco) -> void:
	var current:=structural_mass(c)
	var loss:=minf(maxf(0.0,current-body_target(c)),current*0.0001)
	if loss<=0.0:
		return
	Vitals.set_physiology(c,"structural_mass",current-loss,physiology_kernel)
	body_shadow.add("shrinkage",loss)
	body_shadow.add("recycledShrinkage",loss)
	material.add("bodyInput",loss)
	material.add("externalInput",loss)
	eco.add_waste(c.pos,loss,"detritus",true)
# Birth preflight uses existing parental digestive reserve and tissue above
# a modeled safety floor. No partial payment on failure.
func native_lifecycle_available(sim,method:String) -> bool:
	if method in ["birth_graph_commit","death_graph_commit"] and physiology_kernel!=null and physiology_kernel.has_method("graph_active") and not physiology_kernel.graph_active():
		return false
	return physiology_kernel!=null and material.native_kernel==physiology_kernel and sim.vitals_kernel==physiology_kernel and sim.membership_kernel==physiology_kernel and physiology_kernel.has_method(method)

func native_death_graph(sim,c:Dictionary,body:float,pet:bool,row:Dictionary,event:Dictionary,capture_members:Array=[]) -> bool:
	if not native_lifecycle_available(sim,"death_graph_commit"):
		return false
	var eco=sim.ecology
	var column=eco.habitat.column
	var environment:bool=eco.environment_enabled and c.pos.is_finite()
	var layer:int=-1
	if environment:
		if column.native_kernel!=physiology_kernel:
			return false
		if eco.habitat.active():
			eco.habitat.sync_column(eco)
			if column.native_kernel!=physiology_kernel:
				return false
			layer=column.index_at(eco.habitat.depth(float(c.pos.y)))
	var graph:Dictionary={"lineage":sim.life._lineage,"events":sim.life._events,"row":row,"event":event,"sequence":sim.life.event_sequence,"detritus":eco._detritus,"pos":c.pos,"environment":environment,"nutrients":eco.nutrients,"layer":layer}
	var proxy:String=proxy_stock(c.spec)
	if not capture_members.is_empty() or event.has("sharedAggregate"):
		if pet or not physiology_kernel.has_method("scale_atomic_predation") or (not proxy.is_empty() and stock_kernel!=physiology_kernel):
			return false
		var donors:Array=[]
		for predator in capture_members:
			donors.append({"id":predator.uuid,"opening":native_physiology_opening(predator),"factor":8.0/maxf(0.5,sqrt(biomass(predator))),"efficiency":float(predator.spec.get("metabolism",{}).get("assimilation",0.75))})
		graph.capture=donors
		graph.stockSlot=STOCK_KEYS.find(proxy)
		graph.stockOpening=float(stocks.get(proxy,0.0))
		graph.requested=(biomass(c) if not proxy.is_empty() else structural_mass(c))*0.65
		if event.has("sharedCooperation"):
			if not proxy.is_empty() or not (event.has("sharedMeal") or event.has("sharedMeals")):
				return false
			graph.requested=structural_mass(c)*0.65*float(capture_members.size())/float(capture_members.size()+1)
			if event.has("sharedRemoteParticipant"):
				graph.requested=float(event.get("sharedLocalUnits",-1))/1000000.0
		if event.has("sharedAggregate"):
			graph.requested=float(event.get("sharedLocalUnits",-1))/1000000.0
		graph.mineralLayer=column.index_at(eco.habitat.depth(690.0)) if environment and eco.habitat.active() else -1
	var receipt:Dictionary=physiology_kernel.death_graph_commit(str(c.uuid),native_physiology_opening(c),native_material_opening(),body,pet,graph)
	if receipt.is_empty():
		return false
	if not capture_members.is_empty():
		var rows:PackedFloat64Array=receipt.predators
		for i in range(capture_members.size()):
			var predator:Dictionary=capture_members[i]
			predator.digest=rows[i*6+2]
			predator.digest_mass=rows[i*6+3]
			predator.gut_waste=rows[i*6+4]
		if not proxy.is_empty():
			stocks[proxy]=float(receipt.stockClosing)
			ledger.add("stockRemoved",float(receipt.stockRemoved))
		body_shadow.add("predationTransfer",float(receipt.captured))
		ledger.add("gutOverflow",float(receipt.gutOverflow))
		consumed+=float(receipt.consumed)
	c.digest=0.0
	c.digest_mass=0.0
	c.gut_waste=0.0
	apply_material_receipt(receipt.ledger,0)
	if environment:
		var water_rows:PackedFloat64Array=receipt.water
		eco.nutrients=water_rows[0]
		column.native_total=water_rows[0]
		for i in range(column.rows.size()):
			column.rows[i].nutrients=water_rows[i+1]
		ledger.add("detritusAdded",float(receipt.amount))
		ledger.add("detritusOverflow",float(receipt.overflow))
	return true

func native_death_remove(sim,c:Dictionary,body:float,removed:bool) -> float:
	if not native_lifecycle_available(sim,"death_remove_commit"):
		return -1.0
	var reserves:=float(c.get("digest_mass",0.0))+float(c.get("gut_waste",0.0))
	var receipt:PackedFloat64Array=physiology_kernel.death_remove_commit(str(c.uuid),native_physiology_opening(c),native_material_opening(),body,removed)
	if receipt.size()!=17:
		return -1.0
	c.digest=0.0
	c.digest_mass=0.0
	c.gut_waste=0.0
	apply_material_receipt(receipt,0)
	return reserves

func fund_birth(sim,parents:Array,mass:float,child:Dictionary={},birth_event:Dictionary={},reservation:Dictionary={}) -> bool:
	if mass<=0.0 and child.is_empty():
		return true
	var donors:Array=[]
	var available:=0.0
	for c in sim.creatures:
		if mass>0.0 and parents.has(c.uuid) and float(c.health)>0.0:
			var reserve:=maxf(0.0,float(c.get("digest_mass",0.0)))
			var tissue:=maxf(0.0,structural_mass(c)-body_target(c)*0.65)
			donors.append({"c":c,"reserve":reserve,"tissue":tissue})
			available+=reserve+tissue
	if available+0.000000001<mass:
		return false
	if not child.is_empty() or (physiology_kernel!=null and material.native_kernel==physiology_kernel and physiology_kernel.has_method("fund_birth_commit")):
		var ids:=PackedStringArray()
		var opening:=PackedFloat64Array()
		for row in donors:
			var c:Dictionary=row.c
			ids.append(str(c.uuid))
			opening.append_array(PackedFloat64Array([float(c.get("digest",0.0)),float(row.reserve),structural_mass(c),float(row.tissue)]))
		var receipt:=PackedFloat64Array()
		if not child.is_empty():
			if not native_lifecycle_available(sim,"birth_register_commit"):
				return false
			if native_lifecycle_available(sim,"birth_graph_commit"):
				var graph:Dictionary={"lineage":sim.life._lineage,"row":sim.life.registration_row(child),"events":sim.life._events,"event":birth_event,"sequence":sim.life.event_sequence,"reservation":reservation}
				receipt=physiology_kernel.birth_graph_commit(str(child.uuid),sim.native_vital_row(child,sim.resident_motion_enabled,true),ids,opening,native_material_opening(),mass,graph)
			else:
				receipt=physiology_kernel.birth_register_commit(str(child.uuid),sim.native_vital_row(child,sim.resident_motion_enabled,true),ids,opening,native_material_opening(),mass)
		else:
			receipt=physiology_kernel.fund_birth_commit(ids,opening,native_material_opening(),mass)
		if receipt.size()==donors.size()*5+17:
			for i in range(donors.size()):
				var c:Dictionary=donors[i].c
				c.digest=receipt[i*5+2]
				c.digest_mass=receipt[i*5+3]
				c.structural_mass=receipt[i*5+4]
				if receipt[i*5]>0.0:
					body_shadow.add("digestFunding",receipt[i*5])
				if receipt[i*5+1]>0.0:
					body_shadow.add("shrinkage",receipt[i*5+1])
					body_shadow.add("parentTransfer",receipt[i*5+1])
			apply_material_receipt(receipt,donors.size()*5)
			return true
	if not child.is_empty():
		# An unsuccessful integrated birth must not debit the parents separately.
		return false
	# Plan the entire authorized parent debit before writing any reserve.
	# Actual stock/structural/ledger writes retain the sole ecology writer.
	var debit_input:=PackedFloat64Array()
	var debit_plan:=PackedFloat64Array()
	if sim.native_motion.active() and OS.get_environment("NEONOCEAN_NATIVE_LIFE")!="0" and sim.native_motion.kernel.has_method("birth_funding_transaction"):
		for row in donors:
			debit_input.append(float(row.reserve))
			debit_input.append(float(row.tissue))
		debit_plan=sim.native_motion.kernel.birth_funding_transaction(debit_input,mass)
	var use_plan: bool=debit_plan.size()==donors.size()*2
	var remaining:=mass
	for i in range(donors.size()):
		var row:Dictionary=donors[i]
		var c:Dictionary=row.c
		var reserve:float=row.reserve
		var from_reserve: float=debit_plan[i*2] if use_plan else minf(remaining,reserve)
		if from_reserve>0.0:
			Vitals.set_physiology(c,"digest_mass",reserve-from_reserve,physiology_kernel)
			Vitals.set_physiology(c,"digest",float(c.get("digest",0.0))*(1.0-from_reserve/reserve),physiology_kernel)
			material.add("digestOut",from_reserve)
			material.add("externalOutput",from_reserve)
			body_shadow.add("digestFunding",from_reserve)
			remaining-=from_reserve
		var from_body: float=debit_plan[i*2+1] if use_plan else minf(remaining,float(row.tissue))
		if from_body>0.0:
			Vitals.set_physiology(c,"structural_mass",structural_mass(c)-from_body,physiology_kernel)
			body_shadow.add("shrinkage",from_body)
			body_shadow.add("parentTransfer",from_body)
			remaining-=from_body
	return true
static func structural_total(creatures:Array) -> float:
	var total:=0.0
	for c in creatures:
		total+=structural_mass(c)
	return total
func boundary_mode(eco) -> String:
	if semi_open_enabled:
		return "semi_open"
	return "closed" if not migration_enabled else ("open" if eco.habitat.has_surface() else "semi_open")
static func metabolism(c: Dictionary) -> float:
	return 0.025*float(profile(c)[1])*float(c.spec.get("metabolism",{}).get("rateFactor",1.0))*(1.35 if c.action in ["escape","pursuit","defend","intervene"] else 1.0)
static func lifespan(c: Dictionary,base: float) -> float:
	return base*(0.85+float(abs(int(str(c.uuid).hash()))%1001)*0.0003)
# Provisional gameplay acclimation, not a measured biological tolerance.
# At most 1.5 C, attained gradually over environmental hours, never age-scaled.
const ACCLIMATION_MAX:=Adaptation.THERMAL_MAX
const ACCLIMATION_SECONDS:=Adaptation.THERMAL_SECONDS
static func thermal_offset(c:Dictionary) -> float:
	return Adaptation.offset(float(c.get("thermal_acclimation",0.0)))

static func acclimation_step(c:Dictionary,temp:float,oxygen:float,quality:float,policy:String,dt:float,kernel=null) -> void:
	var p:=profile(c)
	var target:float=Adaptation.target(float(p[3]),float(p[4]),temp,oxygen,quality,float(c.health),float(c.satiety),policy,FoodWeb.DIET.has(str(c.spec.id)),acclimation_capacity(c))
	var current:=thermal_offset(c)
	var next:float=Adaptation.advance(current,target,dt)
	c.thermal_acclimation=next
	var cost:float=Adaptation.growth_cost(current,next)
	if cost>0.0:
		Vitals.adjust(c,Vitals.ENERGY,-cost*2.0,kernel)
		Vitals.adjust(c,Vitals.SATIETY,-cost,kernel)
		Health.injury(c,"acclimation",cost*0.1,1.0,kernel)

static func acclimation_capacity(c:Dictionary) -> float:
	return Adaptation.capacity(str(c.get("stage","adult")),str(c.spec.shape))

static func thermal_bounds(c:Dictionary,policy:String) -> Array:
	var p:=profile(c)
	return Adaptation.bounds(float(p[3]),float(p[4]),thermal_offset(c),policy,FoodWeb.DIET.has(str(c.spec.id)),acclimation_capacity(c))

static func stress_components(c:Dictionary,temp:float,salinity:float,oxygen:float,quality:float,policy:String="strict") -> Dictionary:
	var salt_stress:=maxf(0.0,absf(salinity-35.0)-5.0)
	var declared:Variant=c.spec.get("habitat")
	if not REGIONAL_PROFILES.has(c.spec.id) and declared is Dictionary and declared.get("salinityPSU") is Array and declared.salinityPSU.size()==2:
		salt_stress=maxf(0.0,maxf(float(declared.salinityPSU[0])-salinity,salinity-float(declared.salinityPSU[1])))
	var bounds:=thermal_bounds(c,policy)
	return {"cold":maxf(0.0,float(bounds[0])-temp)*0.1,"heat":maxf(0.0,temp-float(bounds[1]))*0.1,"salinity":salt_stress*0.1,"hypoxia":maxf(0.0,40.0-oxygen)*0.05,"water_quality":maxf(0.0,45.0-quality)*0.04}
static func stressor(c:Dictionary,temp:float,salinity:float,oxygen:float,quality:float,policy:String="strict") -> float:
	var total:=0.0
	for value in stress_components(c,temp,salinity,oxygen,quality,policy).values():
		total+=float(value)
	return total
func reset() -> void:
	physiology_kernel=null
	stock_kernel=null
	stocks=DEFAULT_STOCKS.duplicate(true)
	ledger.reset(stock_total())
	material.reset(0.0,0.0,12.0/MaterialLedger.SCALE,stock_total())
	body_shadow.reset(0.0)
	reset_oxygen(90.0)
	parasite_eggs=0.0
	parasite_larvae=0.0
	parasite_attached=0.0
	parasite_cleaned=0.0
	clock=0.0
	production=0.0
	recycling=0.0
	consumed=0.0
	respiration=0.0
	stock_imported=0.0
	import_window=0
	import_used=0.0
	fecal_mass=0.0
	excretions=0
	immigrants=0
	last_migration=0.0
	last_sample=0.0
	history.clear()
	extinct.clear()
	deaths.clear()
	disease_cases=0
	hazard_until=0.0
	hazard_kind=""
	hazard_count=0
	cycle_enabled=true
	events_enabled=false
	migration_enabled=OS.get_environment("NEONOCEAN_ALLOW_EXTINCTION")!="1"
	semi_open_enabled=false
	disease_enabled=OS.get_environment("NEONOCEAN_DISEASE")=="1"
func stock_total() -> float:
	var total:=0.0
	for key in STOCK_KEYS:
		total+=float(stocks.get(key,0.0))
	return total

# Called at setup/adopt fences. The native inventory is the writer for
# supported take/grow transactions; the dictionary is its synchronous read view.
func bind_native_stocks(motion) -> void:
	material.bind_native(motion)
	stock_kernel=null
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")=="0" or not motion.active():
		return
	var kernel=motion.kernel
	if not kernel.has_method("stock_sync") or not kernel.has_method("stock_commit") or not kernel.has_method("stock_clear"):
		return
	var opening:=PackedFloat64Array()
	for key in STOCK_KEYS:
		opening.append(float(stocks[key]))
	if kernel.stock_sync(opening):
		stock_kernel=kernel

func apply_stock(key:String,amount:float,add:bool) -> float:
	var opening:float=float(stocks[key])
	if stock_kernel!=null:
		var slot:int=STOCK_KEYS.find(key)
		var result: PackedFloat64Array=stock_kernel.stock_commit(slot,opening,amount,add)
		if result.size()==2:
			stocks[key]=result[1]
			return result[0]
		# Do not continue with an untrusted native writer after a failed commit.
		stock_kernel.stock_clear()
		stock_kernel=null
	var n:=minf(LIMIT-opening if add else opening,maxf(0.0,amount))
	stocks[key]=opening+n if add else opening-n
	return n

func take(key: String,amount: float,external:bool=true) -> float:
	if not stocks.has(key) or not is_finite(amount):
		return 0.0
	var n:=apply_stock(key,amount,false)
	ledger.add("stockRemoved",n)
	if external:
		material.add("externalOutput",n)
	return n
# Encounter rates fall when prey are scarce.
func forage(key: String,demand: float) -> float:
	var amount: float=float(stocks[key])
	return take(key,demand*amount/(amount+100.0),false)

# Existing food ledger is the only owner of stock removal, digestion and
# waste. Adaptation may change request weights, never consume directly.
func feed_from_stocks(sim,eco,c:Dictionary,options:Array,demand:float) -> Dictionary:
	if options.is_empty() or not is_finite(demand) or demand<=0.0 or options!=individual_stock_options(c):
		return {}
	var plan:Dictionary={}
	if eco.AdaptationExperiment.feeding_enabled() and eco.environment_enabled and sim.life.mode=="natural":
		# Recompute the stage-authorized diet; never trust an arbitrary caller
		# or stale cached option list to grant new prey rights.
		if options==individual_stock_options(c):
			plan=eco.adaptation_experiment.food_plan(c,sim.bundled_region_specs.get(c.spec.id,{})==c.spec,eco.mixing_policy,sim.life.mode,options,stocks,demand)
	var taken:float=0.0
	var shifted_taken:float=0.0
	# Reserve the maximum proposed forage debit before allowing any extra retention.
	var reserved_energy:float=0.0 if plan.is_empty() else float(plan.energyCost)
	var equal:float=demand/float(options.size())
	for key in options:
		var requested:float=equal if plan.is_empty() else float(plan.shares[key])
		var caught:float=forage(key,requested)
		var bonus:float=0.0
		if eco.environment_enabled and eco.AdaptationExperiment.allocation_enabled() and options==individual_stock_options(c):
			bonus=eco.adaptation_experiment.assimilation_bonus(c,sim.bundled_region_specs.get(c.spec.id,{})==c.spec,eco.mixing_policy,sim.life.mode)
		feed(c,caught,false,eco,bonus,sim.vitals_kernel,50.0+reserved_energy)
		taken+=caught
		# Charge only successful feeding, bounded by proposed shifted effort.
		if not plan.is_empty() and requested>equal:
			shifted_taken+=caught*(requested-equal)/requested
	var cost:float=0.0
	if not plan.is_empty() and shifted_taken>0.0:
		cost=minf(float(plan.energyCost),0.02*shifted_taken)
		Vitals.adjust(c,Vitals.ENERGY,-cost,sim.vitals_kernel)
	return {"requested":demand,"taken":taken,"adapted":not plan.is_empty(),"energyCost":cost}

func grow(key: String,amount: float,external:bool=true) -> float:
	if not stocks.has(key) or not is_finite(amount):
		return 0.0
	var n:=apply_stock(key,amount,true)
	ledger.add("stockAdded",n)
	if external:
		material.add("externalInput",n)
	return n
func feed(c: Dictionary,amount: float,external:bool=true,eco=null,adaptation_bonus:float=0.0,vitals_kernel=null,adaptation_energy_floor:float=50.0) -> void:
	if not is_finite(amount):
		return
	var mass:=maxf(0.0,amount)
	if external:
		material.add("externalInput",mass)
	var factor:=8.0/maxf(0.5,sqrt(biomass(c)))
	var before:=float(c.get("digest",0.0))
	var efficiency:float=float(c.spec.get("metabolism",{}).get("assimilation",0.75))
	var assimilated:=minf(mass*efficiency,maxf(0.0,100.0-before)/factor)
	# Only existing ingestion can fund improved retention. Extra assimilation
	# is taken out of the same waste stream; charge the actual additional mass.
	if not external and mass>0.0 and is_finite(adaptation_bonus) and adaptation_bonus>0.0 and is_finite(efficiency) and efficiency>=0.0 and efficiency<=1.0:
		var improved:float=minf(mass*minf(1.0,efficiency*(1.0+clampf(adaptation_bonus,0.0,0.05))),maxf(0.0,100.0-before)/factor)
		var extra:float=maxf(0.0,improved-assimilated)
		var cost:float=extra*0.2
		if extra>0.0 and float(c.energy)-cost>=maxf(50.0,adaptation_energy_floor):
			Vitals.adjust(c,Vitals.ENERGY,-cost,vitals_kernel)
			assimilated=improved
	Vitals.set_physiology(c,"digest",before+assimilated*factor,physiology_kernel)
	Vitals.set_physiology(c,"digest_mass",float(c.get("digest_mass",0.0))+assimilated,physiology_kernel)
	material.add("digestIn",assimilated)
	queue_waste(c,mass-assimilated,false,eco)
	consumed+=mass
func queue_waste(c: Dictionary,amount: float,external:bool=true,eco=null) -> void:
	if not is_finite(amount):
		return
	if external:
		material.add("externalInput",maxf(0.0,amount))
	var previous:=maxf(0.0,float(c.get("gut_waste",0.0)))
	var accepted:=minf(maxf(0.0,amount),maxf(0.0,25.0-previous))
	var exported:=maxf(0.0,amount-accepted)
	Vitals.set_physiology(c,"gut_waste",previous+accepted,physiology_kernel)
	material.add("gutIn",accepted)
	ledger.add("gutOverflow",exported)
	if eco!=null and eco.environment_enabled:
		mineralize(eco,exported)
	else:
		material.add("gutExport",exported)
		material.add("externalOutput",exported)
static func excretion_interval(c:Dictionary) -> float:
	return float(c.spec.get("metabolism",{}).get("excretionSeconds",60.0))+float(abs(int(str(c.uuid).hash()))%61)

# Receipt: 0=no event, -1=initialized schedule, positive=released mass.
# Existing reference callers may ignore the return value.
func release_waste(c: Dictionary,eco) -> float:
	var amount: float=float(c.get("gut_waste",0.0))
	if not eco.environment_enabled or amount<0.08 or eco.clock<float(c.get("next_excretion",0.0)):
		return 0.0
	if float(c.get("next_excretion",0.0))==0.0:
		c.next_excretion=eco.clock+excretion_interval(c)
		return -1.0
	var released:=minf(amount,4.0)
	Vitals.set_physiology(c,"gut_waste",amount-released,physiology_kernel)
	material.add("gutOut",released)
	c.next_excretion=eco.clock+excretion_interval(c)
	eco.add_waste(c.pos+Vector2(-float(c.dir)*8.0,8.0),released,"feces",true)
	fecal_mass+=released
	excretions+=1
	return released
# Conserved already-assimilated reserve transfer, not actual milk volume.
func nurse(mother:Dictionary,calf:Dictionary) -> float:
	if mother.is_empty() or StageDiet.nursing_fraction(calf)<=0.0 or mother.uuid==calf.uuid or not calf.parents.has(mother.uuid) or mother.spec.id!=calf.spec.id or mother.sex!="female" or mother.health<=0.0 or mother.stage not in ["adult","elder"] or mother.pos.distance_squared_to(calf.pos)>StageDiet.NURSING_RADIUS_SQ:
		return 0.0
	if float(mother.satiety)<35.0 or float(calf.satiety)>=88.0:
		return 0.0
	var source:=float(mother.get("digest",0.0))
	var reserve:=float(mother.get("digest_mass",0.0))
	var target:=float(calf.get("digest",0.0))
	if source<=0.0 or reserve<=0.0 or target>=2.5:
		return 0.0
	var factor:=8.0/maxf(0.5,sqrt(biomass(calf)))
	var mass:=minf(reserve*minf(source,0.35*StageDiet.nursing_fraction(calf))/source,(2.5-target)/factor)
	if mass<=0.0:
		return 0.0
	# The mother/calf reserve transfer and both formal ledger legs are
	# one native transaction when both state owners are available.
	if physiology_kernel!=null and material.native_kernel==physiology_kernel and physiology_kernel.has_method("nursing_commit"):
		var opening:=PackedFloat64Array([source,reserve,target,float(calf.get("digest_mass",0.0)),float(material.values.digestOut),float(material.values.digestIn)])
		var receipt:PackedFloat64Array=physiology_kernel.nursing_commit(str(mother.uuid),str(calf.uuid),opening,mass,factor)
		if receipt.size()==6:
			mother.digest=receipt[0]
			mother.digest_mass=receipt[1]
			calf.digest=receipt[2]
			calf.digest_mass=receipt[3]
			material.values.digestOut=receipt[4]
			material.values.digestIn=receipt[5]
			return mass
	Vitals.set_physiology(mother,"digest",maxf(0.0,source-mass*source/reserve),physiology_kernel)
	Vitals.set_physiology(mother,"digest_mass",reserve-mass,physiology_kernel)
	Vitals.set_physiology(calf,"digest",target+mass*factor,physiology_kernel)
	Vitals.set_physiology(calf,"digest_mass",float(calf.get("digest_mass",0.0))+mass,physiology_kernel)
	material.add("digestOut",mass)
	material.add("digestIn",mass)
	return mass

func native_material_opening() -> PackedFloat64Array:
	var out:=PackedFloat64Array()
	for key in MaterialLedger.KEYS:
		out.append(float(material.values[key]))
	return out

func native_physiology_opening(c:Dictionary) -> PackedFloat64Array:
	var out:=PackedFloat64Array()
	for key in Vitals.PHYS_KEYS:
		out.append(float(c.get(key,0.0)))
	return out

func apply_material_receipt(rows:PackedFloat64Array,offset:int) -> void:
	for i in range(MaterialLedger.KEYS.size()):
		material.values[MaterialLedger.KEYS[i]]=rows[offset+i]

func digest(c: Dictionary,eco=null) -> float:
	if eco!=null and eco.environment_enabled and physiology_kernel!=null and material.native_kernel==physiology_kernel and eco.habitat.column.native_kernel==physiology_kernel and physiology_kernel.has_method("digest_water_commit"):
		var column=eco.habitat.column
		var layer:int=-1
		if eco.habitat.active():
			eco.habitat.sync_column(eco)
			layer=column.index_at(eco.habitat.depth(float(c.pos.y)))
		if column.native_kernel==physiology_kernel:
			var receipt:PackedFloat64Array=physiology_kernel.digest_water_commit(str(c.uuid),native_physiology_opening(c),native_material_opening(),body_target(c),float(eco.nutrients),layer)
			if receipt.size()==26+column.rows.size():
				c.digest=receipt[4]
				c.digest_mass=receipt[5]
				c.structural_mass=receipt[7]
				apply_material_receipt(receipt,8)
				eco.nutrients=receipt[25]
				column.native_total=receipt[25]
				for i in range(column.rows.size()):
					column.rows[i].nutrients=receipt[26+i]
				if receipt[1]>0.0:
					body_shadow.add("growth",receipt[1])
					body_shadow.add("digestFunding",receipt[1])
				return receipt[0]
	# Full transaction only when no mineral destination needs to be enlisted.
	if (eco==null or not eco.environment_enabled) and physiology_kernel!=null and material.native_kernel==physiology_kernel and physiology_kernel.has_method("digest_commit"):
		var receipt:PackedFloat64Array=physiology_kernel.digest_commit(str(c.uuid),native_physiology_opening(c),native_material_opening(),body_target(c))
		if receipt.size()==25:
			c.digest=receipt[4]
			c.digest_mass=receipt[5]
			c.structural_mass=receipt[7]
			apply_material_receipt(receipt,8)
			if receipt[1]>0.0:
				body_shadow.add("growth",receipt[1])
				body_shadow.add("digestFunding",receipt[1])
			return receipt[0]
	var available:=float(c.get("digest",0.0))
	var portion:=minf(available,0.25)
	var mass:=float(c.get("digest_mass",0.0))
	var used:=mass*portion/available if available>0.0 else mass
	Vitals.set_physiology(c,"digest",available-portion,physiology_kernel)
	Vitals.set_physiology(c,"digest_mass",maxf(0.0,mass-used),physiology_kernel)
	material.add("digestOut",used)
	# Assimilation is biological; disabling environmental feedback only
	# changes the destination of the non-assimilated respiratory material.
	used-=body_growth(c,used,eco)
	if eco!=null and eco.environment_enabled:
		mineralize(eco,used*0.2,float(c.pos.y))
		material.add("respired",used*0.8)
		material.add("externalOutput",used*0.8)
	else:
		material.add("respired",used)
		material.add("externalOutput",used)
	return portion

func native_mineral_transfer(eco,mass:float,y:float,deposit:bool,external:bool) -> PackedFloat64Array:
	var column=eco.habitat.column
	if column.native_kernel==null or column.native_kernel!=material.native_kernel:
		column.native_kernel=null
		return PackedFloat64Array()
	var layer: int=-1
	if eco.habitat.active():
		eco.habitat.sync_column(eco)
		layer=column.index_at(eco.habitat.depth(y))
	if column.native_kernel==null:
		return PackedFloat64Array()
	var receipt:PackedFloat64Array=column.native_kernel.water_transfer(float(eco.nutrients),layer,mass,deposit,external,native_material_opening())
	if receipt.size()==19+column.rows.size():
		column.apply_native_transfer(receipt)
		eco.nutrients=receipt[1]
		apply_material_receipt(receipt,2+column.rows.size())
		return receipt
	# Reference fallback must never leave an active stale column owner.
	column.native_kernel=null
	return PackedFloat64Array()

func mineralize(eco,mass:float,y:float=690.0) -> void:
	if not is_finite(mass) or mass<=0.0:
		return
	if not native_mineral_transfer(eco,mass,y,true,false).is_empty():
		return
	var accepted:=minf(mass,maxf(0.0,100.0-float(eco.nutrients))/MaterialLedger.SCALE)
	if eco.habitat.active():
		eco.habitat.sync_column(eco)
		eco.habitat.column.deposit(eco.habitat.depth(y),accepted*MaterialLedger.SCALE)
	eco.nutrients=minf(100.0,float(eco.nutrients)+accepted*MaterialLedger.SCALE)
	material.add("mineralIn",accepted)
	material.add("mineralExport",mass-accepted)
	material.add("externalOutput",mass-accepted)

func withdraw_minerals(eco,mass:float,external:bool=false,y:float=100.0) -> float:
	if is_finite(mass):
		var receipt:=native_mineral_transfer(eco,maxf(0.0,mass),y,false,external)
		if not receipt.is_empty():
			return receipt[0]
	var actual:=minf(maxf(0.0,mass),float(eco.nutrients)/MaterialLedger.SCALE)
	if eco.habitat.active():
		eco.habitat.sync_column(eco)
		actual=eco.habitat.column.withdraw(eco.habitat.depth(y),actual*MaterialLedger.SCALE)/MaterialLedger.SCALE
	eco.nutrients=maxf(0.0,float(eco.nutrients)-actual*MaterialLedger.SCALE)
	material.add("mineralOut",actual)
	if external:
		material.add("externalOutput",actual)
	return actual

func drain_reserves(c:Dictionary,removed:bool=false) -> float:
	var digest_mass:=float(c.get("digest_mass",0.0))
	var gut:=float(c.get("gut_waste",0.0))
	if physiology_kernel!=null and material.native_kernel==physiology_kernel and physiology_kernel.has_method("drain_commit"):
		var receipt:PackedFloat64Array=physiology_kernel.drain_commit(str(c.uuid),native_physiology_opening(c),native_material_opening(),removed)
		if receipt.size()==17:
			c.digest=0.0
			c.digest_mass=0.0
			c.gut_waste=0.0
			apply_material_receipt(receipt,0)
			return digest_mass+gut
	material.add("digestOut",digest_mass)
	material.add("gutOut",gut)
	if removed:
		material.add("removedReserve",digest_mass+gut)
		material.add("externalOutput",digest_mass+gut)
	Vitals.set_physiology(c,"digest_mass",0.0,physiology_kernel)
	Vitals.set_physiology(c,"digest",0.0,physiology_kernel)
	Vitals.set_physiology(c,"gut_waste",0.0,physiology_kernel)
	return digest_mass+gut
func capture(predator: Dictionary,prey: Dictionary,share: float,eco=null) -> float:
	var amount:=structural_mass(prey)*0.65*share
	var proxy:=proxy_stock(prey.spec)
	if not proxy.is_empty():
		feed(predator,take(proxy,biomass(prey)*0.65*share,false),false,eco)
		return 0.0
	body_shadow.add("predationTransfer",amount)
	material.add("bodyInput",amount)
	feed(predator,amount,true,eco)
	return amount
func record_death(c: Dictionary,cause: String) -> void:
	deaths[cause]=int(deaths.get(cause,0))+1
# Local resilience indicators only: not IUCN status, alleles or effective population size.
func population_resilience(sim) -> Dictionary:
	var groups:Dictionary={}
	for c in sim.creatures:
		var sid:String=c.spec.id
		if not groups.has(sid):
			groups[sid]=[]
		groups[sid].append(c)
	var rows:Dictionary={}
	for sid in groups:
		var members:Array=groups[sid]
		var males:=0
		var females:=0
		var adults:=0
		var asexual:=0
		var generation:=0
		var trait_bins:Dictionary={}
		var genomes:Array=[]
		for c in members:
			genomes.append(c.genome)
			if c.stage=="adult":
				adults+=1
				males+=int(c.sex=="male")
				females+=int(c.sex=="female")
				asexual+=int(c.sex=="asexual")
			generation=maxi(generation,int(c.generation))
			# Quantized rendered trait combinations, not genetic heterozygosity.
			var key:String="%d:%d:%d:%d"%[roundi(float(c.genome.hue)*20),roundi(float(c.genome.size)*20),roundi(float(c.genome.speed)*20),roundi(float(c.genome.boldness)*20)]
			trait_bins[key]=true
		var pairable:=false
		if males>0 and females>0:
			for a in members:
				if a.stage!="adult" or a.sex!="female":
					continue
				for b in members:
					if b.stage=="adult" and b.sex=="male" and sim.life.unrelated(a,b):
						pairable=true
						break
				if pairable:
					break
		var risk:String="limited" if members.size()<=2 or (asexual==0 and not pairable) else "present"
		rows[sid]={"living":members.size(),"adult":adults,"adultMale":males,"adultFemale":females,"adultAsexual":asexual,"knownPairable":pairable,"traitVariants":trait_bins.size(),"traitDistribution":sim.life.Genetics.distribution(genomes),"maxGeneration":generation,"localRisk":risk}
	for sid in extinct:
		if not rows.has(sid):
			rows[sid]={"living":0,"adult":0,"adultMale":0,"adultFemale":0,"adultAsexual":0,"knownPairable":false,"traitVariants":0,"maxGeneration":0,"localRisk":"extinct"}
	return rows

func population(sim) -> Dictionary:
	var counts: Dictionary={}
	for c in sim.creatures:
		counts[c.spec.id]=int(counts.get(c.spec.id,0))+1
	return counts
# The normal primary food-web cycle commits stocks, mineral uptake,
# trophic transfers, recycling and the formal ledger at one native fence.
func commit_resource_cycle(eco,irradiance:float,fertility:float,primary_factor:float,food_factor:float) -> bool:
	var column=eco.habitat.column
	if stock_kernel==null or stock_kernel!=material.native_kernel or stock_kernel!=column.native_kernel or not stock_kernel.has_method("resource_cycle_commit"):
		return false
	var upper:int=-1
	var lower:int=-1
	if eco.habitat.active():
		eco.habitat.sync_column(eco)
		if column.native_kernel!=stock_kernel:
			return false
		upper=column.index_at(eco.habitat.depth(100.0))
		lower=column.index_at(eco.habitat.depth(690.0))
	var opening:=PackedFloat64Array()
	for key in STOCK_KEYS:
		opening.append(float(stocks[key]))
	var factor:float=eco.habitat.scene_factor("recyclingFactor")
	var deep:bool=eco.habitat.active() and not eco.habitat.has_surface()
	var receipt:PackedFloat64Array=stock_kernel.resource_cycle_commit(opening,float(eco.nutrients),native_material_opening(),PackedFloat64Array([irradiance,fertility,primary_factor,food_factor,factor,float(deep)]),PackedInt32Array([upper,lower]))
	if receipt.size()!=38+column.rows.size():
		return false
	for i in range(STOCK_KEYS.size()):
		stocks[STOCK_KEYS[i]]=receipt[i]
		ledger.add("stockRemoved",receipt[6+i])
		ledger.add("stockAdded",receipt[12+i])
	production+=receipt[18]
	recycling+=receipt[19]
	eco.nutrients=receipt[20]
	column.native_total=receipt[20]
	for i in range(column.rows.size()):
		column.rows[i].nutrients=receipt[21+i]
	apply_material_receipt(receipt,21+column.rows.size())
	oxygen_adjust(eco,receipt[18]*0.018,"photosynthesis")
	return true

func reference_resource_cycle(sim,eco,irradiance:float,fertility:float,primary_factor:float,food_factor:float) -> void:
	var phyto_need:=minf(LIMIT-float(stocks.phyto),float(stocks.phyto)*0.15*irradiance*fertility*primary_factor*(1.0-float(stocks.phyto)/LIMIT))
	var grown:=grow("phyto",withdraw_minerals(eco,phyto_need,false,100.0),false)
	var weed_need:=minf(LIMIT-float(stocks.seaweed),float(stocks.seaweed)*0.045*irradiance*fertility*primary_factor*(1.0-float(stocks.seaweed)/LIMIT))
	var seaweed:=grow("seaweed",withdraw_minerals(eco,weed_need,false,100.0),false)
	grown+=seaweed
	production+=grown
	oxygen_adjust(eco,grown*0.018,"photosynthesis")
	var grazing:=forage("phyto",float(stocks.zoo)*0.055*food_factor*(1.0-float(stocks.zoo)/LIMIT))
	mineralize(eco,grazing-grow("zoo",grazing*0.55,false))
	var krill_food:=forage("phyto",float(stocks.krill)*0.055*food_factor*(1.0-float(stocks.krill)/LIMIT))
	mineralize(eco,krill_food-grow("krill",krill_food*0.55,false))
	var forage_food:=forage("zoo",float(stocks.forage)*0.035*food_factor*(1.0-float(stocks.forage)/LIMIT))+forage("krill",float(stocks.forage)*0.025*food_factor*(1.0-float(stocks.forage)/LIMIT))
	mineralize(eco,forage_food-grow("forage",forage_food*0.45,false))
	var benthic_food:=forage("seaweed",float(stocks.benthos)*0.055*food_factor*(1.0-float(stocks.benthos)/LIMIT))
	mineralize(eco,benthic_food-grow("benthos",benthic_food*0.5,false))
	if eco.habitat.active() and not eco.habitat.has_surface():
		var deep_food:=forage("benthos",float(stocks.forage)*0.025*food_factor)
		mineralize(eco,deep_food-grow("forage",deep_food*0.45,false))
		var suspended:=forage("benthos",float(stocks.zoo)*0.02*food_factor)
		mineralize(eco,suspended-grow("zoo",suspended*0.45,false))
	# Each stock has an independent opening value; mineralization writes
	# only the nutrient column and ledger. Native output is a proposal.
	var recycle_factor: float=eco.habitat.scene_factor("recyclingFactor")
	var recycle_opening:=PackedFloat64Array()
	var recycle_plan:=PackedFloat64Array()
	if sim.native_motion.active() and OS.get_environment("NEONOCEAN_NATIVE_LIFE")!="0" and sim.native_motion.kernel.has_method("recycling_batch"):
		for key in STOCK_KEYS:
			recycle_opening.append(float(stocks[key]))
		recycle_plan=sim.native_motion.kernel.recycling_batch(recycle_opening,recycle_factor)
	for i in range(STOCK_KEYS.size()):
		var key: String=STOCK_KEYS[i]
		var request: float=float(stocks[key])*0.0015*recycle_factor
		if recycle_plan.size()==STOCK_KEYS.size() and recycle_opening[i]==float(stocks[key]) and is_finite(recycle_plan[i]) and recycle_plan[i]>=0.0:
			request=recycle_plan[i]
		var loss:=take(key,request,false)
		mineralize(eco,loss)
		recycling+=loss

func step(sim,eco) -> void:
	clock+=10.0
	var daylight:=0.2+0.8*maxf(0.0,sin(fposmod(clock,3600.0)/3600.0*TAU))
	var season:=0.9+0.1*sin(clock/86400.0*TAU)
	var irradiance:=clampf(float(eco.light)*(daylight*season if cycle_enabled and not eco.habitat.active() else 1.0),0.0,1.0)
	if eco.habitat.active():
		irradiance=eco.habitat.light_at(100.0,irradiance) if eco.habitat.has_surface() else 0.0
	if events_enabled and not eco.habitat.active() and hazard_until<=clock and int(clock)%3600==0 and sim.rng.randf()<0.35:
		hazard_kind="algal_bloom" if sim.rng.randf()<0.5 else "low_oxygen"
		hazard_until=clock+300.0
		hazard_count+=1
	if not events_enabled or eco.habitat.active() or hazard_until<=clock:
		hazard_kind=""
	if hazard_kind=="algal_bloom":
		irradiance*=0.6
		eco.quality=maxf(0.0,float(eco.quality)-0.6)
	elif hazard_kind=="low_oxygen":
		oxygen_adjust(eco,-1.0,"weather")
	var fertility:=clampf(float(eco.nutrients)/18.0,0.0,1.0)
	var primary_factor:float=eco.habitat.scene_factor("primaryProductionFactor")
	var food_factor:float=eco.habitat.scene_factor("foodWebFactor")
	if not commit_resource_cycle(eco,irradiance,fertility,primary_factor,food_factor):
		reference_resource_cycle(sim,eco,irradiance,fertility,primary_factor,food_factor)
	var diseased:=0
	for c in sim.creatures:
		if float(c.get("illness",0.0))>0.0:
			diseased+=1
	# Stock options and body mass are unchanged by feeding or illness during
	# this ecology pass. Cache only minute-boundary demand; retain original
	# population order for pressure summation and rotation for consumption.
	var import_due:bool=boundary_mode(eco)!="closed" and eco.habitat.has_surface() and int(clock)%60==0
	var stock_options_by_uuid:Dictionary={}
	if import_due:
		for individual in sim.creatures:
			stock_options_by_uuid[individual.uuid]=individual_stock_options(individual)
	var feeding_order:Array=sim.creatures
	if not feeding_order.is_empty():
		# Rotate the first consumer across each ten-second step; scarcity
		# cannot permanently privilege whichever founder was inserted first.
		var start:=int(clock/10.0)%feeding_order.size()
		feeding_order=feeding_order.slice(start)+feeding_order.slice(0,start)
	for c in feeding_order:
		# Virtual proxies are already represented by stock production/consumption.
		if not proxy_stock(c.spec).is_empty() or not eco.runtime_region_spec(c.spec):
			continue
		var need:=clampf(2.5-float(c.get("digest",0.0)),0.0,2.5)
		var demand:=need*maxf(0.5,sqrt(biomass(c)))/8.0
		if FoodWeb.feeding_kind(c.spec)=="predation":
			demand*=0.55
		if float(c.satiety)<88.0 and demand>0.0:
			var options: Array=stock_options_by_uuid[c.uuid] if import_due else individual_stock_options(c)
			feed_from_stocks(sim,eco,c,options,demand)
		var usage:=metabolism(c)*10.0*sqrt(biomass(c))
		respiration+=usage
		if disease_enabled:
			var illness:=float(c.get("illness",0.0))
			var immunity:=float(c.get("immunity",0.0))
			if illness>0.0:
				c.illness=maxf(0.0,illness-0.025-immunity*0.015)
				c.immunity=minf(1.0,immunity+0.004)
				var floor_health:float=minf(1.0,float(c.health)) if c.protected or not sim.life.natural_death else 0.0
				Health.injury(c,"disease",illness*0.5,floor_health,sim.vitals_kernel)
			elif immunity<0.5 and sim.rng.randf()<0.0008+float(diseased)*0.00015+maxf(0.0,50.0-float(eco.quality))*0.00008:
				c.illness=1.0
				disease_cases+=1
	if import_due:
		# Finite open-water recruitment, sized to local food demand rather than
		# a single 15-unit inflow that cannot sustain a large feeding guild.
		var pressure:Dictionary={}
		for c in sim.creatures:
			var options:Array=stock_options_by_uuid[c.uuid]
			if options.is_empty():
				continue
			var contribution:float=sqrt(biomass(c))/float(options.size())
			for key in options:
				pressure[key]=float(pressure.get(key,0.0))+contribution
		for key in STOCK_KEYS:
			var demand:float=float(pressure.get(key,0.0))
			var target:=clampf(80.0+demand*2.0,80.0,220.0)
			if float(stocks[key])<target:
				var requested:=minf(clampf(15.0+demand*1.5,15.0,60.0),target-float(stocks[key]))
				if boundary_mode(eco)=="semi_open":
					requested*=0.25
				stock_imported+=grow(key,reserve_import(requested,float(eco.clock)))
	var counts:=population(sim)
	var definitions: Dictionary=sim.population_definitions()
	# Previously present regional residents must not disappear from the
	# extinction ledger just because they were not a founder/seed species.
	var known_species:Dictionary={}
	for row in sim.life.lineage.values():
		known_species[str(row.species_id)]=true
	for sid in definitions:
		if not counts.has(sid) and not sim.population_managed.has(sid) and not known_species.has(sid) and not extinct.has(sid) and (REGIONAL_PROFILES.has(sid) or (not sim.bootstrap_config.is_empty() and not sim.bootstrap_config.get("seedSpecies",[]).has(sid))):
			continue
		if int(counts.get(sid,0))==0:
			extinct[sid]=true
		else:
			extinct.erase(sid)
	if sim.life.mode=="natural" and not sim.lifecycle_fault and boundary_mode(eco)=="open" and (not eco.habitat.active() or eco.habitat.migration_window) and clock-last_migration>=120.0 and sim.life.available(sim)>5 and float(eco.oxygen)>=45.0 and float(eco.quality)>=50.0:
		last_migration=clock
		# Build once per migration pass; preserve original candidate order and RNG calls.
		var sexes_by_species:Dictionary={}
		for individual in sim.creatures:
			var sid:String=individual.spec.id
			if not sexes_by_species.has(sid):
				sexes_by_species[sid]={}
			sexes_by_species[sid][individual.sex]=true
		var candidates: Array=definitions.keys()
		candidates.sort()
		# Rotate order to avoid alphabetically first species starving all others.
		var offset:=int(clock/120.0)%maxi(1,candidates.size())
		for j in range(candidates.size()):
			var sid: String=candidates[(offset+j)%candidates.size()]
			if extinct.has(sid) or int(counts.get(sid,0))==0 or not sim.regional_available(sid) or (REGIONAL_PROFILES.has(sid) and sim.bootstrap_config.is_empty()) or sim.population_managed.has(sid) or sim.installed_specs.has(sid) or (not sim.bootstrap_config.is_empty() and not sim.bootstrap_config.get("seedSpecies",[]).has(sid)):
				continue
			var spec: Dictionary=definitions[sid]
			var count: int=int(counts.get(sid,0))
			if not supports_recruitment(spec,eco):
				continue
			var sexes: Dictionary=sexes_by_species.get(sid,{})
			var sexual: bool=spec.shape not in ["coral","anemone","seaweed","phyto"]
			var need_pair: bool=sexual and spec.shape!="clownfish" and not (sexes.has("male") and sexes.has("female"))
			if count>=2 and (not need_pair or count>=4):
				continue
			if not sexual and count>=1:
				continue
			var pos:=Vector2(sim.rng.randf_range(100,1180),sim.rng.randf_range(float(spec.min_y),float(spec.max_y)))
			if eco.habitat.active():
				var viable:Dictionary=sim.habitat_spawn_layer(spec,pos.y,false,true)
				if viable.is_empty():
					continue
				pos.y=float(viable.y)
			else:
				var p:Array=profile({"spec":spec})
				if float(eco.temperature)<float(p[3])-5.0 or float(eco.temperature)>float(p[4])+5.0:
					continue
			var incoming: Dictionary=sim._spawn_individual(spec,pos,1.0,[],{},0,true,true)
			if incoming.is_empty():
				continue
			if sexual and spec.shape!="clownfish":
				if not sexes.has("male"):
					incoming.sex="male"
				elif not sexes.has("female"):
					incoming.sex="female"
				sim.life.update_lineage_field(str(incoming.uuid),"sex",incoming.sex)
			immigrants+=1
			if sim.population_revision<2147483646:
				sim.population_revision+=1
			sim.life.emit(sim,"creature.life.arrival",incoming,"Migration")
			break
	if history.is_empty() or clock-last_sample>=3600.0:
		last_sample=clock
		var hungry:=0
		var consumers:=0
		for individual in sim.creatures:
			if proxy_stock(individual.spec).is_empty() and not FoodWeb.producer(individual.spec):
				consumers+=1
				hungry+=int(float(individual.satiety)<20.0)
		history.append({"clock":clock,"population":sim.creatures.size(),"species":counts.size(),"births":sim.life.births,"deaths":sim.life.deaths,"immigrants":immigrants,"nutrients":float(eco.nutrients),"oxygen":float(eco.oxygen),"hungry":hungry,"consumers":consumers})
		if history.size()>168:
			history.pop_front()
# Six-pool reconciliation: removes internal body-to-five and five-to-body
# transfers from external flows. Historical unfunded growth is exposed.
func six_pool_summary(creatures:Array,nutrients:float,waste:float) -> Dictionary:
	var five:=material.summary(creatures,nutrients,stock_total(),waste)
	var body:=body_shadow.summary(structural_total(creatures))
	var unclassified_growth:float=float(body.births)+float(body.growth)-float(body.digestFunding)-float(body.parentTransfer)-float(body.unfundedBirth)
	var unclassified_shrink:float=float(body.shrinkage)-float(body.parentTransfer)-float(body.recycledShrinkage)
	var death_export:float=float(body.deaths)-float(body.predationTransfer)-float(body.carcassTransfer)
	var opening:float=float(five.totalOpening)+float(body.opening)
	var incoming:float=float(five.externalInput)-float(body.predationTransfer)-float(body.carcassTransfer)-float(body.recycledShrinkage)+float(body.founders)+float(body.immigration)+float(body.unfundedBirth)+unclassified_growth
	var outgoing:float=float(five.externalOutput)-float(body.digestFunding)+float(body.removals)+float(body.emigration)+unclassified_shrink+death_export
	var current:float=float(five.totalCurrent)+float(body.current)
	return {"opening":opening,"input":incoming,"output":outgoing,"current":current,"residual":current-(opening+incoming-outgoing),"digestFunding":body.digestFunding,"parentTransfer":body.parentTransfer,"unfundedBirth":body.unfundedBirth,"unclassifiedGrowth":unclassified_growth,"unclassifiedShrinkage":unclassified_shrink,"deathExport":death_export,"transferMismatch":float(five.bodyInput)-float(body.predationTransfer)-float(body.carcassTransfer)-float(body.recycledShrinkage)}
# Strict gate deliberately excludes inferred/unclassified flux from the
# external boundary. The legacy reconciled shadow remains a diagnostic.
func six_pool_gate(creatures:Array,nutrients:float,waste:float) -> Dictionary:
	var five:Dictionary=material.summary(creatures,nutrients,stock_total(),waste)
	var shadow:Dictionary=six_pool_summary(creatures,nutrients,waste)
	var body:Dictionary=body_shadow.summary(structural_total(creatures))
	var input:float=float(shadow.input)-float(shadow.unclassifiedGrowth)
	var unclassified_death:float=float(shadow.deathExport)-float(body.explicitDeathExport)
	var output:float=float(shadow.output)-float(shadow.unclassifiedShrinkage)-unclassified_death
	var residual:float=float(shadow.current)-(float(shadow.opening)+input-output)
	var tolerance:float=maxf(0.005,maxf(absf(input),absf(output))*1e-8)
	var pool_tolerance:float=maxf(0.002,maxf(float(five.digestIn),maxf(float(five.gutIn),float(five.mineralIn)))*1e-8)
	# A busy food/mineral pool cannot widen the tolerance of structural mass.
	var body_in:float=float(body.founders)+float(body.births)+float(body.growth)+float(body.immigration)
	var body_out:float=float(body.shrinkage)+float(body.deaths)+float(body.removals)+float(body.emigration)
	var body_tolerance:float=maxf(0.002,maxf(body_in,body_out)*1e-8)
	var pool_max:=0.0
	var pool_checks:Dictionary={}
	for key in ["digest","gut","mineral"]:
		var delta:=float(five[key+"Current"])-(float(five[key+"Opening"])+float(five[key+"In"])-float(five[key+"Out"]))
		pool_max=maxf(pool_max,absf(delta))
		pool_checks[key]={"residual":delta,"tolerance":maxf(0.002,float(five[key+"In"])*1e-8)}
	var resource:Dictionary=ledger.snapshot()
	var stock_residual:=stock_total()-(float(resource.stockOpening)+float(resource.stockAdded)-float(resource.stockRemoved))
	var waste_residual:=waste-(float(resource.detritusOpening)+float(resource.detritusAdded)-float(resource.detritusScavenged)-float(resource.detritusMineralized)-float(resource.detritusOverflow)-float(resource.get("detritusExported",0.0)))
	var errors:Array=[residual,float(five.residual),float(body.residual),float(shadow.transferMismatch),float(shadow.unclassifiedGrowth),float(shadow.unclassifiedShrinkage),unclassified_death,stock_residual,waste_residual]
	pool_checks["stock"]={"residual":stock_residual,"tolerance":maxf(0.001,float(resource.stockAdded)*1e-8)}
	pool_checks["detritus"]={"residual":waste_residual,"tolerance":maxf(0.001,float(resource.detritusAdded)*1e-8)}
	pool_checks["five"]={"residual":float(five.residual),"tolerance":maxf(0.005,float(five.externalInput)*1e-8)}
	var passed:bool=pool_max<=pool_tolerance and input>=-tolerance and output>=-tolerance and is_finite(body_tolerance)
	for error in [body.residual,shadow.transferMismatch,shadow.unclassifiedGrowth,shadow.unclassifiedShrinkage,unclassified_death]:
		passed=passed and is_finite(float(error)) and absf(float(error))<=body_tolerance
	for row in pool_checks.values():
		passed=passed and is_finite(float(row.residual)) and absf(float(row.residual))<=float(row.tolerance)
	for error in errors:
		passed=passed and is_finite(float(error)) and absf(float(error))<=tolerance
	return {"opening":shadow.opening,"input":input,"output":output,"current":shadow.current,"residual":residual,"tolerance":tolerance,"poolTolerance":pool_tolerance,"bodyTolerance":body_tolerance,"poolMaxResidual":pool_max,"stockResidual":stock_residual,"detritusResidual":waste_residual,"fiveResidual":five.residual,"bodyResidual":body.residual,"transferMismatch":shadow.transferMismatch,"unclassifiedGrowth":shadow.unclassifiedGrowth,"unclassifiedShrinkage":shadow.unclassifiedShrinkage,"unclassifiedDeath":unclassified_death,"explicitDeathExport":body.explicitDeathExport,"poolChecks":pool_checks,"passed":passed,"mode":"parallel_calibration"}
func state() -> Dictionary:
	return {"oxygenFlow":_oxygen_flow.duplicate(true),"bodyShadow":body_shadow.snapshot(),"materialLedger":material.snapshot(),"parasiteStages":{"eggs":parasite_eggs,"larvae":parasite_larvae,"attached":parasite_attached,"cleaned":parasite_cleaned},"resourceLedger":ledger.snapshot(),"stocks":stocks.duplicate(true),"clock":clock,"production":production,"recycling":recycling,"consumed":consumed,"respiration":respiration,"stockImported":stock_imported,"importWindow":import_window,"importUsed":import_used,"fecalMass":fecal_mass,"excretions":excretions,"immigrants":immigrants,"lastMigration":last_migration,"lastSample":last_sample,"history":history.duplicate(true),"extinct":extinct.duplicate(true),"deathCauses":deaths.duplicate(true),"diseaseCases":disease_cases,"hazardKind":hazard_kind,"hazardUntil":hazard_until,"hazardCount":hazard_count}
func restore(d: Dictionary) -> bool:
	if not d.get("stocks") is Dictionary or d.stocks.size() not in [4,6]:
		return false
	var restored_stocks: Dictionary=DEFAULT_STOCKS.duplicate(true)
	for key in STOCK_KEYS:
		var n: Variant=d.stocks.get(key,DEFAULT_STOCKS[key] if key in ["forage","benthos"] else null)
		if not (n is int or n is float) or not is_finite(float(n)) or n<0 or n>LIMIT:
			return false
		restored_stocks[key]=float(n)
	for key in ["production","respiration","recycling","consumed","immigrants","lastMigration","lastSample","clock","diseaseCases"]:
		var n: Variant=d.get(key)
		if not (n is int or n is float) or not is_finite(float(n)) or n<0:
			return false
	if not d.get("history") is Array or d.history.size()>168 or not d.get("extinct") is Dictionary or d.extinct.size()>128 or not d.get("deathCauses") is Dictionary or d.deathCauses.size()>16:
		return false
	var stages:Variant=d.get("parasiteStages",{"eggs":0.0,"larvae":0.0,"attached":0.0,"cleaned":0.0})
	if not stages is Dictionary or stages.size()!=4:
		return false
	for k in ["eggs","larvae","attached","cleaned"]:
		var value:Variant=stages.get(k)
		if not (value is int or value is float) or not is_finite(float(value)) or value<0.0 or (k in ["eggs","larvae"] and value>10.0):
			return false
	parasite_eggs=float(stages.eggs)
	parasite_larvae=float(stages.larvae)
	parasite_attached=float(stages.attached)
	parasite_cleaned=float(stages.cleaned)
	stock_kernel=null
	stocks=restored_stocks
	# Detritus is restored separately; the snapshot coordinator validates both pools.
	ledger.reset(stock_total())
	production=float(d.production)
	respiration=float(d.respiration)
	var imported: Variant=d.get("stockImported",0.0)
	if not (imported is int or imported is float) or not is_finite(float(imported)) or imported<0.0:
		return false
	stock_imported=float(imported)
	var window:Variant=d.get("importWindow",int(float(d.clock)/3600.0))
	var used:Variant=d.get("importUsed",0.0)
	if not (window is int or window is float) or not is_finite(float(window)) or window!=int(window) or window<0 or not (used is int or used is float) or not is_finite(float(used)) or used<0.0 or used>IMPORT_LIMIT:
		return false
	import_window=int(window)
	import_used=float(used)
	for key in ["fecalMass","excretions"]:
		var n: Variant=d.get(key,0)
		if not (n is int or n is float) or not is_finite(float(n)) or n<0:
			return false
	fecal_mass=float(d.get("fecalMass",0))
	excretions=int(d.get("excretions",0))
	recycling=float(d.recycling)
	consumed=float(d.consumed)
	immigrants=int(d.immigrants)
	last_migration=float(d.lastMigration)
	last_sample=float(d.lastSample)
	history=d.history.duplicate(true)
	extinct=d.extinct.duplicate(true)
	deaths=d.deathCauses.duplicate(true)
	clock=float(d.clock)
	disease_cases=int(d.diseaseCases)
	var kind: Variant=d.get("hazardKind","")
	var until: Variant=d.get("hazardUntil",0.0)
	var count: Variant=d.get("hazardCount",0)
	if not kind is String or kind not in ["","algal_bloom","low_oxygen"] or not (until is int or until is float) or not is_finite(float(until)) or until<0 or not (count is int or count is float) or not is_finite(float(count)) or count<0:
		return false
	hazard_kind=kind
	hazard_until=float(until)
	hazard_count=int(count)
	return true

static func individual_stock_options(c:Dictionary) -> Array:
	return StageDiet.stocks(c,stock_options(c.spec))

static func stock_options(spec:Dictionary) -> Array:
	var t:Variant=spec.get("trophic")
	if not FoodWeb.DIET.has(spec.id) and t is Dictionary and t.get("stocks") is Array:
		return t.stocks
	# Known virtual parasite hosts keep their normal food; no shape-based wild prey.
	if spec.id=="tube_worm":
		return []
	if spec.id=="blue_whale":
		return ["krill"]
	if spec.id=="moon_jelly":
		return ["zoo","krill"]
	if BUILTIN_STOCKS.has(spec.id):
		return BUILTIN_STOCKS[spec.id]
	# Old signed packs without trophic declarations: use authored food,
	# not the visual shape. These are bounded game proxies.
	var stocks_out:Array=[]
	for food in spec.get("food",[]):
		var key:String={"flake":"zoo","plankton":"phyto","krill":"krill","shrimp":"benthos","meat":"forage"}.get(food,"")
		if key!="" and not stocks_out.has(key):
			stocks_out.append(key)
	return stocks_out

# Read-only stock overlap/shortage predicate shared by live competition
# and snapshot diagnostics. Same 35-unit shortage scale as recruitment.
func resource_conflict(a:Dictionary,b:Dictionary) -> bool:
	var left:Array=stock_options(a)
	var right:Array=stock_options(b)
	for key in left:
		if right.has(key) and float(stocks.get(key,0.0))<35.0:
			return true
	return false

func supports_recruitment(spec:Dictionary,eco) -> bool:
	if float(eco.oxygen)<45.0 or float(eco.quality)<50.0:
		return false
	if FoodWeb.producer(spec):
		return float(eco.light)>=0.15 and float(eco.nutrients)>=2.0
	var options:=stock_options(spec)
	if options.is_empty():
		return false
	var supply:=0.0
	for key in options:
		supply+=float(stocks.get(key,0.0))
	return supply>=35.0*float(options.size())

# Additional future offspring allowance; never removes existing residents.
# Units are game stock units, not calibrated ecological carrying capacity.
func resource_birth_room(sim,c:Dictionary,room:int) -> int:
	if room<=0 or sim.life.mode!="natural":
		return maxi(0,room)
	if float(sim.ecology.oxygen)<40.0 or float(sim.ecology.quality)<45.0:
		return 0
	if FoodWeb.producer(c.spec):
		return room if float(sim.ecology.light)>=0.15 and float(sim.ecology.nutrients)>=2.0 else 0
	var options:=individual_stock_options(c)
	if options.is_empty():
		return 0
	var supply:=0.0
	for key in options:
		supply+=float(stocks.get(key,0.0))
	var demand:=0.0
	for other in sim.creatures:
		var other_options:=individual_stock_options(other)
		for key in options:
			if other_options.has(key):
				demand+=sqrt(biomass(other))/maxf(1.0,float(other_options.size()))
	# Reserved offspring also compete for shared capacity, but do not debit stock.
	for brood in sim.life.broods:
		var other_options:=stock_options(brood.spec)
		for key in options:
			if other_options.has(key):
				demand+=float(brood.count)/maxf(1.0,float(other_options.size()))
	var surplus:=maxf(0.0,supply-35.0*float(options.size())-minf(80.0,demand))
	var per_child:=maxf(4.0,sqrt(biomass(c))*4.0)
	return mini(room,int(floor(surplus/per_child)))

const RegionBudget=preload("res://core/region_budget.gd")

func regional_birth_room(sim,c:Dictionary,room:int,reservation_credit:int=0,previous:Dictionary={}) -> int:
	if sim.life.mode!="natural":
		return room
	room=resource_birth_room(sim,c,room)
	if sim.scale_region_budget_enabled and room>0:
		room=RegionBudget.room(sim,c,room,previous)
	if room<=0:
		return 0
	var policy:String=sim.habitat_policy
	if policy=="strict" and sim.bootstrap_config.is_empty():
		return room
	if policy=="strict":
		var thermal:=thermal_bounds(c,"strict")
		var assessment:Dictionary=sim.ecology.habitat.local_assessment(c.spec,thermal,float(c.pos.y),sim.ecology.temperature,sim.ecology.salinity,sim.ecology.oxygen,sim.ecology.light)
		if not sim.regional_available(str(c.spec.id)) or not assessment.hard.is_empty() or not assessment.risks.is_empty() or not supports_recruitment(c.spec,sim.ecology):
			return 0
		var config:Dictionary=sim.bootstrap_config.get("config",{})
		var members:Array=FoodWeb.REGIONS.get(config.get("biomeId",""),[])
		if not members.has(c.spec.id) and (FoodWeb.DIET.has(c.spec.id) or not c.spec.has("trophic") or not FoodWeb.region_spec(str(config.get("biomeId","")),c.spec)):
			return 0
		var strict_occupied:int=sim.creatures.size()+sim.life.reserved_count()-reservation_credit
		return 0 if strict_occupied>=95 and int(profile(c)[2])<=2 else room
	# Fantasy admission is not permission to breed outside a viable habitat.
	if not sim.ecology.runtime_region_spec(c.spec) or not sim.ecology.habitat.can_reside(c.spec):
		return 0
	if not FoodWeb.DIET.has(c.spec.id) and (not c.spec.has("trophic") or not sim.custom_habitat_allows(c.spec)):
		return 0
	var bounds:=thermal_bounds(c,policy)
	var local_assessment:Dictionary=sim.ecology.habitat.local_assessment(c.spec,bounds,float(c.pos.y),sim.ecology.temperature,sim.ecology.salinity,sim.ecology.oxygen,sim.ecology.light)
	if not local_assessment.hard.is_empty() or not local_assessment.risks.is_empty() or not supports_recruitment(c.spec,sim.ecology):
		return 0
	# Preserve original strict capacity policy; mixed worlds share existing
	# bounded stock pools and count reservations, without creating extra food.
	var occupied:int=sim.creatures.size()+sim.life.reserved_count()-reservation_credit
	if occupied>=95 and int(profile(c)[2])<=2:
		return 0
	return room

# Explicit stage-compatible pellet proxies. Custom signed food lists remain an upper bound.
static func manual_food(c:Dictionary) -> Array:
	if StageDiet.milk_dependent(c):
		return []
	var foods:Array=c.spec.get("food",[])
	if not FoodWeb.DIET.has(c.spec.id):
		return foods
	if not proxy_stock(c.spec).is_empty() or FoodWeb.producer(c.spec) or FoodWeb.feeding_kind(c.spec)=="unsupported":
		return []
	var options:=individual_stock_options(c)
	var permitted:Array=[]
	for kind in foods:
		if (kind=="flake" and (options.has("phyto") or options.has("zoo") or options.has("seaweed"))) or (kind=="krill" and options.has("krill")) or (kind=="shrimp" and (options.has("benthos") or options.has("krill") or options.has("forage"))) or (kind=="meat" and StageDiet.can_hunt(c)) or (kind=="plankton" and (options.has("phyto") or options.has("zoo") or options.has("krill"))):
			permitted.append(kind)
	return permitted
