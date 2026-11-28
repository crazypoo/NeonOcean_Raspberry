extends RefCounted
## One in-flight simulation task. Main thread exclusively mutates world while idle.
## Only detached, render-specific snapshots cross the task boundary.
var sim
var task_id: int=-1
var published: Dictionary={}
var events: Array[Dictionary]=[]
var completed_steps:=0
var elapsed_us:=0

func start(simulation) -> void:
	sim=simulation
	# Nested WorkerThreadPool waits can starve the pool. One async world task only.
	sim.parallel_neighbors=false
	sim.ocean_event.connect(capture_event)

func capture_event(event: Dictionary) -> void:
	if events.size()<128:
		events.append(event.duplicate(true))

func snapshot() -> Dictionary:
	var creatures: Array[Dictionary]=[]
	for c in sim.creatures:
		creatures.append({"uuid":c.uuid,"pos":c.pos,"dir":c.dir,"phase":c.phase,"age_seconds":c.age_seconds,"spec":{"shape":c.spec.shape,"color":c.spec.color,"scale":c.spec.scale},"genome":{"hue":c.genome.hue,"size":c.genome.size}})
	return {"creatures":creatures,"foods":sim.foods.duplicate(true),"consumed":sim.consumed,"visible":sim.visible_count(),
		"life":{"broods":sim.life.broods.duplicate(true),"mode":sim.life.mode,"time_scale":sim.life.time_scale,"births":sim.life.births,"deaths":sim.life.deaths,"mutations":sim.life.mutations},
		"ecology":{"detritus":sim.ecology.detritus.duplicate(true),"oxygen":sim.ecology.oxygen,"quality":sim.ecology.quality,"nutrients":sim.ecology.nutrients,"captures":sim.ecology.captures,"relation_count":sim.ecology.social.relations.size(),"territory":{"sites":sim.ecology.territory.sites.duplicate(true),"contests":sim.ecology.territory.contests.duplicate(true),"clashes":sim.ecology.territory.clashes}},
		"native_backend":sim.native_backend,"snapshot_us":sim.snapshot_us,"food_index_us":sim.food_index_us,"behavior_us":sim.behavior_us,"integration_us":sim.integration_us,"native_us":sim.native_us,"tick_us":sim.tick_us,"movement_us":sim.movement_us,"ecology_us":sim.ecology_us,"life_us":sim.life_us,"parallel_neighbors":false,"decision_interval":sim.decision_interval,"food_query_us":sim.food_query_us,"pursuit_us":sim.pursuit_us,"neighbor_solver":{"worker_us":sim.neighbor_solver.worker_us,"evaluated":sim.neighbor_solver.evaluated}}

func busy() -> bool:
	return task_id>=0

func dispatch(steps: int,budget_us: int) -> void:
	assert(not busy())
	task_id=WorkerThreadPool.add_task(run.bind(clampi(steps,1,2),budget_us),true,"NeonOcean world tick")

func run(steps: int,budget_us: int) -> void:
	var began:=Time.get_ticks_usec()
	completed_steps=0
	for i in range(steps):
		sim.tick()
		completed_steps+=1
		if Time.get_ticks_usec()-began>=budget_us:
			break
	published=snapshot()
	elapsed_us=Time.get_ticks_usec()-began

func take(block: bool=false) -> Dictionary:
	if not busy() or (not block and not WorkerThreadPool.is_task_completed(task_id)):
		return {}
	WorkerThreadPool.wait_for_task_completion(task_id)
	task_id=-1
	var result: Dictionary={"snapshot":published,"steps":completed_steps,"elapsed_us":elapsed_us,"events":events}
	events=[]
	return result

func close() -> void:
	take(true)
	if sim!=null and sim.ocean_event.is_connected(capture_event):
		sim.ocean_event.disconnect(capture_event)
