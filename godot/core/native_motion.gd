extends RefCounted
## Optional GDExtension. No descriptor is installed until a matching binary is built.
const SHAPES=["fish","shark","orca","whale","dolphin","seal","squid","shrimp","jelly","clownfish","seahorse","octopus","krill","crab","hermit","turtle","coral","anemone","starfish","snail","seaweed","phyto","zoo","humpback","pilot","sperm"]
var kernel
var backend: String="gdscript"
var indexed_requested:=OS.get_environment("NEONOCEAN_NATIVE_INDEXED")!="0"
var indexed_enabled:=false
func start() -> void:
	kernel=null
	backend="gdscript"
	indexed_requested=OS.get_environment("NEONOCEAN_NATIVE_INDEXED")!="0"
	indexed_enabled=false
	if OS.get_environment("NEONOCEAN_NATIVE")=="0":
		return
	var path: String="res://native/neon_motion.gdextension"
	if not ClassDB.class_exists("NeonMotionKernel") and FileAccess.file_exists(path):
		GDExtensionManager.load_extension(path)
	if ClassDB.class_exists("NeonMotionKernel"):
		var candidate=ClassDB.instantiate("NeonMotionKernel")
		if candidate!=null and candidate.api_version() == 3:
			kernel=candidate
			backend=kernel.backend()
			if kernel.has_method("set_shared_motion_profiles"):
				kernel.set_shared_motion_profiles(OS.get_environment("NEONOCEAN_BACKGROUND_EXPERIMENT")=="1")
			# Default-on, with explicit opt-out and compatibility for older API 3 binaries.
			if kernel.has_method("set_indexed_neighbors"):
				kernel.set_indexed_neighbors(indexed_requested)
				indexed_enabled=indexed_requested
func exact_neighbors() -> bool:
	return active() and indexed_enabled and kernel.has_method("neighbor_exact_batch") and OS.get_environment("NEONOCEAN_NATIVE_EXACT")!="0"

func active() -> bool:
	return kernel!=null

func extended() -> bool:
	return active() and kernel.api_version()>=2 and OS.get_environment("NEONOCEAN_NATIVE_EXTENDED")!="0"
