extends RefCounted
## Optional GDExtension. No descriptor is installed until a matching binary is built.
const SHAPES=["fish","shark","orca","whale","dolphin","seal","squid","shrimp","jelly","clownfish","seahorse","octopus","krill","crab","hermit","turtle","coral","anemone","starfish","snail","seaweed","phyto","zoo"]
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
		if candidate!=null and candidate.api_version()==1:
			kernel=candidate
			backend=kernel.backend()
func active() -> bool:
	return kernel!=null
