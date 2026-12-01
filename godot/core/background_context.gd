extends RefCounted
## Independent full ecology context; no viewport, radio or global env edits.
const Sim=preload("res://core/ocean_simulation.gd")
const Scene=preload("res://core/scene_engine.gd")
const Persistence=preload("res://core/persistence.gd")
const Catalog=preload("res://core/resource_catalog.gd")
var world_id:String
var role:String="background"
var sim=Sim.new()
var scenes=Scene.new()
var store=Persistence.new()
var catalog=Catalog.new()
var completed:int=0
var debt:float=0.0
var paused_seconds:float=0.0
var cpu_us:int=0
var status:String="unavailable"
var reason:String="not_started"
var durable:bool=false

func open(id:String,seed:int,roots:Dictionary={},restore:bool=false) -> bool:
	world_id=id
	if not sim.setup(seed,not restore):
		reason="catalog_invalid"
		return false
	scenes.start(sim,{"scene":roots.get("scene",""),"ecology":roots.get("ecology",""),"ota":roots.get("ota","")})
	catalog.start(sim,str(roots.get("ota","")))
	if restore:
		var root:=str(roots.get("world",""))
		if root.is_empty() or not FileAccess.file_exists(root.path_join("world.sqlite3")) or not store.start(sim,scenes,root,false) or not store.restored or not sim.world_ready:
			reason="snapshot_unavailable"
			return false
	status="ready"
	reason=""
	return true

func accrue(seconds:float,eligible:bool) -> void:
	if not is_finite(seconds) or seconds<0.0:
		return
	if status!="ready" or not eligible:
		paused_seconds+=seconds
	else:
		debt+=seconds

func advance_one() -> bool:
	if status!="ready" or debt+0.00000001<Sim.STEP:
		return false
	var before:float=sim.elapsed
	var started:=Time.get_ticks_usec()
	sim.tick(Sim.STEP)
	cpu_us+=Time.get_ticks_usec()-started
	if sim.lifecycle_fault or sim.elapsed<=before or not sim.graph_consistent():
		status="unavailable"
		reason="ecology_fault"
		return false
	completed+=1
	debt=maxf(0.0,debt-Sim.STEP)
	return true

func flush() -> bool:
	if status=="unavailable":
		return false
	if not store.enabled:
		return true # fixture only; not a durable acknowledgement
	durable=store.flush()
	if not durable:
		status="unavailable"
		reason="save_failed"
	return durable

func summary() -> Dictionary:
	return {"id":world_id,"role":role,"state":status,"reason":reason,"completedTicks":completed,"debtSeconds":debt,"pausedSeconds":paused_seconds,"cpuUs":cpu_us,"lifeClock":sim.life.clock,"elapsed":sim.elapsed,"population":sim.creatures.size(),"saveErrors":store.save_errors,"savedAt":store.last_saved,"durable":durable,"backend":sim.native_backend}
