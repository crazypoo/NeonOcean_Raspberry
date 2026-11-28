extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Pipeline=preload("res://core/sim_pipeline.gd")
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(12)
	var pipeline=Pipeline.new()
	pipeline.start(sim)
	var first: Dictionary=pipeline.snapshot()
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
