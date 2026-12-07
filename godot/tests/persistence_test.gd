extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
class FaultPersistence extends "res://core/persistence.gd":
	var allow_write:=false
	var staged:Dictionary={}
	func write_snapshot(data:Dictionary,initial:bool=false) -> Dictionary:
		staged=data.duplicate(true)
		return {"ok":allow_write,"ms":0,"at":1.0,"archived":[]}
var failures:=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)
# Godot JSON numbers decode as float. Compare exact integer slot values
# and UUID sets, rejecting fractional/nonfinite/duplicate/out-of-range slots.
# A different slot layout is still a regression, not an accepted fallback.
func same_native_layout(actual:Variant,expected:Variant,limit:int) -> bool:
	if not actual is Dictionary or not expected is Dictionary or actual.size()!=expected.size():
		return false
	var seen:Dictionary={}
	for uid in expected:
		if not actual.has(uid):
			return false
		var a:Variant=actual[uid]
		var b:Variant=expected[uid]
		for value in [a,b]:
			if not (value is int or value is float) or not is_finite(float(value)) or float(value)<0.0 or float(value)>=float(limit) or float(value)!=float(int(value)):
				return false
		if int(a)!=int(b) or seen.has(int(a)):
			return false
		seen[int(a)]=true
	return true

func _initialize() -> void:
	check(same_native_layout({"a":1},{"a":1.0},100) and not same_native_layout({"a":2},{"a":1.0},100) and not same_native_layout({"a":1},{"a":1.1},100) and not same_native_layout({"a":1,"b":1},{"a":1,"b":1},100),"exact numeric layout comparison")
	var a=Sim.new()
	a.setup(88)
	var scenes=Scenes.new()
	scenes.start(a)
	var parent: Dictionary=a.creatures[0]
	var mate: Dictionary=a.creatures[1]
	var child: Dictionary=a.spawn_child(parent.spec,parent.pos,[parent.uuid,mate.uuid],parent.genome,1)
	parent.health=72.5
	parent.protected=true
	a.life.clock=87.0
	a.life.time_scale=30
	a.life.tick(a,0.5)
	parent.sex="female"
	mate.sex="male"
	a.life.update_lineage_field(str(parent.uuid),"sex","female")
	a.life.update_lineage_field(str(mate.uuid),"sex","male")
	a.life.start_brood(a,parent,mate,2)
	a.ecology.oxygen=61.5
	a.ecology.territory.set_owner(a.ecology.territory._sites[0],str(parent.uuid))
	a.ecology.social.observe(parent,mate,"rival",10.0,mate.uuid)
	a.drop_food(500,3)
	a.ecology.add_waste(Vector2(550,640),2.0)
	var uid: String=parent.uuid
	var child_uid: String=child.uuid
	var encoded:=JSON.stringify(Snapshot.capture(a,scenes),"",true,true)
	var raw: Dictionary=JSON.parse_string(encoded)
	check(raw.world.visuals.size()==a.creatures.size(),"visual metadata coverage")
	var visual:Dictionary=raw.world.visuals[uid]
	check(visual.color=="#"+Sim.Life.color_for(parent).to_html(false),"renderer color parity")
	check(absf(float(visual.growth)-Sim.Life.size_factor(parent))<0.00001,"renderer growth parity")
	var b=Sim.new()
	b.setup(99)
	check(Snapshot.restore(b,raw),"restore snapshot")
	if raw.life.has("nativeAgeLayout"):
		var rebuilt: Dictionary=Snapshot.capture(b,scenes)
		check(same_native_layout(rebuilt.life.get("nativeAgeLayout",{}),raw.life.nativeAgeLayout,b.runtime_capacity_limit),"native UUID slot layout JSON round trip "+str({"opening":raw.life.nativeAgeLayout,"restored":rebuilt.life.get("nativeAgeLayout",{})}))
		var broken_layout: Dictionary=raw.duplicate(true)
		for layout_uid in broken_layout.life.nativeAgeLayout:
			broken_layout.life.nativeAgeLayout[layout_uid]=-1
		var fresh_native=Sim.new()
		fresh_native.setup(111)
		check(Snapshot.restore(fresh_native,broken_layout),"invalid optional native layout falls back to canonical state")
		check(fresh_native.creatures[0].uuid==parent.uuid and float(fresh_native.creatures[0].age_seconds)==float(parent.age_seconds),"native layout never changes canonical age")
		var fresh_capture: Dictionary=Snapshot.capture(fresh_native,scenes)
		for slot in fresh_capture.life.get("nativeAgeLayout",{}).values():
			check(int(slot)>=0,"native recovery rebuilds valid slots")
	check(b.life.event_sequence==a.life.event_sequence,"persisted event sequence")
	var invalid_events: Dictionary=raw.duplicate(true)
	invalid_events.life.event_sequence=-1
	check(not Snapshot.restore(b,invalid_events),"reject invalid event sequence")
	var legacy_events: Dictionary=raw.duplicate(true)
	legacy_events.life.erase("event_sequence")
	for event in legacy_events.life.events:
		event.erase("sequence")
	var legacy_event_sim=Sim.new()
	legacy_event_sim.setup(99)
	check(Snapshot.restore(legacy_event_sim,legacy_events),"restore legacy unsequenced event history")
	# Derived structural indexes must agree with actual individual masses.
	var before_body_restore:String=JSON.stringify(Snapshot.capture(b,scenes),"",true,true)
	for defect in ["mass","identity","total","missing_ledger","missing_individual_mass"]:
		var invalid_body:Dictionary=raw.duplicate(true)
		if defect=="mass":
			invalid_body.balance.bodyShadowMasses[uid]=float(invalid_body.balance.bodyShadowMasses[uid])+1.0
		elif defect=="identity":
			invalid_body.balance.bodyShadowMasses.erase(uid)
		elif defect=="total":
			invalid_body.balance.bodyShadowCurrent=float(invalid_body.balance.bodyShadowCurrent)+1.0
		elif defect=="missing_individual_mass":
			for individual in invalid_body.world.creatures:
				if individual.uuid==uid:
					individual.erase("structural_mass")
					break
		else:
			invalid_body.balance.erase("bodyShadow")
		check(not Snapshot.restore(b,invalid_body),"reject structural index "+defect)
		check(JSON.stringify(Snapshot.capture(b,scenes),"",true,true)==before_body_restore,"atomic structural rejection "+defect)
	var legacy_body:Dictionary=raw.duplicate(true)
	for key in ["bodyShadow","bodyShadowMasses","bodyShadowCurrent","sixPoolShadow","sixPoolGate"]:
		legacy_body.balance.erase(key)
	for individual in legacy_body.world.creatures:
		individual.erase("structural_mass")
	var legacy_sim=Sim.new()
	legacy_sim.setup(101)
	check(Snapshot.restore(legacy_sim,legacy_body),"legacy structural opening restore")
	for individual in legacy_sim.creatures:
		check(individual.has("structural_mass"),"legacy structural mass frozen")
	check(is_equal_approx(float(legacy_sim.ecology.balance.body_shadow.values.opening),legacy_sim.ecology.Balance.structural_total(legacy_sim.creatures)),"legacy opening from measured mass")
	check(b.creatures.size()==a.creatures.size() and b.creatures[0].uuid==uid,"stable individual identities")
	check(b.creatures[0].pos==parent.pos and b.creatures[0].health==72.5 and b.creatures[0].protected,"position and condition")
	check(b.life.lineage[uid].children.has(child_uid) and b.life.broods.size()==1 and b.life.reserved_count()==2,"lineage and brood reservation")
	check(b.life.broods[0].pos==a.life.broods[0].pos and b.life.clock==87.0,"brood position and clock")
	check(b.ecology.territory.sites[0].owner==uid and b.ecology.social.relations.size()==1,"territory and social memory")
	check(b.ecology.oxygen==61.5 and b.ecology.detritus.size()==1 and b.foods.size()==3,"water and particles")
	check(a.rng.state==b.rng.state and a.life.rng.state==b.life.rng.state,"lossless RNG state")
	check(b.life.time_scale==30 and b.life.accumulator==0.5 and b.life.age_credit==15.0,"partial age interval restored")
	check(Snapshot.compensate(b,3600.0,false)==0,"offline opt-in")
	var clock: float=b.life.clock
	var age_before: float=b.creatures[0].age_seconds
	var health_before: float=b.creatures[0].health
	var population_before: int=b.creatures.size()
	check(Snapshot.compensate(b,3600.0,true)==300 and b.life.clock==clock,"bounded offline age, live clock frozen")
	check(b.creatures[0].age_seconds>age_before and b.creatures[0].health==health_before and b.creatures.size()==population_before and b.life.broods.size()==1,"offline never simulates death, births or metabolism")
	var old_snapshot: Dictionary=raw.duplicate(true)
	old_snapshot.lifeProfileVersion=2
	var old_whale: Dictionary={}
	for c in old_snapshot.world.creatures:
		if c.spec.id=="blue_whale":
			old_whale=c
			break
	check(not old_whale.is_empty(),"legacy whale fixture")
	if not old_whale.is_empty():
		old_whale.age_seconds=172800.0
		old_whale.stage="adult"
		var migrated=Sim.new()
		migrated.setup(10)
		check(Snapshot.restore(migrated,old_snapshot),"v2 migration")
		for c in migrated.creatures:
			if c.uuid==old_whale.uuid:
				check(c.age_seconds>31557600.0 and c.stage=="adult" and c.health==old_whale.health,"real age migration preserves identity and health")
		var once: Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(migrated,scenes),"",true,true))
		# v3 already migrated four whale IDs; do not age-map them again.
		var v3: Dictionary=once.duplicate(true)
		v3.lifeProfileVersion=3
		var from_v3=Sim.new()
		from_v3.setup(13)
		check(Snapshot.restore(from_v3,v3),"v3 to v4 restore")
		for i in range(migrated.creatures.size()):
			if migrated.creatures[i].spec.id in ["blue_whale","humpback_whale","orca","sperm_whale"]:
				check(from_v3.creatures[i].age_seconds==once.world.creatures[i].age_seconds,"v3 whale ages unchanged")
		var twice=Sim.new()
		twice.setup(11)
		check(Snapshot.restore(twice,once),"v3 restore")
		for i in range(migrated.creatures.size()):
			# Compare the decoded persisted value exactly, and independently
			# bound the JSON round-trip error to a millisecond.
			check(twice.creatures[i].age_seconds==once.world.creatures[i].age_seconds,"no repeated migration")
			check(absf(float(once.world.creatures[i].age_seconds)-float(migrated.creatures[i].age_seconds))<0.001,"age JSON precision")
	b.tick()
	var bad: Dictionary=raw.duplicate(true)
	bad.world.erase("creatures")
	check(not Snapshot.restore(b,bad),"reject malformed snapshot")
	# Admin population changes survive snapshot restore, without natural death or scene refill.
	var p=Sim.new()
	p.setup(7)
	var ps=Scenes.new()
	ps.start(p)
	var base_count:int=p.creatures.size()
	var add_cmd:Dictionary={"op":"population_add","speciesId":"sea_turtle","count":1,"revision":0,"request":"00000000-0000-4000-8000-000000000001"}
	var added:Dictionary=p.population_mutate(add_cmd)
	check(added.get("ok",false) and p.creatures.size()==base_count+1,"population add")
	var added_uid:String=added.affected[0]
	check(p.population_mutate(add_cmd)==added and p.creatures.size()==base_count+1,"idempotent add")
	var stale:Dictionary=add_cmd.duplicate()
	stale.request="00000000-0000-4000-8000-000000000002"
	check(not p.population_mutate(stale).ok,"stale revision rejected")
	var remove_cmd:Dictionary={"op":"population_remove","speciesId":"sea_turtle","uuid":added_uid,"revision":1,"request":"00000000-0000-4000-8000-000000000003"}
	check(p.population_mutate(remove_cmd).ok and p.creatures.size()==base_count and p.life.deaths==0,"manual removal separate from death")
	check(p.life.lineage[added_uid].has("removed_at"),"manual removal lineage marker")
	var restored=Sim.new()
	restored.setup(8)
	var saved:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(p,ps)))
	check(Snapshot.restore(restored,saved),"population snapshot restored")
	check(restored.population_revision==2 and restored.population_managed.has("sea_turtle"),"population metadata persists")
	var replay:Dictionary=restored.population_mutate(add_cmd)
	check(replay==added and restored.creatures.size()==base_count,"durable duplicate receipt")
	var wire_replay:Dictionary=JSON.parse_string(JSON.stringify(add_cmd))
	check(restored.population_mutate(wire_replay)==added,"JSON numeric wire replay")
	wire_replay.count=2
	check(not restored.population_mutate(wire_replay).ok and restored.creatures.size()==base_count,"same request different count rejected")
	var page:Dictionary=restored.population_catalog()
	check(page.species.size()==12 and page.next!=null,"bounded population catalog")
	check(restored.population_catalog(str(page.next)).species[0].id>page.species[-1].id,"catalog cursor")
	var exact:Dictionary=restored.population_catalog("","orca")
	check(exact.species.size()==1 and exact.species[0].id=="orca" and exact.species[0].engineLoaded and exact.next==null,"direct exact species lookup")
	check(restored.population_catalog("","missing_species").species.is_empty(),"unloaded species lookup empty")
	var filtered:Dictionary=restored.population_catalog("","",{"query":"orca"})
	check(filtered.species.size()==1 and filtered.species[0].id=="orca","global query filters before pagination")
	var localized:Dictionary=restored.population_catalog("","",{"query":"虎鲸","matchingIds":["orca"]})
	check(localized.species.size()==1 and localized.species[0].id=="orca","localized alias filter")
	check(restored.population_catalog("","",{"query":"not_a_species"}).species.is_empty(),"no matching species")
	var policy_cmd:Dictionary={"op":"population_policy","policy":"fantasy","revision":2,"request":"00000000-0000-4000-8000-000000000004"}
	var policy_reply:Dictionary=restored.population_set_policy(policy_cmd)
	check(policy_reply.get("ok",false) and restored.habitat_policy=="fantasy" and restored.population_revision==3,"world habitat policy")
	check(restored.population_set_policy(policy_cmd)==policy_reply,"idempotent policy")
	check(restored.creatures.size()==base_count,"policy does not delete creatures")
	var individual:Dictionary=restored.creatures[0]
	individual.thermal_acclimation=0.5
	individual.companion_name="Blue"
	individual.favorite=true
	individual.companion_seconds=123.0
	restored.life.update_lineage_field(str(individual.uuid),"companion_name","Blue")
	restored.life.update_lineage_field(str(individual.uuid),"favorite",true)
	var policy_save:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(restored,ps)))
	var other=Sim.new()
	other.setup(9)
	check(other.habitat_policy=="strict","new world defaults strict")
	check(Snapshot.restore(other,policy_save) and other.habitat_policy=="fantasy","policy snapshot restore")
	check(other.population_set_policy(policy_cmd)==policy_reply,"durable policy receipt")
	check(is_equal_approx(float(other.creatures[0].thermal_acclimation),0.5),"acclimation round trip")
	check(other.creatures[0].companion_name=="Blue" and other.creatures[0].favorite and other.creatures[0].companion_seconds==123.0,"companion round trip")
	var invalid_policy:Dictionary=policy_save.duplicate(true)
	invalid_policy.world.creatures[0].thermal_acclimation=2.0
	var before_invalid:String=JSON.stringify(Snapshot.capture(other,ps),"",true,true)
	check(not Snapshot.restore(other,invalid_policy),"reject invalid acclimation")
	check(JSON.stringify(Snapshot.capture(other,ps),"",true,true)==before_invalid,"failed restore leaves live world untouched")
	var bad_late:Dictionary=policy_save.duplicate(true)
	bad_late.world.habitat_policy="bad_policy"
	check(not Snapshot.restore(other,bad_late),"reject late validation")
	check(JSON.stringify(Snapshot.capture(other,ps),"",true,true)==before_invalid,"late rejection leaves live world untouched")
	var bad_vector:Dictionary=policy_save.duplicate(true)
	bad_vector.world.creatures[0].pos={"$vec2":[1]}
	check(not Snapshot.restore(other,bad_vector),"reject malformed vector")
	policy_save.world.creatures[0].erase("thermal_acclimation")
	policy_save.world.erase("habitat_policy")
	check(Snapshot.restore(other,policy_save) and other.habitat_policy=="strict","old snapshot strict")
	var tx=FaultPersistence.new()
	tx.sim=other; tx.scenes=ps; tx.enabled=true
	var revision_before:int=other.population_revision
	var world_before:String=other.habitat_policy
	var command:Dictionary={"op":"population_policy","policy":"free","revision":revision_before,"request":"00000000-0000-4000-8000-000000000005"}
	var failure:Dictionary=tx.mutate_population(command)
	check(failure.get("error")=="save_uncertain" and tx.failed and not other.world_ready,"uncertain candidate fails closed")
	check(other.population_revision==revision_before and other.habitat_policy==world_before,"failed candidate does not publish")
	check(tx.staged.world.population_revision==revision_before+1,"candidate contains intended mutation")
	other.world_ready=true;tx.failed=false;tx.allow_write=true
	var success:Dictionary=tx.mutate_population(command)
	check(success.get("ok",false) and other.habitat_policy=="free" and other.population_revision==revision_before+1,"committed candidate publishes exactly once")
	check(tx.mutate_population(command)==success and other.population_revision==revision_before+1,"candidate replay does not advance revision")
	print("world persistence tests: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
