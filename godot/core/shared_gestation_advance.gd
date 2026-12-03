extends SceneTree
## Detached, bounded actual simulation continuation. No WorldStore access.
const Sim=preload("res://core/ocean_simulation.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Scenes=preload("res://core/scene_engine.gd")

func native_ready(sim) -> bool:
	var kernel=sim.native_motion.kernel
	return not sim.lifecycle_fault and sim.native_motion.active() and sim.native_backend!="gdscript" and kernel!=null and sim.vitals_kernel==kernel and sim.graph_kernel==kernel and sim.ecology.balance.material.native_kernel==kernel and sim.graph_consistent()

func held_brood(sim,child:String) -> Dictionary:
	for row in sim.life._broods:
		if row.get("sharedGestation",{}).get("childUUID")==child:
			return row
	return {}

func advance(input:Dictionary) -> Dictionary:
	var ticks:Variant=input.get("ticks")
	if not (ticks is int or ticks is float) or not is_finite(float(ticks)) or ticks!=int(ticks) or ticks<30 or ticks>300 or not input.get("childUUID") is String:
		return {}
	var sim=Sim.new()
	var diagnostic:Dictionary={}
	if not sim.setup(733,false) or not Snapshot.restore(sim,input.data,diagnostic) or not native_ready(sim):
		push_error("shared gestation progress opening restore "+str(diagnostic))
		return {}
	var child:String=input.childUUID
	var held:Dictionary=held_brood(sim,child)
	if held.is_empty() or sim.life._lineage.has(child) or sim.life.mode!="natural":
		return {}
	var opening:float=sim.elapsed
	for i in range(int(ticks)):
		sim.tick()
		if sim.lifecycle_fault:
			return {}
	if not native_ready(sim) or absf(sim.elapsed-opening-float(ticks)*Sim.STEP)>0.000001:
		push_error("shared gestation progress clock or authority")
		return {}
	held=held_brood(sim,child)
	if not held.is_empty() and float(held.remaining_biological)==0.0:
		# No accelerated or invented time: delivery only after actual ticks.
		sim.life.deliver_shared_gestation(sim,held)
	if not native_ready(sim):
		return {}
	var data:Dictionary=Snapshot.capture(sim,Scenes.new())
	if data.is_empty() or not data.balance.sixPoolGate.passed:
		return {}
	return data

func _initialize() -> void:
	var root:=OS.get_environment("NEONOCEAN_SHARED_GESTATION_DIR")
	if root.is_empty() or OS.get_environment("NEONOCEAN_SHARED_GESTATION_BIRTH")!="1":
		quit(1)
		return
	var input:Variant=JSON.parse_string(FileAccess.get_file_as_string(root.path_join("input.json")))
	if not input is Dictionary or not input.get("data") is Dictionary:
		quit(1)
		return
	var result:=advance(input)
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
