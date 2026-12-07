extends RefCounted
## Optional GDExtension. No descriptor is installed until a matching binary is built.
const Capacity=preload("res://core/capacity_contract.gd")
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

func bind_runtime_limit(limit: int) -> bool:
	# The native kernel starts with the process environment default.  A world
	# snapshot may carry a different, validated SCALE profile, so bind the
	# effective runtime ceiling before any native admission or restore call.
	if limit not in [100,220,320,520,1000]:
		return false
	if active():
		# An older API-3 binary cannot prove a non-default world profile.  It is
		# safe only when its launch environment already selects this exact tier.
		if not kernel.has_method("scale_bind_runtime_limit"):
			return limit==Capacity.runtime_limit()
		return bool(kernel.scale_bind_runtime_limit(limit))
	return true

func extended() -> bool:
	return active() and kernel.api_version()>=2 and OS.get_environment("NEONOCEAN_NATIVE_EXTENDED")!="0"
