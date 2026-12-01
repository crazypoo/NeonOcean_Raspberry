extends RefCounted
## Read the atomically published, validated registry, never the ZIP or executable code.
const MAX_REGISTRY := 524288
const SHAPES := ["fish","shark","orca","whale","dolphin","seal","squid","shrimp","jelly","clownfish","seahorse","octopus","krill","crab","hermit","turtle","coral","anemone","starfish","snail","seaweed","phyto","zoo","humpback","pilot","sperm"]
const BUILTINS := ["neon_fish","shark","orca","blue_whale","dolphin","seal","squid","shrimp","jellyfish","clownfish","seahorse","octopus","krill","crab","hermit_crab","sea_turtle","coral","sea_anemone","starfish","sea_snail","seaweed","phytoplankton","zooplankton","humpback_whale","pilot_whale","sperm_whale","giant_pacific_octopus","hawaiian_monk_seal","pacific_bluefin_tuna","japanese_spider_crab","atlantic_cod","atlantic_herring","north_atlantic_right_whale","atlantic_goliath_grouper","queen_conch","indian_ocean_humpback_dolphin","seychelles_anemonefish","seagrass","beluga","bowhead_whale","greenland_shark","arctic_cod","ringed_seal","ice_algae","leopard_seal","antarctic_silverfish","antarctic_krill","giant_squid","cold_water_coral","kelp","sea_otter","wolf_eel","american_lobster","dugong","west_indian_ocean_coelacanth","reef_manta_ray","whale_shark","narwhal","walrus","emperor_penguin","adelie_penguin","crabeater_seal","deep_sea_anglerfish","deep_sea_brittle_star","sea_cucumber","sea_urchin","garibaldi","california_sheephead","pacific_halibut","chum_salmon","pacific_sardine","black_rockfish","california_sea_lion","pacific_white_sided_dolphin","crown_of_thorns","giant_clam","atlantic_mackerel","haddock","european_hake","atlantic_bluefin_tuna","harbor_porpoise","gray_seal","queen_angelfish","stoplight_parrotfish","caribbean_spiny_lobster","atlantic_sea_scallop","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","giant_trevally","indian_mackerel","longnose_butterflyfish","indian_ocean_bottlenose","tiger_shark","giant_tiger_prawn","shorthorn_sculpin","arctic_char","capelin","northern_shrimp","bearded_seal","harp_seal","hooded_seal","arctic_copepod","weddell_seal","southern_elephant_seal","chinstrap_penguin","gentoo_penguin","antarctic_toothfish","mackerel_icefish","crystal_krill","antarctic_squid","green_sea_turtle","hawksbill_turtle","oceanic_manta","moon_jelly","common_octopus","tube_worm","marine_diatoms","marine_dinoflagellates"]
var sim
var path: String = ""
var timer: float = 0.0
var revision: int = -1

func start(simulation: RefCounted,ota_root:Variant=null) -> void:
	sim = simulation
	var root:=OS.get_environment("NEONOCEAN_OTA_ROOT") if ota_root==null else str(ota_root)
	if not root.is_empty():
		path = root.path_join("registry.json")
		refresh()

func poll(delta: float) -> void:
	if path.is_empty():
		return
	timer += delta
	if timer >= 1.0:
		timer = 0.0
		refresh()

func refresh() -> void:
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null or file.get_length() > MAX_REGISTRY:
		return
	var raw = JSON.parse_string(file.get_as_text())
	if not raw is Dictionary or raw.get("schemaVersion") != 1:
		return
	if raw.get("revision", -1) == revision:
		return
	if not raw.get("species") is Dictionary:
		return
	var active: Dictionary = {}
	var entries: Dictionary = raw.species
	if entries.size() > 64:
		return
	for sid in entries:
		var item = entries[sid]
		if BUILTINS.has(sid):
			continue # Earlier custom ID is shadowed by the new bundled species.
		if not item is Dictionary:
			return
		if item.get("active") == null:
			continue
		var versions = item.get("versions")
		if not versions is Dictionary or not versions.has(item.active):
			return
		var record = versions[item.active]
		if not record is Dictionary:
			return
		var spec = record.get("spec")
		if not spec is Dictionary or spec.get("id") != sid or not SHAPES.has(spec.get("shape")):
			return
		for field in ["scale", "speed", "count", "min_y", "max_y"]:
			if not (spec.get(field) is float or spec.get(field) is int):
				return
		if not spec.get("food") is Array or not spec.get("color") is String:
			return
		var pinned:Dictionary=spec.duplicate(true)
		pinned.resourceVersion=str(item.active)
		active[sid] = pinned
	sim.apply_installed_species(active)
	revision = int(raw.get("revision", -1))
	print("NeonOcean resource registry applied revision ", revision, "; active OTA species ", active.size())
