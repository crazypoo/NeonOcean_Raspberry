extends RefCounted
## Read the atomically published, validated registry, never the ZIP or executable code.
const MAX_REGISTRY := 524288
const SHAPES := ["fish","shark","orca","whale","dolphin","seal","squid","shrimp","jelly","clownfish","seahorse","octopus","krill","crab","hermit","turtle","coral","anemone","starfish","snail","seaweed","phyto","zoo","humpback","pilot","sperm"]
const BUILTINS := ["neon_fish","shark","orca","blue_whale","dolphin","seal","squid","shrimp","jellyfish","clownfish","seahorse","octopus","krill","crab","hermit_crab","sea_turtle","coral","sea_anemone","starfish","sea_snail","seaweed","phytoplankton","zooplankton","humpback_whale","pilot_whale","sperm_whale","giant_pacific_octopus","hawaiian_monk_seal","pacific_bluefin_tuna","japanese_spider_crab","atlantic_cod","atlantic_herring","north_atlantic_right_whale","atlantic_goliath_grouper","queen_conch","indian_ocean_humpback_dolphin","seychelles_anemonefish","seagrass","beluga","bowhead_whale","greenland_shark","arctic_cod","ringed_seal","ice_algae","leopard_seal","antarctic_silverfish","antarctic_krill","giant_squid","cold_water_coral","kelp"]
var sim
var path: String = ""
var timer: float = 0.0
var revision: int = -1

func start(simulation: RefCounted) -> void:
	sim = simulation
	var root := OS.get_environment("NEONOCEAN_OTA_ROOT")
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
		active[sid] = spec
	sim.apply_installed_species(active)
	revision = int(raw.get("revision", -1))
	print("NeonOcean resource registry applied revision ", revision, "; active OTA species ", active.size())
