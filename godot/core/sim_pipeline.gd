extends RefCounted
## One in-flight simulation task. Main thread exclusively mutates world while idle.
## Only detached, render-specific snapshots cross the task boundary.
var sim
var task_id: int=-1
var published: Dictionary={}
var spare: Dictionary={}
var publish_us:=0
var events: Array[Dictionary]=[]
var omitted_visual_events:=0
var visual_sequence: int=0
var batch_first_sequence: int=0
var completed_steps:=0
var elapsed_us:=0

func start(simulation) -> void:
	sim=simulation
	# Nested WorkerThreadPool waits can starve the pool. One async world task only.
	sim.parallel_neighbors=false
	sim.ocean_event.connect(capture_event)

func capture_event(event: Dictionary) -> void:
	visual_sequence+=1
	if events.is_empty() and omitted_visual_events==0:
		batch_first_sequence=visual_sequence
	if events.size()<128:
		var detached:=event.duplicate(true)
		detached.visualSequence=visual_sequence
		events.append(detached)
	else:
		omitted_visual_events+=1

# Caller may recycle only a snapshot no longer referenced by rendering.
func recycle(old: Dictionary) -> void:
	assert(not busy())
	spare=old

func snapshot(reuse: Dictionary={}) -> Dictionary:
	var creatures: Array[Dictionary]=[]
	if reuse.has("creatures"):
		creatures=reuse.creatures
	var old_size:=creatures.size()
	creatures.resize(sim.creatures.size())
	for i in range(sim.creatures.size()):
		var c: Dictionary=sim.creatures[i]
		var d: Dictionary=creatures[i] if i<old_size else {"spec":{},"genome":{}}
		d.uuid=c.uuid
		d.pos=c.pos
		d.dir=c.dir
		d.phase=c.phase
		d.age_seconds=c.age_seconds
		d.action=c.action
		d.brooding=c.brooding
		d.spec.shape=c.spec.shape
		d.spec.id=c.spec.id
		d.spec.visualShape=c.spec.get("visualShape","")
		var appearance: Dictionary=c.spec.get("appearance",{})
		# Reuse only an already-detached equal value from the spare buffer.
		if not d.spec.has("appearance") or d.spec.appearance!=appearance:
			d.spec.appearance=appearance.duplicate(true)
		d.sex=c.sex
		d.spec.color=c.spec.color
		d.spec.scale=c.spec.scale
		d.genome.hue=c.genome.hue
		d.genome.size=c.genome.size
		creatures[i]=d
	reuse.merge({"creatures":creatures,"foods":sim.foods.duplicate(true),"consumed":sim.consumed,"visible":sim.visible_count(),
		"life":{"clock":sim.life.clock,"breeding_enabled":sim.life.breeding_enabled,"pairs":sim.life.pairs.duplicate(true),"broods":sim.life.broods.duplicate(true),"mode":sim.life.mode,"time_scale":sim.life.time_scale,"births":sim.life.births,"deaths":sim.life.deaths,"mutations":sim.life.mutations},
		"ecology":{"regional_environment":sim.ecology.habitat.summary(),"predation_enabled":sim.ecology.predation_enabled,"balance_flags":sim.ecology.balance.flags(),"combat":{"intensity":sim.ecology.combat.intensity,"strikes":sim.ecology.combat.strikes,"defenses":sim.ecology.combat.defenses,"interventions":sim.ecology.combat.interventions},"territory_enabled":sim.ecology.territory_enabled,"detritus":sim.ecology.detritus.duplicate(true),"oxygen":sim.ecology.oxygen,"quality":sim.ecology.quality,"nutrients":sim.ecology.nutrients,"captures":sim.ecology.captures,"relation_count":sim.ecology.social.relations.size(),"territory":{"sites":sim.ecology.territory.sites.duplicate(true),"contests":sim.ecology.territory.contests.duplicate(true),"clashes":sim.ecology.territory.clashes}},
		"extended_backend":sim.extended_backend,"native_backend":sim.native_backend,"snapshot_us":sim.snapshot_us,"food_index_us":sim.food_index_us,"behavior_us":sim.behavior_us,"integration_us":sim.integration_us,"native_us":sim.native_us,"native_batch_calls":sim.native_batch_calls,"native_scalar_calls":sim.native_scalar_calls,"indexed_neighbors_used":sim.indexed_neighbors_used,"exact_neighbors_used":sim.exact_neighbors_used,"indexed_neighbors_enabled":sim.native_motion.indexed_enabled,"tick_us":sim.tick_us,"movement_us":sim.movement_us,"ecology_us":sim.ecology_us,"life_us":sim.life_us,"parallel_neighbors":false,"decision_interval":sim.decision_interval,"food_query_us":sim.food_query_us,"pursuit_us":sim.pursuit_us,"neighbor_solver":{"worker_us":sim.neighbor_solver.worker_us,"evaluated":sim.neighbor_solver.evaluated}},true)
	return reuse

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
	var snapshot_started:=Time.get_ticks_usec()
	published=snapshot(spare)
	spare={}
	publish_us=Time.get_ticks_usec()-snapshot_started
	elapsed_us=Time.get_ticks_usec()-began

func take(block: bool=false) -> Dictionary:
	if not busy() or (not block and not WorkerThreadPool.is_task_completed(task_id)):
		return {}
	WorkerThreadPool.wait_for_task_completion(task_id)
	task_id=-1
	var result: Dictionary={"snapshot":published,"steps":completed_steps,"elapsed_us":elapsed_us,"events":events,"omittedVisualEvents":omitted_visual_events,"firstVisualSequence":batch_first_sequence,"lastVisualSequence":visual_sequence,"publish_us":publish_us}
	published={}
	events=[]
	omitted_visual_events=0
	batch_first_sequence=0
	return result

func close() -> void:
	take(true)
	if sim!=null and sim.ocean_event.is_connected(capture_event):
		sim.ocean_event.disconnect(capture_event)
