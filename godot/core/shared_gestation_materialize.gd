extends SceneTree
## Isolated native graph materialization only. Never opens a world database.
const Sim=preload("res://core/ocean_simulation.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Scenes=preload("res://core/scene_engine.gd")

func native_ready(sim) -> bool:
	var kernel=sim.native_motion.kernel
	return sim.native_motion.active() and sim.native_backend!="gdscript" and kernel!=null and sim.vitals_kernel==kernel and sim.graph_kernel==kernel and sim.ecology.balance.material.native_kernel==kernel and sim.graph_consistent()

func materialize(input:Dictionary) -> Dictionary:
	var sim=Sim.new()
	if not sim.setup(731,false) or not Snapshot.restore(sim,input.data) or not native_ready(sim):
		return {}
	var row:Dictionary=Snapshot.decode(input.brood)
	if not sim.life.stage_shared_gestation(sim,row):
		return {}
	if sim.life.stage_shared_gestation(sim,row) or not native_ready(sim):
		return {}
	var scenes=Scenes.new()
	var captured:Dictionary=Snapshot.capture(sim,scenes)
	if captured.is_empty() or not captured.balance.sixPoolGate.passed:
		return {}
	var restored=Sim.new()
	if not restored.setup(732,false) or not Snapshot.restore(restored,captured.duplicate(true)) or not native_ready(restored):
		return {}
	var recaptured:Dictionary=Snapshot.capture(restored,scenes)
	if recaptured.is_empty() or not recaptured.balance.sixPoolGate.passed:
		return {}
	return recaptured

func _initialize() -> void:
	var root:=OS.get_environment("NEONOCEAN_SHARED_GESTATION_DIR")
	if root.is_empty():
		quit(1)
		return
	var input:Variant=JSON.parse_string(FileAccess.get_file_as_string(root.path_join("input.json")))
	if not input is Dictionary or not input.get("data") is Dictionary or not input.get("brood") is Dictionary:
		quit(1)
		return
	var result:=materialize(input)
	if result.is_empty():
		quit(1)
		return
	var file:=FileAccess.open(root.path_join("result.json"),FileAccess.WRITE)
	if file==null:
		quit(1)
		return
	file.store_string(JSON.stringify(result,"",true,true))
	file.close()
	quit(0)
