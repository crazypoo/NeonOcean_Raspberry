extends SceneTree
const Sim = preload("res://core/ocean_simulation.gd")
const Scene = preload("res://core/scene_engine.gd")
const Column = preload("res://core/water_column.gd")
var failures: int = 0

func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)

func _initialize() -> void:
	OS.set_environment("NEONOCEAN_NATIVE","0")
	OS.unset_environment("NEONOCEAN_MICRO_REFERENCE")
	OS.unset_environment("NEONOCEAN_MICRO")
	OS.set_environment("NEONOCEAN_ASYNC_SIM","0")
	OS.set_environment("NEONOCEAN_BACKGROUND_EXPERIMENT","0")
	var column = Column.new()
	column.configure([{"id":"surface","minDepth":0.0,"maxDepth":200.0},{"id":"twilight","minDepth":200.0,"maxDepth":1000.0},{"id":"deep","minDepth":1000.0,"maxDepth":2000.0}],12.0)
	var initial: float = column.total()
	var before: Array[Dictionary] = column.rows.duplicate(true)
	var down: Dictionary = column.reference_advect(20.0,1.0)
	check(bool(down.ok) and absf(column.total()-initial)<0.000001 and float(column.rows[0].nutrients)<float(before[0].nutrients),"closed downward flux")
	var up: Dictionary = column.reference_advect(-20.0,1.0)
	check(bool(up.ok) and absf(column.total()-initial)<0.000001,"closed upward flux")
	for i in range(1000):
		column.reference_advect(20.0 if i%2==0 else -20.0,0.1)
	check(absf(column.total()-initial)<0.000001,"1000 flux conservation")
	var unchanged: Array[Dictionary] = column.rows.duplicate(true)
	check(not bool(column.reference_advect(20.0,-1.0).ok) and column.rows==unchanged,"invalid flux leaves owner unchanged")
	var sim = Sim.new()
	check(sim.setup(42),"reference setup")
	var scenes = Scene.new()
	scenes.start(sim)
	check(sim.micro_runtime.enabled,"default reference activation")
	sim.tick()
	var stats: Dictionary = sim.micro_runtime.stats()
	check(bool(stats.frameValid) and int(stats.fields)<=int(stats.fieldLimit),"bounded live tick field")
	check(int(stats.perception.used)<=int(stats.perception.limit),"bounded live tick perception")
	OS.set_environment("NEONOCEAN_MICRO","0")
	sim.micro_runtime.configure(scenes)
	check(not sim.micro_runtime.enabled,"explicit diagnostic opt-out")
	if failures==0:
		print("MICRO reference integration: PASS")
	quit(0 if failures==0 else 1)
