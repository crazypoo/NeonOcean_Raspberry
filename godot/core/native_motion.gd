extends RefCounted
## Optional GDExtension. No descriptor is installed until a matching binary is built.
const SHAPES=["fish","shark","orca","whale","dolphin","seal","squid","shrimp","jelly","clownfish","seahorse","octopus","krill","crab","hermit","turtle","coral","anemone","starfish","snail","seaweed","phyto","zoo","humpback","pilot","sperm"]
var kernel
var backend: String="gdscript"
func start() -> void:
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
			# Experimental broad phase; keep existing default until real A/B evidence.
			if kernel.has_method("set_indexed_neighbors"):
				kernel.set_indexed_neighbors(OS.get_environment("NEONOCEAN_NATIVE_INDEXED")=="1")
func active() -> bool:
	return kernel!=null

func extended() -> bool:
	return active() and kernel.api_version()>=2 and OS.get_environment("NEONOCEAN_NATIVE_EXTENDED")!="0"
