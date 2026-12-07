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
var maintenance_seconds:float=0.0
var ecology_root:String=""
var uncertain:bool=false
var saved_tick:int=-1
var retirement_pending:bool=false
var retirement_head:int=0
var retirement_started_us:int=-1

func open(id:String,seed:int,roots:Dictionary={},restore:bool=false) -> bool:
	world_id=id
	ecology_root=str(roots.get("ecology",""))
	if not sim.setup(seed,not restore):
		reason="catalog_invalid"
		return false
	scenes.start(sim,{"scene":roots.get("scene",""),"ecology":roots.get("ecology",""),"ota":roots.get("ota","")})
	catalog.start(sim,str(roots.get("ota","")))
	if restore:
		var root:=str(roots.get("world",""))
		if root.is_empty() or not FileAccess.file_exists(root.path_join("world.sqlite3")) or not store.start(sim,scenes,root,false,false,true) or not store.restored or not sim.world_ready:
			reason="snapshot_unavailable"
			return false
	if restore:
		sim.apply_installed_species({})
		catalog.revision=-1
		catalog.refresh()
	apply_ecology_policy()
	# Applies only to a background context, never the foreground renderer.
	if OS.get_environment("NEONOCEAN_BACKGROUND_STEERING_EXPERIMENT")!="0":
		sim.configure_background_steering(4)
	status="ready"
	reason=""
	return true

func accrue(seconds:float,eligible:bool) -> void:
	if not is_finite(seconds) or seconds<0.0:
		return
	if status!="ready" or not eligible:
		paused_seconds+=seconds
	else:
		var next:float=debt+seconds
		debt=minf(next,2.0)
		paused_seconds+=maxf(0.0,next-debt)

func advance_one() -> bool:
	if status!="ready" or debt+0.00000001<Sim.STEP:
		return false
	var before:float=sim.elapsed
	var started:=Time.get_ticks_usec()
	sim.tick(Sim.STEP)
	cpu_us+=Time.get_ticks_usec()-started
	if sim.lifecycle_fault or sim.elapsed<=before or not sim.graph_consistent():
		status="unavailable"
		uncertain=true
		reason="ecology_fault"
		return false
	completed+=1
	durable=false
	debt=maxf(0.0,debt-Sim.STEP)
	return true

func flush() -> bool:
	if status=="unavailable" or uncertain:
		store.reap(true)
		return false
	if not store.enabled:
		return true # fixture only; not a durable acknowledgement
	var errors:int=store.save_errors
	store.reap(true)
	if store.failed or store.save_errors>errors:
		uncertain=true
		status="unavailable"
		reason="save_failed"
		return false
	if durable and saved_tick==completed:
		return true
	durable=store.flush()
	if durable:
		saved_tick=completed
	if not durable:
		status="unavailable"
		reason="save_failed"
	return durable

func apply_ecology_policy() -> void:
	if ecology_root.is_empty():
		return
	var combat:=scenes.read_json(ecology_root.path_join("combat.json"),2048)
	if int(combat.get("intensity",-1)) in [0,1,2,3]:
		sim.ecology.combat.intensity=int(combat.intensity)
	var d:=scenes.read_json(ecology_root.path_join("ecology.json"),2048)
	if int(d.get("activity",-1)) in [0,1,2] and int(d.get("breeding",-1)) in [0,1,2] and int(d.get("competition",-1)) in [0,1,2]:
		sim.life.apply_policy(int(d.activity),int(d.breeding),int(d.competition))

# Only the owner thread captures state. SQLite writes run in the existing
# detached worker; never join a live worker on the render frame.
func request_retirement(now:int=-1) -> void:
	if status=="unavailable":
		return
	if not retirement_pending:
		retirement_started_us=Time.get_ticks_usec() if now<0 else now
		paused_seconds+=debt
		debt=0.0
	retirement_pending=true
	status="limited"
	reason="saving"

func poll_retirement(allow_capture:bool) -> bool:
	if not retirement_pending or status=="unavailable":
		return false
	var errors:int=store.save_errors
	store.reap()
	if store.failed or store.save_errors>errors:
		status="unavailable"
		reason="save_failed"
		uncertain=true
		return false
	if store.worker!=null:
		return false
	if retirement_head>0:
		if store.fenced_head<=retirement_head:
			status="unavailable"
			reason="save_failed"
			uncertain=true
			return false
		durable=true
		saved_tick=completed
		return true
	if not store.enabled:
		return true # isolated fixture only
	if not allow_capture:
		return false
	retirement_head=store.fenced_head
	if retirement_head<=0 or not store.save() or store.worker==null:
		status="unavailable"
		reason="save_failed"
		uncertain=true
	return false

func retire_failed() -> bool:
	# Failed state may have an in-flight detached snapshot. Join only when
	# completed, never save uncertain live data or block the foreground.
	if status!="unavailable":
		return false
	if store.worker!=null and store.worker.is_alive():
		return false
	store.reap()
	return true

func maintain(seconds:float,allow_write:bool=true) -> void:
	if not store.enabled or status=="unavailable":
		return
	var errors:int=store.save_errors
	store.reap()
	if store.failed or store.save_errors>errors:
		status="unavailable"
		reason="save_failed"
		uncertain=true
		return
	maintenance_seconds=minf(60.0,maintenance_seconds+seconds)
	if maintenance_seconds>=1.0 and allow_write and status=="ready":
		var elapsed:=maintenance_seconds
		maintenance_seconds=0.0
		durable=false # scene/policy refresh may change durable world data
		apply_ecology_policy()
		catalog.poll(elapsed)
		scenes.poll(elapsed)
		store.poll(elapsed)
		if store.failed or store.save_errors>errors:
			status="unavailable"
			reason="save_failed"
			uncertain=true

func summary() -> Dictionary:
	return {"id":world_id,"role":role,"state":status,"reason":reason,"completedTicks":completed,"debtSeconds":debt,"pausedSeconds":paused_seconds,"cpuUs":cpu_us,"lifeClock":sim.life.clock,"elapsed":sim.elapsed,"population":sim.creatures.size(),"saveErrors":store.save_errors,"savedAt":store.last_saved,"durable":durable,"snapshotId":store.fenced_head,"retiring":retirement_pending and not durable and status!="unavailable","steeringExperiment":sim.background_steering_interval>0,"steeringAudit":sim.background_steering_audit.duplicate(true),"backend":sim.native_backend}
