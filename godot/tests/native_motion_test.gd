extends SceneTree
const Native=preload("res://core/native_motion.gd")
const Behavior=preload("res://core/ocean_behavior.gd")
const Solver=preload("res://core/neighbor_solver.gd")
const Grid=preload("res://core/spatial_grid.gd")
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
func _initialize() -> void:
	var native=Native.new()
	native.start()
	if not native.active():
		if OS.get_environment("NEONOCEAN_REQUIRE_NATIVE")=="1":
			push_error("native module required")
			quit(1)
			return
		print("native absent; script fallback: PASS")
		quit()
		return
	if native.kernel.has_method("renew_read_scope"):
		var another=Native.new()
		another.start()
		var a:int=native.kernel.renew_read_scope()
		var b:int=another.kernel.renew_read_scope()
		var cursor:=PackedInt64Array([-1,-1,-1])
		if a<=0 or b<=0 or a==b or not another.kernel.world_delta_scoped(a,cursor,8).is_empty():
			push_error("native read scope isolation")
			quit(1)
			return
		var next:int=native.kernel.renew_read_scope()
		if next==a or not native.kernel.world_delta_scoped(a,cursor,8).is_empty():
			push_error("stale native read scope")
			quit(1)
			return
	var shapes:=PackedInt32Array()
	var speeds:=PackedFloat64Array()
	var phases:=PackedFloat64Array()
	var dirs:=PackedFloat64Array()
	for i in range(Native.SHAPES.size()):
		shapes.append(i)
		speeds.append(20.0+i)
		phases.append(float(i)*0.21)
		dirs.append(-1.0 if i%2==0 else 1.0)
	var actual: PackedVector2Array=native.kernel.desired_batch(shapes,speeds,phases,dirs,3.1)
	if actual.size()!=Native.SHAPES.size():
		push_error("native shape length")
		quit(1)
		return
	for i in range(Native.SHAPES.size()):
		var expected:=Behavior.desired({"spec":{"shape":Native.SHAPES[i],"speed":speeds[i]},"phase":phases[i],"dir":dirs[i]},3.1)
		if expected.distance_to(actual[i])>0.001:
			push_error("native desired mismatch "+Native.SHAPES[i])
			quit(1)
			return
	var solver=Solver.new()
	var input_positions: Array[Vector2]=[]
	solver.positions=input_positions
	var input_velocities: Array[Vector2]=[]
	solver.velocities=input_velocities
	var input_shapes: Array[String]=[]
	solver.shapes=input_shapes
	var input_species_ids: Array[String]=[]
	solver.species_ids=input_species_ids
	solver.diets=[]
	var input_predators: Array[bool]=[]
	solver.predators=input_predators
	var input_hungry: Array[bool]=[]
	solver.hungry=input_hungry
	var input_schooling: Array[bool]=[]
	solver.schooling=input_schooling
	var input_escape: Array[bool]=[]
	solver.escape=input_escape
	var input_eligible: Array[bool]=[]
	solver.eligible=input_eligible
	var codes:=PackedInt32Array()
	var species:=PackedInt32Array()
	var masks:=PackedInt32Array()
	for i in range(100):
		solver.positions.append(Vector2(i*17%190,i*29%230))
		solver.velocities.append(Vector2(i%13,i%7))
		solver.shapes.append(Native.SHAPES[i%Native.SHAPES.size()])
		solver.species_ids.append(str(i%5))
		solver.diets.append(Native.SHAPES)
		solver.predators.append(true)
		solver.hungry.append(true)
		solver.schooling.append(true)
		solver.escape.append(true)
		solver.eligible.append(true)
		codes.append(i%Native.SHAPES.size())
		species.append(i%5)
		masks.append(0x3ffffff)
	solver.grid=Grid.new()
	solver.grid.rebuild(solver.positions)
	solver.solve()
	var expected: Array[Vector3]=solver.results.duplicate()
	solver.solve_native(native.kernel,PackedVector2Array(solver.positions),PackedVector2Array(solver.velocities),codes,species,masks,0,1,true)
	for i in range(100):
		if expected[i].distance_to(solver.results[i])>0.01:
			push_error("native neighbor mismatch")
			quit(1)
			return
	if native.kernel.has_method("set_indexed_neighbors"):
		native.kernel.set_indexed_neighbors(true)
		var indexed_ok: bool=solver.solve_native(native.kernel,PackedVector2Array(solver.positions),PackedVector2Array(solver.velocities),codes,species,masks,0,1,true)
		if not indexed_ok:
			push_error("indexed native neighbor unavailable")
			quit(1)
			return
		for i in range(100):
			if expected[i].distance_to(solver.results[i])>0.01:
				push_error("indexed native neighbor mismatch")
				quit(1)
				return
		var empty: PackedVector3Array=native.kernel.neighbor_batch(PackedVector2Array(solver.positions),PackedVector2Array(solver.velocities),PackedInt32Array(),species,masks,solver.native_flags,PackedVector3Array(solver.results))
		if not empty.is_empty() or native.kernel.nearest_prey(0)!=-1:
			push_error("rejected native snapshot exposed stale prey")
			quit(1)
			return
	var previous: Array[Vector3]=solver.results.duplicate()
	solver.solve_native(native.kernel,PackedVector2Array(solver.positions),PackedVector2Array(solver.velocities),codes,species,masks,1,3,false)
	for i in range(100):
		if (i+1)%3!=0 and solver.results[i]!=previous[i]:
			push_error("unselected steering changed")
			quit(1)
			return
	if native.kernel.has_method("neighbor_exact_batch"):
		# Asymmetric directed relationships independent of shape masks.
		solver.species_diets=true
		solver.threat_rows=[]
		for i in range(100):
			var row: Dictionary={}
			for j in range(100):
				if (i+2*j)%7==0 and i!=j:
					row[j]=true
			solver.threat_rows.append(row)
		solver.solve()
		var exact_expected: Array[Vector3]=solver.results.duplicate()
		if not solver.solve_native_exact(native.kernel,PackedVector2Array(solver.positions),PackedVector2Array(solver.velocities),codes,species,0,1,true):
			push_error("exact native steering rejected")
			quit(1)
			return
		for i in range(100):
			if exact_expected[i].distance_to(solver.results[i])>0.01:
				push_error("exact native steering mismatch")
				quit(1)
				return
		var exact_previous: Array[Vector3]=solver.results.duplicate()
		solver.solve_native_exact(native.kernel,PackedVector2Array(solver.positions),PackedVector2Array(solver.velocities),codes,species,1,3,false)
		for i in range(100):
			if (i+1)%3!=0 and solver.results[i]!=exact_previous[i]:
				push_error("exact native cohort mismatch")
				quit(1)
				return
	if native.kernel.has_method("air_transition"):
		var air: PackedFloat64Array=native.kernel.air_transition(100.0,0.0,10.0,2.0,1.0,true,true)
		if air.size()!=2 or not is_equal_approx(air[0],90.0) or air[1]!=9.0:
			push_error("native partial air recovery mismatch")
			quit(1)
			return
	if native.kernel.has_method("social_decay_batch"):
		var relation: PackedFloat64Array=native.kernel.social_decay_batch(PackedFloat64Array([0.1,-0.05,0.2,5.0,-1.0,2.0]))
		if relation.size()!=6 or relation[0]!=0.0 or relation[1]!=0.0 or relation[2]!=0.0 or not is_equal_approx(relation[4],-0.9):
			push_error("native social decay mismatch")
			quit(1)
			return
	if native.kernel.has_method("territory_transaction"):
		var duel: PackedFloat64Array=native.kernel.territory_transaction(PackedFloat64Array([40.0,40.0,5.0,50.0,97.0,20.0,100.0,3.0]))
		if duel!=PackedFloat64Array([0.0,0.0,42.0,100.0,28.0,1.0]):
			push_error("native territory nonlethal transaction mismatch")
			quit(1)
			return
	if native.kernel.has_method("birth_funding_transaction"):
		var donors:=PackedFloat64Array([2.0,3.0,4.0,5.0])
		var debit: PackedFloat64Array=native.kernel.birth_funding_transaction(donors,7.0)
		if debit!=PackedFloat64Array([2.0,3.0,2.0,0.0]) or not native.kernel.birth_funding_transaction(donors,15.0).is_empty():
			push_error("native birth funding transaction mismatch")
			quit(1)
			return
	if native.kernel.has_method("condition_batch"):
		var condition: PackedFloat64Array=native.kernel.condition_batch(PackedFloat64Array([99.5,21.0,40.0,0.1,73.0,69.0]))
		if condition.size()!=6 or condition[0]!=100.0 or condition[2]!=1.0 or not is_equal_approx(condition[1],21.65) or condition[3]!=0.0 or condition[5]!=0.0 or not is_equal_approx(condition[4],73.12):
			push_error("native stress energy/rest parity mismatch")
			quit(1)
			return
	if native.kernel.has_method("recycling_batch"):
		var recycled: PackedFloat64Array=native.kernel.recycling_batch(PackedFloat64Array([1000.0,0.0,100.0,200.0,300.0,400.0]),2.0)
		if recycled.size()!=6 or recycled[0]!=3.0 or recycled[1]!=0.0 or not is_equal_approx(recycled[2],0.3):
			push_error("native recycling demand mismatch")
			quit(1)
			return
	if native.kernel.has_method("remaining_batch"):
		var remaining: PackedFloat64Array=native.kernel.remaining_batch(PackedFloat64Array([0.5,10000000000.0]),0.5)
		if remaining.size()!=2 or remaining[0]!=0.0 or remaining[1]!=9999999999.5:
			push_error("native gestation duration mismatch")
			quit(1)
			return
	if native.kernel.has_method("nursing_commit"):
		var rows:=PackedFloat64Array([100,90,0,82,0,0,10,4,0,20,100,90,0,60,0,0,1,1,0,5])
		var ledger:=PackedFloat64Array()
		ledger.resize(17)
		var opening:=PackedFloat64Array([10,4,1,1,0,0])
		if not native.kernel.vitals_sync(PackedStringArray(["mother","calf"]),rows) or not native.kernel.material_sync(ledger):
			push_error("nursing native initialization failed")
			quit(1)
			return
		var receipt:PackedFloat64Array=native.kernel.nursing_commit("mother","calf",opening,0.5,2.0)
		if receipt!=PackedFloat64Array([8.75,3.5,2,1.5,0.5,0.5]) or not native.kernel.nursing_commit("mother","calf",opening,0.5,2.0).is_empty():
			push_error("nursing native atomic transfer mismatch")
			quit(1)
			return
		native.kernel.vitals_clear()
		native.kernel.material_clear()
	if native.kernel.has_method("vitals_sync"):
		if not native.kernel.vitals_sync(PackedStringArray(["first"]),PackedFloat64Array([100,90,0,82])) or native.kernel.vitals_commit("first",1,90.0,0,-12.0,0.0)!=78.0 or native.kernel.vitals_commit("first",1,90.0,0,-12.0,0.0)>=0.0:
			push_error("native vital write or stale opening mismatch")
			quit(1)
			return
		var gateway=preload("res://core/vital_state.gd")
		var c:Dictionary={"uuid":"first","health":100.0,"energy":78.0,"stress":0.0,"satiety":82.0}
		gateway.damage(c,120.0,1.0,native.kernel)
		gateway.adjust(c,gateway.ENERGY,-8.0,native.kernel)
		if c.health!=1.0 or c.energy!=70.0 or native.kernel.vitals_commit("first",0,1.0,0,1.0,0.0)!=2.0:
			push_error("native vital gateway read view mismatch")
			quit(1)
			return
		native.kernel.vitals_clear()
		if native.kernel.has_method("resident_integrate"):
			var opening:=Vector4(200,300,10,0)
			var input:=PackedFloat64Array([100,90,0,82,opening.x,opening.y,opening.z,opening.w])
			if not native.kernel.vitals_sync(PackedStringArray(["motion"]),input):
				push_error("resident motion initialization failed")
				quit(1)
				return
			var ref_motion:Vector4=native.kernel.integrate_compact(Vector2(200,300),Vector2(10,0),Vector2(10,0),Vector2.ZERO,10.0,0.1,Vector2(12,1268),Vector2(10,600),0)
			var moved:Vector4=native.kernel.resident_integrate("motion",opening,Vector2(10,0),Vector2.ZERO,10.0,0.1,Vector2(12,1268),Vector2(10,600),0)
			if not moved.is_finite() or moved!=ref_motion or native.kernel.resident_integrate("motion",opening,Vector2(10,0),Vector2.ZERO,10.0,0.1,Vector2(12,1268),Vector2(10,600),0).is_finite():
				push_error("resident motion commit/stale opening mismatch")
				quit(1)
				return
			var corrected:Vector4=native.kernel.resident_ice("motion",moved,301.0)
			if corrected.y!=301.0 or native.kernel.resident_ice("motion",moved,302.0).is_finite():
				push_error("resident ice commit mismatch")
				quit(1)
				return
			if native.kernel.has_method("resident_integrate_checked"):
				var stopped: Vector4 = native.kernel.resident_integrate_checked("motion",corrected,Vector2(10,0),Vector2.ZERO,10.0,0.1,Vector2(12,1268),Vector2(10,600),0,true)
				if stopped!=Vector4(corrected.x,corrected.y,0,0) or native.kernel.resident_integrate_checked("motion",corrected,Vector2(10,0),Vector2.ZERO,10.0,0.1,Vector2(12,1268),Vector2(10,600),0,true).is_finite():
					push_error("native micro collision atomicity mismatch")
					quit(1)
					return
			native.kernel.vitals_clear()
	if native.kernel.has_method("member_sync"):
		if not native.kernel.member_sync(PackedStringArray(["first","second"])) or not native.kernel.member_commit("child",true) or not native.kernel.member_commit("first",false) or native.kernel.member_commit("first",false):
			push_error("native membership transaction mismatch")
			quit(1)
			return
		native.kernel.member_clear()
		if not native.kernel.owner_sync(PackedStringArray(["cave"]),PackedStringArray(["second"])) or native.kernel.owner_commit("cave","first","child") or not native.kernel.owner_commit("cave","second","child") or not native.kernel.owner_commit("cave","child",""):
			push_error("native ownership transaction mismatch")
			quit(1)
			return
		native.kernel.owner_clear()
	if native.kernel.has_method("stock_sync"):
		if not native.kernel.stock_sync(PackedFloat64Array([650,360,300,400,250,220])):
			push_error("native stock opening rejected")
			quit(1)
			return
		var receipt: PackedFloat64Array=native.kernel.stock_commit(0,650.0,800.0,false)
		if receipt!=PackedFloat64Array([650.0,0.0]) or not native.kernel.stock_commit(0,650.0,1.0,false).is_empty() or native.kernel.stock_commit(0,0.0,1200.0,true)!=PackedFloat64Array([1000.0,1000.0]):
			push_error("native stock commit or stale opening mismatch")
			quit(1)
			return
		native.kernel.stock_clear()
	if native.kernel.has_method("resident_sync"):
		var rows:=PackedFloat64Array([999.0,42.0,1000.0,10000.0,2000.0,10.0,1000.0,10000.0])
		var revision: int=native.kernel.resident_sync(PackedStringArray(["first","second"]),rows)
		var checkpoint: Dictionary=native.kernel.resident_checkpoint(revision)
		var plan: PackedFloat64Array=native.kernel.resident_age_plan(revision,1.0)
		if checkpoint.get("schemaVersion")!=1 or plan.size()!=12 or plan[0]!=1000.0:
			push_error("resident checkpoint or age plan mismatch")
			quit(1)
			return
		var next: int=native.kernel.resident_sync(PackedStringArray(["second","first"]),rows)
		var changed: Dictionary=native.kernel.resident_checkpoint(next)
		if next<=revision or changed.slots[0]!=checkpoint.slots[1] or changed.slots[1]!=checkpoint.slots[0] or not native.kernel.resident_age_plan(revision,1.0).is_empty():
			push_error("resident slot stability or stale revision")
			quit(1)
			return
		if native.kernel.resident_sync(PackedStringArray(["first","first"]),rows)>=0 or not native.kernel.resident_checkpoint(next).is_empty():
			push_error("duplicate identity not rejected")
			quit(1)
			return
		native.kernel.resident_clear()
		if native.kernel.has_method("resident_advance"):
			var base: int=native.kernel.resident_sync(PackedStringArray(["first","second"]),rows)
			var committed: Dictionary=native.kernel.resident_advance(base,1.0)
			var version: int=committed.get("revision",-1)
			var delta: Dictionary=native.kernel.resident_delta(base,version)
			var saved: Dictionary=native.kernel.resident_checkpoint(version)
			if version<=base or delta.get("ids",PackedStringArray()).size()!=2 or saved.rows[0]!=1000.0 or not native.kernel.resident_advance(base,1.0).is_empty():
				push_error("resident write/delta/revision mismatch")
				quit(1)
				return
			native.kernel.resident_clear()
			var restored: int=native.kernel.resident_restore(saved.schemaVersion,saved.ids,saved.rows,saved.slots)
			if restored<=version or native.kernel.resident_checkpoint(restored).rows!=saved.rows or native.kernel.resident_checkpoint(restored).slots!=saved.slots:
				push_error("resident checkpoint round trip mismatch")
				quit(1)
				return
			native.kernel.resident_clear()
	if native.kernel.has_method("age_batch"):
		var ages: PackedFloat64Array=native.kernel.age_batch(PackedFloat64Array([999.0,42.0,1000.0,10000.0,9999999999.5,0.0,1000.0,10000000000.0]),1.0)
		if ages.size()!=12 or ages[0]!=1000.0 or ages[1]!=43.0 or ages[2]!=1.0 or ages[3]!=3.0 or ages[6]!=10000000000.5 or ages[11]!=1.0:
			push_error("native age precision or phase mismatch")
			quit(1)
			return
		if not native.kernel.age_batch(PackedFloat64Array([1.0,0.0,0.0,100.0]),1.0).is_empty():
			push_error("invalid age row accepted")
			quit(1)
			return
	if native.kernel.desired_batch(shapes,PackedFloat64Array(),phases,dirs,3.1).size()!=0:
		push_error("malformed native arrays not rejected")
		quit(1)
		return
	if native.extended():
		var ok: bool=native.kernel.prepare_food(PackedVector2Array([Vector2(1,0),Vector2(2,0),Vector2(1,0)]),PackedInt32Array([0,1,0]),PackedInt32Array([0,0,0]))
		if not ok or native.kernel.nearest_food(Vector2.ZERO,1)!=0:
			push_error("native nearest food")
			quit(1)
			return
		native.kernel.consume_food(0)
		if native.kernel.nearest_food(Vector2.ZERO,1)!=2:
			push_error("native food consumption order")
			quit(1)
			return
		if native.kernel.has_method("integrate_compact"):
			var compact: Vector4=native.kernel.integrate_compact(Vector2(-300,300),Vector2.ZERO,Vector2.ZERO,Vector2.ZERO,0.0,1.0/30.0,Vector2(-640,1920),Vector2(10,600),0)
			if not compact.is_finite() or absf(compact.x+300.0)>0.001:
				push_error("non-wrapping air route retains migratory bounds")
				quit(1)
				return
			var invalid: Vector4=native.kernel.integrate_compact(Vector2.ZERO,Vector2.ZERO,Vector2.ZERO,Vector2.ZERO,0.0,1.0,Vector2(1,0),Vector2(10,600),0)
			if invalid.is_finite():
				push_error("malformed compact movement accepted")
				quit(1)
				return
		var motion: PackedVector2Array=native.kernel.integrate(Vector2(1919,300),Vector2(90,0),Vector2(90,0),Vector2.ZERO,90.0,1.0/30.0,10.0,600.0,2)
		if motion.size()!=2 or absf(motion[0].x+638.0)>0.01:
			push_error("native migration wrap")
			quit(1)
			return
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")!="0" and native.kernel.has_method("vitals_sync"):
		if not live_resident_case():
			push_error("live resident authority or restore failed")
			quit(1)
			return
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")!="0" and native.kernel.has_method("birth_register_commit") and native.kernel.has_method("resource_cycle_commit"):
		if native.kernel.has_method("scale_reserve") and not scale_reservation_case():
			push_error("native capacity reservation regression")
			quit(1)
			return
		if not lifecycle_resource_case():
			push_error("production lifecycle/resource parity failed")
			quit(1)
			return
	print("native all species/neighbor parity: PASS (",native.backend,")")
	quit()


# Exercise the actual simulation, not merely a manually seeded kernel.
# A fallback caused by a bypassed writer must fail this fixture.
func verify_resident_state(sim) -> bool:
	if sim.vitals_kernel==null or sim.creatures.is_empty():
		return false
	var kernel=sim.vitals_kernel
	if sim.resident_motion_enabled and kernel.has_method("world_delta"):
		var first:Dictionary=sim.native_world_delta(PackedInt64Array([-1,-1,-1]))
		var second:Dictionary=sim.native_world_delta(PackedInt64Array([-1,-1,-1]))
		if first.is_empty() or first!=second or not first.vitals.reset or first.vitals.changed.size()!=sim.creatures.size():
			return false
		var current:Dictionary=sim.native_world_delta(first.cursor)
		if current.is_empty() or not current.vitals.changed.is_empty() or not current.ages.ids.is_empty():
			return false
	if kernel.has_method("graph_checkpoint"):
		var graph:Dictionary=sim.native_graph_checkpoint()
		if graph.is_empty() or graph.worldRng!=str(sim.rng.state) or graph.lifeRng!=str(sim.life.rng.state) or graph.lineage!=sim.life.lineage or graph.events!=sim.life.events or graph.social!=sim.ecology.social.relations or graph.detritus!=sim.ecology.detritus:
			return false
	if kernel.has_method("graph_handle_profile"):
		var handles:Dictionary=kernel.graph_handle_profile()
		if not handles.get("bound",false) or int(handles.get("count",0))<1 or int(handles.get("count",0))>int(handles.get("limit",0)) or int(handles.get("maxDepth",0))!=3 or int(handles.get("fallbackVisitedLimit",0))!=4096:
			return false
	if kernel.has_method("environment_checkpoint"):
		if sim.ecology.environment_kernel!=kernel:
			return false
		var environment:PackedFloat64Array=kernel.environment_checkpoint()
		if environment!=PackedFloat64Array([sim.ecology.oxygen,sim.ecology.quality,sim.ecology.temperature,sim.ecology.salinity,sim.ecology.aeration,sim.ecology.light]):
			return false
	var expect_motion:bool=sim.native_motion.extended() and not sim.parallel_neighbors and OS.get_environment("NEONOCEAN_NATIVE_COMPACT")!="0" and kernel.has_method("resident_integrate")
	if expect_motion and not sim.resident_motion_enabled:
		return false
	for c in sim.creatures:
		var fields:=PackedFloat64Array([float(c.health),float(c.energy),float(c.stress),float(c.satiety)])
		for i in range(fields.size()):
			# Zero-delta compare and commit is a non-mutating equivalence probe.
			if kernel.vitals_commit(str(c.uuid),i,fields[i],0,0.0,0.0)!=fields[i]:
				return false
		if expect_motion:
			var opening:=Vector4(c.pos.x,c.pos.y,c.vel.x,c.vel.y)
			var same:Vector4=kernel.resident_ice(str(c.uuid),opening,opening.y)
			if same!=opening:
				return false
	if expect_motion and kernel.has_method("resident_numeric_checkpoint"):
		var ids:=PackedStringArray()
		for c in sim.creatures:
			ids.append(str(c.uuid))
		var rows:PackedFloat64Array=kernel.resident_numeric_checkpoint(ids)
		if rows.size()!=ids.size()*14:
			return false
		var keys=["air_seconds","air_recovery","digest","digest_mass","gut_waste","structural_mass"]
		for i in range(sim.creatures.size()):
			for j in range(keys.size()):
				if rows[i*14+8+j]!=float(sim.creatures[i].get(keys[j],0.0)):
					return false
	if kernel.has_method("material_checkpoint"):
		var ledger:PackedFloat64Array=kernel.material_checkpoint()
		if ledger.size()!=sim.ecology.balance.material.KEYS.size():
			return false
		for i in range(ledger.size()):
			if ledger[i]!=float(sim.ecology.balance.material.values[sim.ecology.balance.material.KEYS[i]]):
				return false
	return true

func live_resident_case() -> bool:
	var sim=Sim.new()
	if not sim.setup(17) or not verify_resident_state(sim):
		return false
	var scenes=Scenes.new()
	scenes.start(sim)
	for mode in ["pet","natural"]:
		sim.life.set_mode(mode)
		sim.drop_food(640,8)
		for i in range(120):
			sim.tick()
		if not verify_resident_state(sim):
			push_error("live resident writer lost in "+mode+" mode")
			return false
	# Validated JSON snapshot adoption must rebind the native writer.
	var raw:Variant=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,scenes),"",true,true))
	if not raw is Dictionary:
		return false
	var restored=Sim.new()
	if not restored.setup(17) or not Snapshot.restore(restored,raw) or not verify_resident_state(restored):
		return false
	if restored.resident_motion_enabled and restored.vitals_kernel.has_method("world_checkpoint"):
		restored.life.capture_native_age_layout(restored)
		var native_checkpoint:Dictionary=restored.native_world_checkpoint()
		if native_checkpoint.is_empty() or native_checkpoint.graph.worldRng!=str(restored.rng.state) or native_checkpoint.graph.lifeRng!=str(restored.life.rng.state):
			return false
	for i in range(30):
		restored.tick()
	return verify_resident_state(restored)


func material_conserved(sim) -> bool:
	var eco=sim.ecology
	var balance=eco.balance
	var summary:Dictionary=balance.material.summary(sim.creatures,eco.nutrients,balance.stock_total(),eco.waste_total())
	return absf(float(summary.residual))<=0.005

# Exercise production birth/death and compare the actual reference script
# cycle against the native transaction, not a second C++ implementation.
func scale_reservation_case() -> bool:
	var sim=Sim.new()
	if not sim.setup(23,false) or sim.graph_kernel==null:
		return false
	var spec:Dictionary=sim.bundled_region_specs["neon_fish"]
	var a:Dictionary=sim._register_individual(spec,Vector2(500,300),1.0)
	var b:Dictionary=sim._register_individual(spec,Vector2(520,300),-1.0)
	if a.is_empty() or b.is_empty():
		return false
	var pair:Dictionary={"a":a.uuid,"b":b.uuid,"count":98}
	if not sim.life._reserve(sim,"pairs",pair) or sim.life.available(sim)!=0:
		return false
	var before:Dictionary=sim.graph_kernel.graph_checkpoint()
	var rng_before:int=sim.rng.state
	if not sim._register_individual(spec,Vector2(550,300),1.0).is_empty() or sim.rng.state!=rng_before:
		return false
	if sim.life._reserve(sim,"pairs",{"a":a.uuid,"b":b.uuid,"count":1}):
		return false
	var brood:Dictionary={"parents":[a.uuid,b.uuid],"generation":1,"count":97}
	if sim.life._reserve(sim,"broods",brood,pair) or sim.graph_kernel.graph_checkpoint()!=before:
		return false # caller payload is detached, not a valid reservation handle
	var stored:Dictionary=sim.life._pairs[0]
	if not sim.life._reserve(sim,"broods",brood,stored):
		return false
	if not sim.life.pairs.is_empty() or sim.life.reserved_count()!=97 or sim.life.available(sim)!=1:
		return false
	if sim._register_individual(spec,Vector2(560,300),1.0).is_empty() or sim.life.available(sim)!=0:
		return false
	if not sim._register_individual(spec,Vector2(580,300),1.0).is_empty():
		return false
	return sim.creatures.size()==3 and sim.graph_consistent() and sim.life.reserved_count()==97

func lifecycle_resource_case() -> bool:
	var sim=Sim.new()
	if not sim.setup(19,false):
		return false
	var balance=sim.ecology.balance
	if sim.ecology.environment_kernel!=null and sim.ecology.environment_kernel.has_method("world_changes"):
		var journal_kernel=sim.ecology.environment_kernel
		var first:PackedInt64Array=journal_kernel.world_changes(-1)
		if first.size()!=6:
			return false
		sim.ecology.temperature=25.0
		var after:PackedInt64Array=journal_kernel.world_changes(first[0])
		if after.size()!=6 or after[1]!=4 or journal_kernel.world_changes(first[0])!=after:
			return false
	if not balance.native_lifecycle_available(sim,"birth_register_commit"):
		return false
	var spec:Dictionary=sim.bundled_region_specs["neon_fish"]
	var a:Dictionary=sim._register_individual(spec,Vector2(500,300),1.0)
	var b:Dictionary=sim._register_individual(spec,Vector2(520,300),-1.0)
	sim.life.set_mode("natural")
	balance.feed(a,8.0,true,sim.ecology)
	balance.feed(b,8.0,true,sim.ecology)
	var parents:Array=[a.uuid,b.uuid]
	# The natural-mode delivery gate now requires the immutable parent
	# sources captured at conception. Keep this low-level graph transaction
	# fixture, but first prove a legacy malformed reservation cannot deliver.
	const Graph=preload("res://core/world_graph.gd")
	var invalid:Dictionary={"parents":parents,"generation":1,"count":1}
	Graph.append(sim.life.graph_kernel,"broods",sim.life._broods,invalid)
	var invalid_handle:Dictionary=sim.life._broods[-1]
	var world_rng:int=sim.rng.state
	var life_rng:int=sim.life.rng.state
	var next_id:int=sim.next_id
	var opening:Dictionary=balance.state()
	if not sim.spawn_child(spec,a.pos,parents,a.genome,1,"Hello!",invalid_handle).is_empty() or sim.next_id!=next_id or sim.rng.state!=world_rng or sim.life.rng.state!=life_rng or int(invalid_handle.count)!=1 or balance.state()!=opening:
		push_error("invalid legacy reservation changed lifecycle state")
		return false
	Graph.remove(sim.life.graph_kernel,"broods",sim.life._broods,invalid_handle)
	# JSON restores numbers as floats. Use an actual round trip on the
	# reservation, while registration emits an integer generation.
	var reservation:Dictionary={"parents":parents,"generation":1,"count":1,"spec":spec.duplicate(true),"genome_a":a.genome.duplicate(true),"genome_b":b.genome.duplicate(true),"geneticsVersion":sim.life.Genetics.VERSION}
	reservation.generation=JSON.parse_string("1.0")
	if typeof(reservation.generation)!=TYPE_FLOAT:
		push_error("restore fixture generation must be JSON float")
		return false
	if not sim.life.Genetics.valid_parent_sources(reservation,sim.life.lineage):
		push_error("production fixture missing canonical genetic provenance")
		return false
	# Direct native reservation command cannot bypass the GDScript
	# provenance gate. All individually valid but conflicting sources fail
	# without changing the owner, material ledger or reservation count.
	var forged:Dictionary=reservation.duplicate(true)
	forged.genome_a.speed=1.3 if float(a.genome.speed)!=1.3 else 0.7
	var native_before:Dictionary=sim.graph_kernel.graph_checkpoint()
	var material_before:Dictionary=balance.state()
	if sim.graph_kernel.scale_reserve("broods",forged,{}) or sim.graph_kernel.graph_checkpoint()!=native_before or balance.state()!=material_before or sim.life.reserved_count()!=0 or not sim.graph_consistent():
		push_error("native hereditary reservation accepted conflicting parent")
		return false
	# Generic graph writers must not bypass the dedicated reservation gate.
	if sim.graph_kernel.graph_mutate("broods",sim.life._broods,2,null,forged) or sim.graph_kernel.graph_checkpoint()!=native_before:
		push_error("generic graph append accepted forged parent genome")
		return false
	if not sim.graph_kernel.scale_reserve("broods",reservation,{}):
		push_error("native hereditary reservation refused valid sources")
		return false
	if sim.graph_kernel!=null and sim.graph_kernel.has_method("graph_read"):
		# Command payload must not alias the internal reservation.
		reservation.count=9
		if int(sim.life.broods[-1].count)!=1 or not sim.graph_consistent():
			return false
		reservation=sim.life._broods[-1]
	var private_before:Dictionary=sim.graph_kernel.graph_checkpoint()
	var root_candidate:Dictionary=sim._graph_binding_roots().duplicate(true)
	root_candidate.broods[0].genome_a=forged.genome_a.duplicate(true)
	# A candidate with an extra root must be rejected before it can reach the
	# native-private graph. This is a shape mismatch, not an internal fault.
	var extra_root_candidate:Dictionary=sim._graph_binding_roots().duplicate(true)
	extra_root_candidate["unexpected_projection_root"]={"private":"ignored"}
	if sim.graph_kernel.graph_verify_roots(extra_root_candidate) or sim.graph_kernel.graph_faulted() or not sim.graph_consistent():
		push_error("native graph accepted an extra projection root")
		return false
	# A rejected whole-root bind cannot replace the currently active
	# graph, consume RNG, or affect the material transaction.
	if sim.graph_kernel.graph_bind(root_candidate,sim.rng,sim.life.rng) or sim.graph_kernel.graph_checkpoint()!=private_before or not sim.graph_consistent() or balance.state()!=material_before:
		push_error("native whole-root bind accepted forged hereditary source")
		return false
	var forged_roster:Array=sim.creatures.duplicate(true)
	forged_roster[0].genome=forged.genome_a.duplicate(true)
	if not sim.graph_kernel.hereditary_verify_roster(sim.creatures) or sim.graph_kernel.hereditary_verify_roster(forged_roster) or sim.graph_kernel.graph_checkpoint()!=private_before:
		push_error("native roster genetic authority mismatch")
		return false
	var canonical:Dictionary=sim.graph_kernel.hereditary_resident(str(a.uuid),str(spec.id))
	if not canonical.is_read_only() or not sim.life.Genetics.equal_genome(canonical,a.genome) or not sim.graph_kernel.hereditary_resident(str(a.uuid),"unknown_species").is_empty():
		push_error("native direct hereditary projection mismatch")
		return false
	var forged_genome:Dictionary=forged.genome_a
	var actual_row:Dictionary=sim.life._lineage[a.uuid]
	var forged_row:Dictionary=actual_row.duplicate(true)
	forged_row.genome=forged_genome
	if sim.graph_kernel.graph_mutate("lineage",actual_row,0,"genome",forged_genome) or sim.graph_kernel.graph_mutate("lineage",actual_row.genome,0,"speed",forged_genome.speed) or sim.graph_kernel.graph_mutate("lineage",sim.life._lineage,0,a.uuid,forged_row):
		push_error("generic lineage writer accepted genetic overwrite")
		return false
	if sim.graph_kernel.graph_mutate("lineage",actual_row,0,"generation",3) or sim.graph_kernel.graph_mutate("lineage",actual_row,0,"species_id","unknown_species") or sim.graph_kernel.graph_mutate("lineage",actual_row.parents,2,null,b.uuid):
		push_error("generic lineage writer accepted identity or ancestry overwrite")
		return false
	if sim.graph_kernel.graph_mutate("broods",reservation,0,"genome_a",forged_genome) or sim.graph_kernel.graph_mutate("broods",reservation,1,"geneticsVersion",null) or sim.graph_kernel.graph_mutate("broods",reservation.parents,7,null,null):
		push_error("generic brood writer accepted hereditary source edit")
		return false
	if sim.graph_kernel.graph_checkpoint()!=private_before or not sim.graph_consistent() or balance.state()!=material_before:
		push_error("refused genetic overwrite altered owner or material")
		return false
	var inherited:Dictionary=sim.life.inherit(reservation.genome_a,reservation.genome_b,spec)
	var child:Dictionary=sim.spawn_child(spec,a.pos,parents,inherited,1,"Hello!",reservation)
	if child.is_empty() or int(reservation.count)!=0:
		push_error("valid genetic reservation failed atomic delivery")
		return false
	Graph.remove(sim.life.graph_kernel,"broods",sim.life._broods,reservation)
	if child.is_empty() or sim.life.births!=1 or not sim.life.lineage[a.uuid].children.has(child.uuid) or not sim.life.lineage[b.uuid].children.has(child.uuid) or not sim.life.Genetics.equal_genome(child.genome,inherited) or not sim.life.Genetics.equal_genome(sim.life.lineage[child.uuid].genome,inherited):
		push_error("production birth lineage or inherited genome mismatch")
		return false
	if sim.life.events.is_empty() or sim.life.events[-1].type!="creature.life.birth" or sim.life.events[-1].uuid!=child.uuid:
		return false
	if sim.vitals_kernel.vitals_commit(str(child.uuid),0,float(child.health),0,0.0,0.0)!=float(child.health) or not material_conserved(sim):
		return false
	sim.life.record_death(sim,child,"fixture")
	sim.creatures.erase(child)
	if not sim.graph_kernel.hereditary_resident(str(child.uuid),str(spec.id)).is_empty():
		push_error("dead lineage published as a live genotype")
		return false
	if sim.life.deaths!=1 or sim.life.lineage[child.uuid].death_at==null or sim.life.events[-1].type!="creature.life.death" or sim.vitals_kernel.vitals_commit(str(child.uuid),0,float(child.health),0,0.0,0.0)>=0.0 or not material_conserved(sim):
		return false
	# A detached view edit must never modify the native-private owner.
	if sim.graph_kernel!=null and sim.graph_kernel.has_method("graph_verify"):
		var original:Dictionary=sim.graph_kernel.graph_checkpoint()
		if sim.graph_kernel.has_method("bed_commit"):
			if not original.has("bed") or not original.is_read_only() or not original.lineage.is_read_only() or not original.lineage[a.uuid].is_read_only() or not original.bed.cells.is_read_only():
				return false
			var bed_before:Dictionary=sim.ecology.habitat.bed.state()
			var invalid_bed:Dictionary=bed_before.duplicate(true)
			invalid_bed.suspended+=1.0
			if sim.graph_kernel.bed_commit(sim.ecology.habitat.bed._graph_binding_root(),invalid_bed) or sim.graph_kernel.graph_checkpoint()!=original or sim.ecology.habitat.bed.state()!=bed_before:
				return false
		if sim.graph_kernel.has_method("graph_read"):
			var published:Dictionary=sim.life.lineage
			if not published.is_read_only() or not published[a.uuid].is_read_only() or not published[a.uuid].children.is_read_only() or not sim.life.events.is_read_only() or not sim.ecology.detritus.is_read_only():
				return false
			if sim.graph_kernel.graph_mutate("lineage",published,0,a.uuid,{}) or sim.graph_kernel.graph_faulted():
				return false
			var edited:Dictionary=published.duplicate(true)
			edited[a.uuid]["sex"]="detached_edit"
			if sim.life.lineage!=published or not sim.graph_consistent():
				return false
			sim.life.update_lineage_field(str(a.uuid),"favorite",true)
			if not sim.life.lineage[a.uuid].favorite or published[a.uuid].get("favorite",false) or not sim.graph_consistent():
				return false
			original=sim.graph_kernel.graph_checkpoint()
		# Deliberately corrupt the internal binding handle (not public API).
		sim.life._lineage[a.uuid]["sex"]="invalid_projection"
		var after_edit:Dictionary=sim.graph_kernel.graph_checkpoint()
		if after_edit.lineage!=original.lineage or sim.graph_kernel.graph_verify() or not sim.graph_kernel.graph_faulted():
			return false
		if sim.graph_consistent():
			return false
	var native_sim=Sim.new()
	if not native_sim.setup(21,false):
		return false
	var previous:=OS.get_environment("NEONOCEAN_NATIVE_LIFE")
	OS.set_environment("NEONOCEAN_NATIVE_LIFE","0")
	var reference_sim=Sim.new()
	var ok:bool=reference_sim.setup(21,false)
	if ok:
		for i in range(120):
			var n=native_sim.ecology
			var r=reference_sim.ecology
			var irradiance:=0.2+0.6*float(i%10)/9.0
			var native_fertility:=clampf(float(n.nutrients)/18.0,0.0,1.0)
			var reference_fertility:=clampf(float(r.nutrients)/18.0,0.0,1.0)
			if not n.balance.commit_resource_cycle(n,irradiance,native_fertility,1.0,1.0):
				ok=false
				break
			r.balance.reference_resource_cycle(reference_sim,r,irradiance,reference_fertility,1.0,1.0)
			for key in n.balance.STOCK_KEYS:
				if absf(float(n.balance.stocks[key])-float(r.balance.stocks[key]))>0.000001:
					ok=false
			for key in n.balance.material.KEYS:
				if absf(float(n.balance.material.values[key])-float(r.balance.material.values[key]))>0.000001:
					ok=false
			if absf(float(n.nutrients)-float(r.nutrients))>0.000001 or absf(float(n.oxygen)-float(r.oxygen))>0.000001 or not material_conserved(native_sim) or not material_conserved(reference_sim):
				ok=false
			if not ok:
				break
	if previous.is_empty():
		OS.unset_environment("NEONOCEAN_NATIVE_LIFE")
	else:
		OS.set_environment("NEONOCEAN_NATIVE_LIFE",previous)
	return ok
