extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Persist=preload("res://core/persistence.gd")
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(7)
	var scenes=Scenes.new()
	scenes.start(sim)
	var p=Persist.new()
	if not p.start(sim,scenes) or not p.enabled or not p.save():
		push_error("async start failed")
		quit(1)
		return
	var uid: String=sim.creatures[0].uuid
	sim.creatures[0].health=67.25
	p.save()
	p.reap(true)
	if p.save_errors!=0 or p.last_saved<=0.0:
		push_error("worker commit failed")
		quit(1)
		return
	if not p.flush():
		push_error("flush failed")
		quit(1)
		return
	var next=Sim.new()
	next.setup(8)
	var next_scene=Scenes.new()
	next_scene.start(next)
	var restored=Persist.new()
	if not restored.start(next,next_scene) or next.creatures[0].uuid!=uid or next.creatures[0].health!=67.25:
		push_error("latest async snapshot not restored")
		quit(1)
		return
	print("async worker and final flush: PASS")
	quit(0)
