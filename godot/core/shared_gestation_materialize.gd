extends SceneTree
## Isolated native graph materialization only. Never opens a world database.
const Sim=preload("res://core/ocean_simulation.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Genetics=preload("res://core/evolution_model.gd")

func native_ready(sim) -> bool:
	var kernel=sim.native_motion.kernel
	return sim.native_motion.active() and sim.native_backend!="gdscript" and kernel!=null and sim.vitals_kernel==kernel and sim.graph_kernel==kernel and sim.ecology.balance.material.native_kernel==kernel and sim.graph_consistent()

func materialize(input:Dictionary) -> Dictionary:
	var sim=Sim.new()
	var diagnostic:Dictionary={}
	if not sim.setup(731,false) or not Snapshot.restore(sim,input.data,diagnostic) or not native_ready(sim):
		push_error("shared gestation opening restore: "+str(diagnostic))
		return {}
	var row:Dictionary=Snapshot.decode(input.brood)
	if not Genetics.restore_exact(row,"genome_a") or not Genetics.restore_exact(row,"genome_b") or not row.get("sharedGestation") is Dictionary or not Genetics.restore_exact(row.sharedGestation,"genome"):
		push_error("shared gestation exact parent genome")
		return {}
	if not sim.life.stage_shared_gestation(sim,row):
		push_error("shared gestation native reservation rejected")
		return {}
	if sim.life.stage_shared_gestation(sim,row) or not native_ready(sim):
		push_error("shared gestation duplicate reservation or graph authority")
		return {}
	var scenes=Scenes.new()
	var captured:Dictionary=Snapshot.capture(sim,scenes)
	if captured.is_empty() or not captured.balance.sixPoolGate.passed:
		push_error("shared gestation captured ledger")
		return {}
	var restored=Sim.new()
	if not restored.setup(732,false) or not Snapshot.restore(restored,captured.duplicate(true),diagnostic) or not native_ready(restored):
		push_error("shared gestation restored graph: "+str(diagnostic))
		return {}
	var recaptured:Dictionary=Snapshot.capture(restored,scenes)
	if recaptured.is_empty() or not recaptured.balance.sixPoolGate.passed:
		push_error("shared gestation recaptured ledger")
		return {}
	if input.get("deliver",false)==true:
		# The production materializer never sets deliver. This detached path
		# only accepts a mature reservation; it cannot shorten gestation.
		var held:Dictionary={}
		for brood in restored.life._broods:
			if brood.get("sharedGestation",{}).get("childUUID")==row.sharedGestation.childUUID:
				held=brood
				break
		if held.is_empty() or float(held.remaining_biological)!=0.0:
			push_error("shared gestation delivery not mature")
			return {}
		var child:Dictionary=restored.life.deliver_shared_gestation(restored,held)
		if child.is_empty() or child.uuid!=row.sharedGestation.childUUID or not restored.life.deliver_shared_gestation(restored,held).is_empty() or not native_ready(restored):
			push_error("shared gestation delivery or duplicate protection")
			return {}
		recaptured=Snapshot.capture(restored,scenes)
		if recaptured.is_empty() or not recaptured.balance.sixPoolGate.passed:
			push_error("shared gestation delivered ledger")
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
