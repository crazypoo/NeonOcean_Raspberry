extends SceneTree
## Reduced-cadence resource/life/territory soak. This deliberately does not run
## 30-Hz movement, so it is NOT equivalent to a physical real-time soak.
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Persistence=preload("res://core/persistence.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Cog=preload("res://core/cognition_runtime.gd")
var failed:=false
var cognition_checkpoints:int=0
var cognition_hours:int=0
var cognition_peak_records:int=0
var cognition_days:int=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failed=true
		push_error(label)
# Re-read the actual SQLite head, not an in-memory serialization. The
# candidate remains detached; no live world or ledger is reset to pass a gate.
func verify_durable_ledger(sim,persistence) -> void:
	var raw:Dictionary=persistence.read_candidate()
	if raw.has("error") or not raw.get("data") is Dictionary:
		check(false,"durable six-pool checkpoint missing")
		return
	var candidate=Snapshot.prepare(sim,raw.data)
	if candidate==null:
		check(false,"durable six-pool checkpoint cannot restore")
		return
	var now:float=Cog.clock_for(sim)
	var original_memory:Dictionary=sim.cognition.snapshot(sim.creatures)
	var decoded_memory:Dictionary=Cog.decode_wire_snapshot(raw.data.get("cognition"))
	var restored_memory:Dictionary=candidate.cognition.snapshot(candidate.creatures)
	var wire_clock:Variant=Cog.decode_f64(raw.data.get("cognition",{}).get("clock")) if raw.data.get("cognition") is Dictionary else null
	check(wire_clock!=null and wire_clock==now,"durable exact cognition clock")
	check(Cog.snapshot_difference(original_memory,decoded_memory).is_empty(),"durable cognition wire identity and values")
	check(Cog.snapshot_difference(original_memory,restored_memory).is_empty(),"durable cognition restored identity and values")
	var audit:Dictionary=candidate.cognition.memory_audit(candidate.creatures,Cog.clock_for(candidate))
	check(bool(audit.valid) and int(audit.orphanRecords)==0 and int(audit.expiredRecords)==0,"durable cognition owner and expiry")
	if not failed:
		cognition_checkpoints+=1
	var live=sim.ecology.balance
	var restored=candidate.ecology.balance
	for pair in [[live.body_shadow.snapshot(),restored.body_shadow.snapshot()],[live.material.snapshot(),restored.material.snapshot()],[live.ledger.snapshot(),restored.ledger.snapshot()]]:
		var left:Dictionary=pair[0]
		var right:Dictionary=pair[1]
		check(left.size()==right.size(),"restored ledger key count")
		for key in left:
			check(right.has(key) and absf(float(left[key])-float(right.get(key,INF)))<=maxf(1e-8,absf(float(left[key]))*1e-12),"restored ledger counter "+str(key))
	# A matching aggregate alone can hide mass shifted between individuals.
	var by_uuid:Dictionary={}
	for individual in sim.creatures:
		var uuid:String=str(individual.uuid)
		check(not by_uuid.has(uuid),"duplicate live individual "+uuid)
		by_uuid[uuid]=individual
	check(candidate.creatures.size()==by_uuid.size(),"restored individual count")
	var restored_uuids:Dictionary={}
	for individual in candidate.creatures:
		var uuid:String=str(individual.uuid)
		if not by_uuid.has(uuid) or restored_uuids.has(uuid):
			check(false,"missing or duplicate restored individual "+uuid)
			continue
		restored_uuids[uuid]=true
		var original:Dictionary=by_uuid[uuid]
		for key in ["structural_mass","digest_mass","gut_waste"]:
			check(original.has(key) and individual.has(key),"missing individual mass field "+uuid+" "+key)
			var before:float=float(original.get(key,NAN))
			var after:float=float(individual.get(key,NAN))
			check(is_finite(before) and is_finite(after) and absf(before-after)<=maxf(1e-8,absf(before)*1e-12),"restored individual mass "+uuid+" "+key)
	check(restored_uuids.size()==by_uuid.size(),"restored UUID coverage")
	for key in live.stocks:
		var before:float=float(live.stocks[key])
		var after:float=float(restored.stocks.get(key,NAN))
		check(is_finite(before) and is_finite(after) and absf(before-after)<=maxf(1e-8,absf(before)*1e-12),"restored stock "+str(key))
	for pair in [[sim.ecology.nutrients,candidate.ecology.nutrients],[sim.ecology.waste_total(),candidate.ecology.waste_total()]]:
		var before:float=float(pair[0])
		var after:float=float(pair[1])
		check(is_finite(before) and is_finite(after) and absf(before-after)<=maxf(1e-8,absf(before)*1e-12),"restored environmental pool")
	var gate:Dictionary=restored.six_pool_gate(candidate.creatures,candidate.ecology.nutrients,candidate.ecology.waste_total())
	check(bool(gate.passed),"restored strict six-pool gate "+JSON.stringify(gate))
	var expected:Dictionary=live.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
	for key in ["opening","input","output","current","residual"]:
		check(absf(float(gate[key])-float(expected[key]))<=maxf(1e-8,absf(float(expected[key]))*1e-12),"restored strict gate "+key)
func _initialize() -> void:
	var days:=7
	var boundary:="open"
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--days="):
			days=int(arg.trim_prefix("--days="))
		elif arg.begins_with("--boundary="):
			boundary=arg.trim_prefix("--boundary=")
	if days not in [1,7,30] or boundary not in ["open","semi_open","closed"]:
		push_error("Expected --days=1,7,30")
		quit(1)
		return
	var root:=OS.get_environment("NEONOCEAN_WORLD_ROOT")
	if root.is_empty() or FileAccess.file_exists(root.path_join("world.sqlite3")):
		push_error("Use a dedicated empty test world directory")
		quit(1)
		return
	var sim=Sim.new()
	sim.setup(42)
	var scene=Scenes.new()
	scene.start(sim)
	var persistence=Persistence.new()
	if not persistence.start(sim,scene):
		quit(1)
		return
	sim.life.set_mode("natural")
	sim.ecology.balance.set_flags(int({"open":5,"semi_open":20,"closed":4}[boundary]))
	var b=sim.ecology.balance
	var initial_count:int=sim.creatures.size()
	var initial_imports:float=b.stock_imported
	var initial_immigrants:int=b.immigrants
	var initial_gate:Dictionary=b.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
	check(bool(initial_gate.passed),"opening six-pool gate "+JSON.stringify(initial_gate))
	check(sim.cognition.enabled(),"cognition required for durable natural soak")
	for frame in range(9000):
		sim.tick()
		cognition_peak_records=maxi(cognition_peak_records,int(sim.cognition.stats().records))
		if sim.lifecycle_fault:
			check(false,"full motion lifecycle fault")
			break
	# Transition to reduced cadence without carrying speculative movement receipts.
	sim.cognition.maintain_without_motion(sim.creatures,Cog.clock_for(sim))
	check(cognition_peak_records>0,"full motion generated real cognition receipts")
	check(sim.creatures.size()+sim.life.reserved_count()<=100,"full motion 300 seconds capacity")
	var motion_gate:Dictionary=b.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
	check(bool(motion_gate.passed),"full motion six-pool gate "+JSON.stringify(motion_gate))
	if failed:
		quit(1)
		return
	check(persistence.flush(),"full motion durable checkpoint")
	if not failed:
		verify_durable_ledger(sim,persistence)
	if failed:
		quit(1)
		return
	# No movement or new sensory events in this accelerated phase.
	var counters:Dictionary=sim.cognition.stats()
	for step in range(days*8640):
		sim.ecology.step(sim,10.0)
		for second in range(10):
			sim.life.step(sim)
		sim.cognition.maintain_without_motion(sim.creatures,Cog.clock_for(sim))
		if step%360==359:
			var memory:Dictionary=sim.cognition.memory_audit(sim.creatures,Cog.clock_for(sim))
			var current_cognition:Dictionary=sim.cognition.stats()
			check(bool(memory.valid) and int(memory.orphanRecords)==0 and int(memory.expiredRecords)==0,"hourly cognition owner and expiry")
			check(not sim.lifecycle_fault and sim.graph_consistent(),"hourly lifecycle and graph")
			for key in ["parentObservations","guidedObservations","committedRoleReceipts","techniqueObservations","objectInspections","peerPlayPairs"]:
				check(current_cognition[key]==counters[key],"reduced cadence must not fabricate "+key)
			if not failed:
				cognition_hours+=1
			print("COGNITION_DURABLE_HOUR "+JSON.stringify({"hour":int((step+1)/360),"memory":memory,"noMotion":true,"valid":not failed}))

			check(sim.creatures.size()+sim.life.reserved_count()<=100,"capacity and reservations")
			check(sim.life.lineage.size()+sim.life.reserved_count()<=4096,"active lineage limit")
			for key in b.stocks:
				check(is_finite(float(b.stocks[key])) and float(b.stocks[key])>=0.0 and float(b.stocks[key])<=1000.0,"finite bounded stock")
			print(JSON.stringify({"hour":int((step+1)/360),"population":sim.creatures.size(),"species":b.population(sim).size(),"births":sim.life.births,"deaths":sim.life.deaths,"deathCauses":b.deaths,"immigrants":b.immigrants,"quality":sim.ecology.quality,"oxygen":sim.ecology.oxygen,"nutrients":sim.ecology.nutrients,"stocks":b.stocks}))
			var gate:Dictionary=b.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
			print(JSON.stringify({"boundary":boundary,"hour":int((step+1)/360),"sixPoolGate":gate}))
			check(bool(gate.passed),"hourly strict six-pool gate "+JSON.stringify(gate))
			check(float(b.import_used)<=b.IMPORT_LIMIT+0.000001,"bounded automatic imports")
			if boundary!="open":
				check(b.immigrants==initial_immigrants,"no automatic immigration")
			if boundary=="closed":
				check(is_equal_approx(float(b.stock_imported),initial_imports),"no closed stock imports")
			if boundary=="open":
				check(not sim.creatures.is_empty(),"open natural ecology must retain life")
			if boundary=="open" and step<3*360:
				check(int(b.deaths.get("hypoxia",0))<=int(initial_count*0.25),"no startup mass hypoxia under default open surface policy")
			check(persistence.flush(),"durable checkpoint and archive")
			if failed:
				break
		if step%8640==8639:
			verify_durable_ledger(sim,persistence)
			if not failed:
				cognition_days+=1
			if failed:
				break
			print(JSON.stringify({"day":int((step+1)/8640),"population":sim.creatures.size(),"species":b.population(sim).size(),"births":sim.life.births,"deaths":sim.life.deaths,"lineage":sim.life.lineage.size(),"immigrants":b.immigrants,"stockImported":b.stock_imported,"stocks":b.stocks,"oxygen":sim.ecology.oxygen,"quality":sim.ecology.quality,"nutrients":sim.ecology.nutrients}))
	if boundary=="open":
		check(sim.life.deaths>0,"natural deaths observed")
		check(sim.life.births>0,"natural births observed")
		check(b.population(sim).size()>=13,"retain at least half of initial species under open policy")
		check(b.production>0.0 and b.consumed>0.0,"production and consumption")
	check(cognition_hours==days*24 and cognition_days==days and cognition_checkpoints==days+1,"complete cognition durable soak evidence")
	print("COGNITION_DURABLE_SOAK "+JSON.stringify({"boundary":boundary,"days":days,"completedDays":cognition_days,"hourlyChecks":cognition_hours,"sqliteRestoreChecks":cognition_checkpoints,"peakFullMotionRecords":cognition_peak_records,"reducedCadence":true,"fullMotionCertified":false,"physicalCertified":false,"passed":not failed}))
	print("reduced cadence natural ecology soak: ","FAIL" if failed else "PASS")
	quit(1 if failed else 0)
