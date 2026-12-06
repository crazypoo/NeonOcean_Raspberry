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
var entity_kernel=null
var entity_revision:int=-1
var entity_dirty_mode:=false
var entity_delta_mode:=false
var entity_cursor:=PackedInt64Array([-1,-1,-1])
var entity_rows:Dictionary={}
var entity_ids:=PackedStringArray()
var entity_input:=PackedFloat64Array()
var entity_ages:=PackedFloat64Array()
var entity_changes:Dictionary={}
var journal_kernel=null
var journal_generation:int=0
var region_cursor:int=-1
var region_epoch:int=-1
var region_sample_tick:int=-1
var region_sample_epoch:int=-1
var region_status_cache:Dictionary={}
var omitted_priority_events:=0
const VISUAL_LIMIT:=128

static func priority_event(event:Dictionary) -> bool:
	var kind:String=str(event.get("type",""))
	return kind.begins_with("creature.life.") or kind in ["creature.eco.capture","creature.eco.injury","creature.eco.strike","creature.eco.defense","creature.surface","creature.territory.clash","creature.territory.takeover"]

func start(simulation) -> void:
	sim=simulation
	# Nested WorkerThreadPool waits can starve the pool. One async world task only.
	sim.parallel_neighbors=false
	sim.ocean_event.connect(capture_event)

func capture_event(event: Dictionary) -> void:
	visual_sequence+=1
	if events.is_empty() and omitted_visual_events==0:
		batch_first_sequence=visual_sequence
	if events.size()>=VISUAL_LIMIT:
		omitted_visual_events+=1
		if not priority_event(event):
			return
		var replace_index:=-1
		for i in range(events.size()):
			if not priority_event(events[i]):
				replace_index=i
				break
		if replace_index<0:
			# This is presentation overflow ONLY; life history was already
			# committed by the simulation. Never defer a biological event.
			omitted_priority_events+=1
			return
		events.remove_at(replace_index)
	var detached:=event.duplicate(true)
	detached.visualSequence=visual_sequence
	events.append(detached)

# Caller may recycle only a snapshot no longer referenced by rendering.
func recycle(old: Dictionary) -> void:
	assert(not busy())
	spare=old

# The native publication stores numerical state and emits revisioned
# changes. The consumer keeps only detached UUID rows and never mutates sim.
# Structural lifecycle events remain in the authoritative life event history.
# Unified non-destructive numeric/age reader. The only retained numerical
# map is the existing detached render cache.
func publish_native_delta(kernel) -> bool:
	if entity_kernel!=kernel or not entity_delta_mode:
		entity_kernel=kernel
		entity_delta_mode=true
		entity_cursor=PackedInt64Array([-1,-1,-1])
		entity_rows.clear()
	var delta:Dictionary=sim.native_world_delta(entity_cursor)
	if delta.is_empty() or not apply_native_delta(delta):
		entity_cursor=PackedInt64Array([-1,-1,-1])
		entity_rows.clear()
		return false
	return true

func apply_native_delta(delta:Dictionary) -> bool:
	var next:PackedInt64Array=delta.get("cursor",PackedInt64Array())
	if next.size()!=3:
		return false
	var vital:Dictionary=delta.vitals
	var age:Dictionary=delta.ages
	var changed:PackedStringArray=vital.changed
	var removed:PackedStringArray=vital.removed
	var masks:PackedInt32Array=vital.masks
	var rows:PackedFloat64Array=vital.rows
	if rows.size()!=changed.size()*8 or masks.size()!=changed.size():
		return false
	var age_ids:PackedStringArray=age.ids
	var age_values:PackedFloat64Array=age.rows
	var age_masks:PackedInt32Array=age.masks
	if age_values.size()!=age_ids.size()*4 or age_masks.size()!=age_ids.size():
		return false
	var expected:Dictionary={}
	for c in sim.creatures:
		expected[str(c.uuid)]=true
	var added:Array=[]
	if vital.reset:
		entity_rows.clear()
	for uid in removed:
		entity_rows.erase(uid)
	var seen:Dictionary={}
	for i in range(changed.size()):
		var uid:String=changed[i]
		if not expected.has(uid) or seen.has(uid):
			return false
		seen[uid]=true
		var row:=rows.slice(i*8,(i+1)*8)
		if not entity_rows.has(uid):
			added.append(uid)
		else:
			var old:PackedFloat64Array=entity_rows[uid]
			if old.size()==10:
				row.append(old[8])
				row.append(old[9])
		entity_rows[uid]=row
	if entity_rows.size()!=expected.size():
		return false
	for uid in expected:
		if not entity_rows.has(uid):
			return false
	var age_valid:bool=age.ready and sim.life.native_age_revision==next[2]
	if age.reset or not age_valid:
		for uid in entity_rows:
			var row:PackedFloat64Array=entity_rows[uid]
			if row.size()>8:
				entity_rows[uid]=row.slice(0,8)
	if age_valid:
		for i in range(age_ids.size()):
			var uid:String=age_ids[i]
			if entity_rows.has(uid):
				var row:PackedFloat64Array=entity_rows[uid]
				row.resize(10)
				row[8]=age_values[i*4]
				row[9]=age_values[i*4+1]
				entity_rows[uid]=row
	entity_cursor=next
	entity_changes={"revision":next[1],"reset":bool(vital.reset),"added":added,"removed":Array(removed),"changed":Array(changed),"fieldMasks":Array(masks),"ageChanged":Array(age_ids),"ageMasks":Array(age_masks)}
	return true

func publish_entities() -> bool:
	entity_changes={}
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")=="0" or not sim.native_motion.active():
		return false
	var kernel=sim.native_motion.kernel
	if sim.resident_motion_enabled and sim.vitals_kernel==kernel and kernel.has_method("world_delta"):
		return publish_native_delta(kernel)
	if entity_delta_mode:
		entity_delta_mode=false
		entity_revision=-1
		entity_rows.clear()
	if not kernel.has_method("entity_publish") or not kernel.has_method("entity_reset"):
		return false
	var use_dirty:bool=sim.resident_motion_enabled and sim.vitals_kernel==kernel and kernel.has_method("vital_dirty_collect") and kernel.has_method("vital_dirty_reset")
	if entity_kernel!=kernel or entity_revision<0 or entity_dirty_mode!=use_dirty:
		entity_kernel=kernel
		entity_dirty_mode=use_dirty
		entity_revision=kernel.vital_dirty_reset() if use_dirty else kernel.entity_reset()
		entity_rows.clear()
	entity_ids.resize(sim.creatures.size())
	var delta:Dictionary={}
	if use_dirty:
		for i in range(sim.creatures.size()):
			entity_ids[i]=str(sim.creatures[i].uuid)
		delta=kernel.vital_dirty_collect(entity_revision)
		if delta.is_empty():
			# Invalidate and request a full native baseline next fence. Never
			# apply a legacy revision to the dirty consumer.
			entity_revision=-1
			entity_rows.clear()
			return false
	elif sim.resident_motion_enabled and sim.vitals_kernel==kernel and kernel.has_method("entity_publish_residents"):
		entity_ages.resize(sim.creatures.size()*2)
		for i in range(sim.creatures.size()):
			var c:Dictionary=sim.creatures[i]
			entity_ids[i]=str(c.uuid)
			entity_ages[i*2]=float(c.age_seconds)
			entity_ages[i*2+1]=float(c.get("companion_seconds",0.0))
		delta=kernel.entity_publish_residents(entity_revision,entity_ids,entity_ages)
	if delta.is_empty():
		# Legacy or detached owner: only this path marshals all script fields.
		entity_input.resize(sim.creatures.size()*10)
		for i in range(sim.creatures.size()):
			var c:Dictionary=sim.creatures[i]
			entity_ids[i]=str(c.uuid)
			var k:=i*10
			entity_input[k]=c.pos.x
			entity_input[k+1]=c.pos.y
			entity_input[k+2]=c.vel.x
			entity_input[k+3]=c.vel.y
			entity_input[k+4]=float(c.health)
			entity_input[k+5]=float(c.energy)
			entity_input[k+6]=float(c.stress)
			entity_input[k+7]=float(c.satiety)
			entity_input[k+8]=float(c.age_seconds)
			entity_input[k+9]=float(c.get("companion_seconds",0.0))
		delta=kernel.entity_publish(entity_revision,entity_ids,entity_input)
	if not consume_entity_delta(delta):
		# Recover a failed consumer with a new full baseline next publication.
		entity_revision=-1
		entity_rows.clear()
		return false
	return true

func consume_entity_delta(delta:Dictionary) -> bool:
	var next:int=int(delta.get("revision",-1))
	if int(delta.get("base",-2))!=entity_revision or next<=entity_revision:
		return false
	var changed:PackedStringArray=delta.get("changed",PackedStringArray())
	var added:PackedStringArray=delta.get("added",PackedStringArray())
	var removed:PackedStringArray=delta.get("removed",PackedStringArray())
	var rows:PackedFloat64Array=delta.get("rows",PackedFloat64Array())
	var width:int=8 if entity_dirty_mode else 10
	var masks:PackedInt32Array=delta.get("masks",PackedInt32Array())
	if rows.size()!=changed.size()*width or (entity_dirty_mode and masks.size()!=changed.size()):
		return false
	# Validate membership and unique changes before applying anything.
	var expected:Dictionary={}
	for uid in entity_ids:
		if expected.has(uid):
			return false
		expected[uid]=true
	var new_ids:Dictionary={}
	for uid in added:
		if new_ids.has(uid) or entity_rows.has(uid) or not expected.has(uid):
			return false
		new_ids[uid]=true
	var gone:Dictionary={}
	for uid in removed:
		if gone.has(uid) or not entity_rows.has(uid) or expected.has(uid):
			return false
		gone[uid]=true
	var seen:Dictionary={}
	for uid in changed:
		if seen.has(uid) or not expected.has(uid) or (not entity_rows.has(uid) and not new_ids.has(uid)):
			return false
		seen[uid]=true
	for uid in expected:
		if not entity_rows.has(uid) and not (new_ids.has(uid) and seen.has(uid)):
			return false
	for uid in entity_rows:
		if not expected.has(uid) and not gone.has(uid):
			return false
	for value in rows:
		if not is_finite(value):
			return false
	for uid in removed:
		entity_rows.erase(uid)
	for i in range(changed.size()):
		entity_rows[changed[i]]=rows.slice(i*width,(i+1)*width)
	entity_revision=next
	entity_changes={"revision":next,"added":Array(added),"removed":Array(removed),"changed":Array(changed),"fieldMasks":Array(masks)}
	return true

func snapshot(reuse: Dictionary={}) -> Dictionary:
	var native_publication:=publish_entities()
	var kernel=sim.ecology.environment_kernel
	if kernel!=journal_kernel:
		journal_kernel=kernel
		journal_generation+=1
	var journal:=PackedInt64Array()
	if kernel!=null and kernel.has_method("world_changes"):
		var cursor:int=int(reuse.get("worldRevision",-1)) if int(reuse.get("worldJournalGeneration",-1))==journal_generation else -1
		journal=sim.native_world_changes(cursor)
	var oxygen:float=sim.ecology.oxygen
	var quality:float=sim.ecology.quality
	if journal.size()>=6:
		if (journal[1]&3)==0 and reuse.has("ecology") and reuse.ecology.has("oxygen") and reuse.ecology.has("quality"):
			oxygen=float(reuse.ecology.oxygen)
			quality=float(reuse.ecology.quality)
		else:
			var environment:PackedFloat64Array=sim.ecology.environment_checkpoint()
			oxygen=environment[0]
			quality=environment[1]
	reuse["worldRevision"]=journal[0] if journal.size()>=6 else -1
	reuse["worldJournalGeneration"]=journal_generation
	reuse["worldFieldMasks"]=Array(journal.slice(1)) if journal.size()>=6 else []
	# Consume the derived crossing history with its own cursor, not the
	# recycled render buffer's revision (buffers alternate).
	var migration:Dictionary=sim.region_index.migration_batch(region_cursor,region_epoch)
	region_cursor=int(migration.revision)
	region_epoch=int(migration.epoch)
	reuse["regionMigration"]=migration
	# Diagnostics do not need to re-scan resource mass every render publish.
	# Refresh once per 30 fixed ticks or on region epoch replacement.
	if region_status_cache.is_empty() or region_sample_epoch!=region_epoch or sim.decision_tick<region_sample_tick or sim.decision_tick-region_sample_tick>=30:
		region_status_cache=sim.region_status()
		region_sample_epoch=region_epoch
		region_sample_tick=sim.decision_tick
	reuse["regionStatus"]=region_status_cache.duplicate(true)
	reuse["regionStatus"]["sampleTick"]=region_sample_tick
	# Count identity categories on the exact render publication, independent
	# of the throttled regional ecology report.
	reuse["populationCounts"]=sim.Capacity.population_counts(sim.creatures,sim.Ecology.Balance.PROXY_STOCKS)
	reuse["cognitionObjects"]=sim.micro_runtime.objects.projection()
	var creatures: Array[Dictionary]=[]
	if reuse.has("creatures"):
		creatures=reuse.creatures
	var old_size:=creatures.size()
	creatures.resize(sim.creatures.size())
	for i in range(sim.creatures.size()):
		var c: Dictionary=sim.creatures[i]
		var d: Dictionary=creatures[i] if i<old_size else {"spec":{},"genome":{}}
		d.uuid=c.uuid
		var row:PackedFloat64Array=entity_rows.get(str(c.uuid),PackedFloat64Array()) if native_publication else PackedFloat64Array()
		d.pos=Vector2(row[0],row[1]) if row.size()>=8 else c.pos
		d.dir=c.dir
		d.phase=c.phase
		d.age_seconds=row[8] if row.size()==10 else c.age_seconds
		# These values share the same detached revision as position and age.
		d.vel=Vector2(row[2],row[3]) if row.size()>=8 else c.vel
		d.health=row[4] if row.size()>=8 else c.health
		d.energy=row[5] if row.size()>=8 else c.energy
		d.stress=row[6] if row.size()>=8 else c.stress
		d.satiety=row[7] if row.size()>=8 else c.satiety
		d.companion_seconds=row[9] if row.size()==10 else c.get("companion_seconds",0.0)
		d.action=c.action
		d.brooding=c.brooding
		d.protected=bool(c.get("protected",false))
		d.favorite=bool(c.get("favorite",false))
		d.companion_name=str(c.get("companion_name",""))
		d.partner_uuid=str(c.get("partner_uuid",""))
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
		d.spec.school=bool(c.spec.get("school",false))
		d.genome.hue=c.genome.hue
		d.genome.size=c.genome.size
		creatures[i]=d
	reuse.merge({"entityPublication":entity_changes.duplicate(true),"creatures":creatures,"foods":sim.foods.duplicate(true),"consumed":sim.consumed,"visible":sim.visible_count(),
		"life":{"clock":sim.life.clock,"breeding_enabled":sim.life.breeding_enabled,"pairs":sim.life.pairs.duplicate(true),"broods":sim.life.broods.duplicate(true),"mode":sim.life.mode,"time_scale":sim.life.time_scale,"births":sim.life.births,"deaths":sim.life.deaths,"mutations":sim.life.mutations},
		"ecology":{"regional_environment":sim.ecology.habitat.summary(),"predation_enabled":sim.ecology.predation_enabled,"balance_flags":sim.ecology.balance.flags(),"combat":{"intensity":sim.ecology.combat.intensity,"strikes":sim.ecology.combat.strikes,"defenses":sim.ecology.combat.defenses,"interventions":sim.ecology.combat.interventions},"territory_enabled":sim.ecology.territory_enabled,"detritus":sim.ecology.detritus.duplicate(true),"oxygen":oxygen,"quality":quality,"nutrients":sim.ecology.nutrients,"captures":sim.ecology.captures,"relation_count":sim.ecology.social.relations.size(),"territory":{"sites":sim.ecology.territory.sites.duplicate(true),"contests":sim.ecology.territory.contests.duplicate(true),"clashes":sim.ecology.territory.clashes}},
		"scienceRules":sim.science_rules.summary(),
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
	var result: Dictionary={"snapshot":published,"steps":completed_steps,"elapsed_us":elapsed_us,"events":events,"omittedVisualEvents":omitted_visual_events,"omittedPriorityEvents":omitted_priority_events,"firstVisualSequence":batch_first_sequence,"lastVisualSequence":visual_sequence,"publish_us":publish_us}
	published={}
	events=[]
	omitted_visual_events=0
	omitted_priority_events=0
	batch_first_sequence=0
	return result

func close() -> void:
	take(true)
	if sim!=null and sim.ocean_event.is_connected(capture_event):
		sim.ocean_event.disconnect(capture_event)
