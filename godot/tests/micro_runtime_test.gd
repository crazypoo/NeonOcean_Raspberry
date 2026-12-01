extends SceneTree
const Sim = preload("res://core/ocean_simulation.gd")
const Scene = preload("res://core/scene_engine.gd")
var failures: int = 0

func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)

func _initialize() -> void:
	OS.set_environment("NEONOCEAN_NATIVE","0")
	OS.set_environment("NEONOCEAN_MICRO_REFERENCE","1")
	OS.set_environment("NEONOCEAN_ASYNC_SIM","0")
	OS.set_environment("NEONOCEAN_BACKGROUND_EXPERIMENT","0")
	var sim = Sim.new()
	check(sim.setup(42),"reference setup")
	var scenes = Scene.new()
	scenes.start(sim)
	check(sim.micro_runtime.enabled,"explicit reference activation")
	sim.tick()
	var stats: Dictionary = sim.micro_runtime.stats()
	check(bool(stats.frameValid) and int(stats.fields)<=int(stats.fieldLimit),"bounded live tick field")
	check(int(stats.perception.used)<=int(stats.perception.limit),"bounded live tick perception")
	OS.set_environment("NEONOCEAN_MICRO_REFERENCE","0")
	sim.micro_runtime.configure(scenes)
	check(not sim.micro_runtime.enabled,"default closed")
	if failures==0:
		print("MICRO reference integration: PASS")
	quit(0 if failures==0 else 1)
