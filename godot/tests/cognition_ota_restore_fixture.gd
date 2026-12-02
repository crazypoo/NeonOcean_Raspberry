extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")

func _initialize() -> void:
	var args:PackedStringArray=OS.get_cmdline_user_args()
	if args.size()!=1:
		quit(1)
		return
	OS.set_environment("NEONOCEAN_ORCA_FOUNDER_MODEL","north_pacific_resident")
	var sim=Sim.new()
	if not sim.setup(42):
		quit(1)
		return
	var scenes=Scenes.new()
	scenes.start(sim)
	var recorded:bool=false
	for c in sim.creatures:
		if c.spec.id=="orca":
			recorded=sim.cognition.record(c,"food",c.pos,sim.cognition.clock_for(sim),sim.decision_tick)
			break
	if not recorded:
		push_error("OTA fixture missing orca experience")
		quit(1)
		return
	var file:=FileAccess.open(args[0],FileAccess.WRITE)
	if file==null:
		quit(1)
		return
	file.store_string(JSON.stringify(Snapshot.capture(sim,scenes),"",true,true))
	var error:int=file.get_error()
	file.close()
	quit(0 if error==OK else 1)
