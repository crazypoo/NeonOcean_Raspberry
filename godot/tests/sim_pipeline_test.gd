extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Pipeline=preload("res://core/sim_pipeline.gd")
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(12)
	var pipeline=Pipeline.new()
	pipeline.start(sim)
	var first: Dictionary=pipeline.snapshot()
	if sim.native_motion.active() and sim.native_motion.kernel.has_method("entity_publish") and OS.get_environment("NEONOCEAN_NATIVE_LIFE")!="0":
		if first.entityPublication.added.size()!=sim.creatures.size():
			push_error("native initial entity publication")
			quit(1)
			return
		# Exercise membership publication with a reversible fixture removal.
		# This is not a death transaction and does not modify the lineage.
		var removed:Dictionary=sim.creatures.pop_back()
		sim.remove_native_vitals(str(removed.uuid))
		var reduced:Dictionary=pipeline.snapshot()
		if reduced.entityPublication.removed!=[removed.uuid]:
			push_error("native entity removal delta")
			quit(1)
			return
		sim.creatures.append(removed)
		sim.add_native_vitals(removed)
		var restored:Dictionary=pipeline.snapshot()
		if restored.entityPublication.added!=[removed.uuid] or restored.creatures[-1].health!=removed.health:
			push_error("native entity addition delta")
			quit(1)
			return
	var pos: Vector2=first.creatures[0].pos
	var displayed: Dictionary=pipeline.snapshot()
	for i in range(60):
		pipeline.dispatch(2,1000000)
		var result: Dictionary=pipeline.take(true)
		if result.is_empty() or result.steps!=2 or result.snapshot.creatures.size()!=sim.creatures.size():
			push_error("async world handoff failed")
			quit(1)
			return
		if first.creatures[0].pos!=pos:
			push_error("snapshot mutated")
			quit(1)
			return
		var old:=displayed
		displayed=result.snapshot
		pipeline.recycle(old)
		sim.drop_food(640,1)
	pipeline.close()
	if absf(sim.elapsed-4.0)>0.001:
		push_error("async tick accounting")
		quit(1)
		return
	print("async simulation snapshot handoff: PASS")
	quit()
