extends SceneTree
## Disposable reference-engine fixture only; never starts an installed world.
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Bootstrap=preload("res://core/world_bootstrap.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Vitals=preload("res://core/vital_state.gd")

func save_json(path:String,body:Dictionary) -> bool:
	var file=FileAccess.open(path,FileAccess.WRITE)
	if file==null:
		return false
	file.store_string(JSON.stringify(body,"",true,true))
	file.close()
	return true

func generate(root:String,organic:bool=false,birth_pair:bool=false,pursuit_pair:bool=false,feeding_pair:bool=false) -> bool:
	for i in range(2):
		var sim=Sim.new()
		if not sim.setup(731+i,false):
			return false
		var scenes=Scenes.new()
		scenes.start(sim)
		var record={"schemaVersion":1,"requestId":"00000000-0000-4000-8000-000000000731","modeRevision":0,"lifetimeRevision":0,"config":{"catalogVersion":1,"oceanId":"atlantic","biomeId":"atlantic_shelf","mode":"natural","timeScale":1,"acceptProvisional":true}}
		if not Bootstrap.generate(sim,scenes,record):
			push_error("shared restore fixture bootstrap")
			return false
		sim.world_ready=true
		sim.ecology.balance.set_flags(5)
		if feeding_pair and i==1:
			var whale:Dictionary=sim._spawn_individual(sim.bundled_region_specs["blue_whale"],Vector2(600,250),1.0)
			if whale.is_empty():
				return false
			Vitals.set_value(whale,Vitals.SATIETY,60.0,sim.vitals_kernel)
			# Controlled opening hunger only. No mass is created or removed.
			# A new founder has an empty digestive mass reserve.
			if float(whale.digest_mass)!=0.0:
				push_error("shared feeding founder reserve not empty")
				return false
			Vitals.set_physiology(whale,"digest",0.0,sim.ecology.balance.physiology_kernel)
			whale.action="cruise"
			if not save_json(root.path_join("feeding-subject.json"),{"uuid":whale.uuid}):
				return false
		elif pursuit_pair:
			var prey_species:String=OS.get_environment("NEONOCEAN_SHARED_PURSUIT_PREY")
			if prey_species.is_empty(): prey_species="seal"
			if prey_species not in ["seal","gray_seal"]: return false
			var sid:String="orca" if i==0 else prey_species
			var subject:Dictionary=sim._spawn_individual(sim.bundled_region_specs[sid],Vector2(1250 if i==0 else 30,250),1.0)
			if subject.is_empty():
				push_error("shared pursuit fixture registration "+sid)
				return false
			Vitals.set_value(subject,Vitals.HEALTH,95.0,sim.vitals_kernel)
			Vitals.set_value(subject,Vitals.ENERGY,90.0,sim.vitals_kernel)
			Vitals.set_value(subject,Vitals.SATIETY,70.0 if i==0 else 95.0,sim.vitals_kernel)
			Vitals.set_value(subject,Vitals.STRESS,0.0,sim.vitals_kernel)
			subject.action="cruise"
			sim.ecology.predation_enabled=true
			if not sim.region_index.sync(sim.creatures) or not sim.graph_consistent() or not partition_native_ready(sim):
				return false
			if not save_json(root.path_join("pursuit-"+str(i)+".json"),{"uuid":subject.uuid}):
				return false
		elif i==0 or birth_pair:
			var migrant:Dictionary=sim._spawn_individual(sim.bundled_region_specs["humpback_whale"],Vector2(600,250),1.0)
			if migrant.is_empty():
				push_error("shared restore fixture migrant")
				return false
			sim.ecology.balance.feed(migrant,1.0,true,sim.ecology)
		if organic and i==0:
			sim.ecology.add_waste(Vector2(1250,250),3.0,"feces")
			sim.ecology.add_waste(Vector2(1240,350),4.0,"detritus")
		var data:Dictionary=Snapshot.capture(sim,scenes)
		if data.is_empty() or not data.balance.sixPoolGate.passed or data.balance.boundaryMode!="open":
			push_error("shared restore fixture opening ledger")
			return false
		if not save_json(root.path_join("before-"+str(i)+".json"),data):
			return false
	return true

func restore_pair(root:String,mineral:bool=false) -> bool:
	for i in range(2):
		var raw:Variant=JSON.parse_string(FileAccess.get_file_as_string(root.path_join("after-"+str(i)+".json")))
		if not raw is Dictionary:
			return false
		var sim=Sim.new()
		if not sim.setup(901+i,false):
			return false
		var diagnostic:Dictionary={}
		if not Snapshot.restore(sim,raw,diagnostic):
			push_error("shared actual engine restore rejected "+str(i)+" "+str(diagnostic))
			return false
		if mineral and (not partition_native_ready(sim) or not sim.graph_consistent()):
			push_error("SHARED mineral restore native or graph authority")
			return false
		var scenes=Scenes.new()
		var captured:Dictionary=Snapshot.capture(sim,scenes)
		if captured.is_empty() or not captured.balance.sixPoolGate.passed:
			push_error("shared actual engine restore ledger "+str(i))
			return false
		if not save_json(root.path_join("restored-"+str(i)+".json"),captured):
			return false
		if mineral:
			var elapsed:float=sim.elapsed
			for step in range(10):
				sim.tick()
			if sim.elapsed<=elapsed or not sim.graph_consistent() or not partition_native_ready(sim):
				push_error("SHARED mineral restored engine did not advance")
				return false
			var advanced:Dictionary=Snapshot.capture(sim,scenes)
			if advanced.is_empty() or not advanced.balance.sixPoolGate.passed:
				push_error("SHARED mineral restored engine inventory")
				return false
			if not save_json(root.path_join("advanced-"+str(i)+".json"),advanced):
				return false
	return true

func resume_pair(root:String,names:Array=["source","target"]) -> bool:
	var Persistence=preload("res://core/persistence.gd")
	for name in names:
		var sim=Sim.new()
		if not sim.setup(950,false):
			return false
		var scenes=Scenes.new()
		scenes.start(sim)
		var persistence=Persistence.new()
		if not persistence.start(sim,scenes,root.path_join(name),false,false,true):
			push_error("shared independent resume rejected "+name+" stage="+persistence.shared_v2_error)
			return false
		var opening_head:int=persistence.fenced_head
		var opening_elapsed:float=sim.elapsed
		if opening_head<=0 or not persistence.restored or not sim.world_ready or not partition_native_ready(sim):
			push_error("shared independent resume missing actual world "+name+" head="+str(opening_head))
			return false
		for i in range(10):
			sim.tick()
		if sim.elapsed<=opening_elapsed or sim.lifecycle_fault or not sim.graph_consistent() or not persistence.flush() or persistence.fenced_head<=opening_head:
			push_error("shared independent resumed save rejected "+name+" head="+str(opening_head)+" current="+str(persistence.fenced_head)+" stage="+persistence.shared_v2_error)
			return false
		var saved:Dictionary=persistence.read_candidate()
		if int(saved.get("snapshotId",0))!=persistence.fenced_head or int(saved.get("headSnapshotId",0))!=persistence.fenced_head:
			push_error("shared independent readback rejected "+name)
			return false
		if not save_json(root.path_join("resume-"+name+".json"),{"base":opening_head,"head":persistence.fenced_head,"elapsed":sim.elapsed,"root":persistence.root}):
			return false
	return true

# Controlled local encounter fixture after real ownership transfer. No
# production health or attack bypass, and no remote resident materialization.
func pursuit_capture(root:String) -> bool:
	var Persistence=preload("res://core/persistence.gd")
	var sim=Sim.new()
	if not sim.setup(953,false):
		return false
	var scenes=Scenes.new()
	scenes.start(sim)
	var persistence=Persistence.new()
	if not persistence.start(sim,scenes,root.path_join("target"),false,false,true) or not persistence.restored or not partition_native_ready(sim):
		push_error("shared capture opening restore")
		return false
	var request:Variant=JSON.parse_string(FileAccess.get_file_as_string(root.path_join("pursuit-capture.json")))
	if not request is Dictionary:
		return false
	var live:Dictionary={}
	for resident in sim.creatures:
		live[resident.uuid]=resident
	var actor:Dictionary=live.get(request.actor,{})
	var prey:Dictionary=live.get(request.prey,{})
	if actor.is_empty() or prey.is_empty() or actor.spec.id!="orca" or prey.spec.id not in ["seal","gray_seal"] or sim.life.mode!="natural" or prey.protected:
		push_error("shared capture local identities")
		return false
	# Explicit fixture contact and vital setup, not simulated natural pursuit
	# duration. Native resolve_hunts still checks habitat, diet, reach and
	# authority and executes the same health/material/death transaction.
	sim.ecology.sync_region(sim)
	sim.ecology.predation_enabled=true
	sim.ecology.lethal_predation=true
	sim.ecology.combat.intensity=2
	# Preserve the actual habitat-selected depth from the signed arrival.
	# The local fixture only arranges contact within the same water band.
	var depth:float=clampf(float(actor.pos.y),maxf(float(actor.spec.min_y),float(prey.spec.min_y)),minf(float(actor.spec.max_y),float(prey.spec.max_y)))
	actor.pos=Vector2(40,depth)
	prey.pos=Vector2(45,depth)
	actor.action="cruise"
	prey.action="cruise"
	Vitals.set_value(actor,Vitals.HEALTH,100.0,sim.vitals_kernel)
	Vitals.set_value(actor,Vitals.ENERGY,90.0,sim.vitals_kernel)
	Vitals.set_value(actor,Vitals.SATIETY,70.0,sim.vitals_kernel)
	Vitals.set_value(prey,Vitals.HEALTH,100.0,sim.vitals_kernel)
	var opening_deaths:int=sim.life.deaths
	var opening_head:int=persistence.fenced_head
	sim.ecology.hunt_targets.clear()
	sim.ecology.pack_targets.clear()
	sim.ecology.hunt_cooldown.erase(actor.uuid)
	# Use the production planner to select the first victim. The fixture
	# sets opening contact, but never injects the first hunt target.
	var positions:Array[Vector2]=[]
	for resident in sim.creatures:
		positions.append(resident.pos)
	sim.ecology.grid.rebuild(positions)
	# Match the ordinary tick order: perception consumes only a current
	# micro frame, including the current heading and spatial index.
	actor.vel=Vector2.RIGHT*maxf(1.0,actor.vel.length())
	actor.dir=1.0
	if sim.micro_runtime.enabled:
		sim.micro_runtime.begin_tick(sim)
		if not sim.micro_runtime.frame_current(sim):
			push_error("shared capture perception frame unavailable")
			return false
	sim.cognition.begin_tick(sim)
	sim.ecology.plan_hunts(sim,live)
	if sim.ecology.hunt_targets.get(actor.uuid,"")!=prey.uuid:
		push_error("shared capture autonomous target selection selected="+str(sim.ecology.hunt_targets.get(actor.uuid,""))+" wanted="+str(prey.uuid)+" distance="+str(actor.pos.distance_to(prey.pos))+" perception="+str(sim.micro_runtime.frame_current(sim)))
		return false
	sim.ecology.resolve_hunts(sim,live)
	var injured:float=float(prey.health)
	# Where a signed arrival hint exists, an injury cannot consume its
	# terminal provenance before the subsequent native capture.
	if request.has("request") and actor.get("sharedRendezvous",{}).get("request")!=request.request:
		push_error("shared capture lost arrival provenance after injury")
		return false
	if injured>=100.0 or injured<=0.0 or sim.life.deaths!=opening_deaths or sim.lifecycle_fault:
		push_error("shared capture nonlethal injury")
		return false
	var injury:Dictionary=Snapshot.capture(sim,scenes)
	if injury.is_empty() or not injury.balance.sixPoolGate.passed or not persistence.flush() or persistence.fenced_head<=opening_head:
		push_error("shared capture injury inventory/save")
		return false
	var injury_head:int=persistence.fenced_head
	if not save_json(root.path_join("pursuit-injury.json"),{"head":injury_head,"health":injured,"history":prey.get("health_history",{})}):
		return false
	# A second controlled encounter begins with a weakened prey. The native
	# executor, not the test, transfers carcass and digest resources.
	Vitals.set_value(prey,Vitals.HEALTH,0.1,sim.vitals_kernel)
	sim.ecology.hunt_cooldown.erase(actor.uuid)
	sim.ecology.hunt_targets[actor.uuid]=prey.uuid
	sim.ecology.resolve_hunts(sim,live)
	if request.has("request") and actor.has("sharedRendezvous"):
		push_error("shared capture terminal arrival not consumed")
		return false
	if sim.lifecycle_fault or sim.life.deaths!=opening_deaths+1 or sim.life.lineage[prey.uuid].get("death_cause")!="predation" or live.has(prey.uuid):
		push_error("shared capture atomic death")
		return false
	if not sim.region_index.sync(sim.creatures) or not sim.graph_consistent() or not partition_native_ready(sim):
		push_error("shared capture owner graph")
		return false
	var terminal:Dictionary=Snapshot.capture(sim,scenes)
	if terminal.is_empty() or not terminal.balance.sixPoolGate.passed or not persistence.flush() or persistence.fenced_head<=injury_head:
		push_error("shared capture terminal inventory/save")
		return false
	return save_json(root.path_join("pursuit-capture-result.json"),{"injured":injured,"deaths":sim.life.deaths,"head":persistence.fenced_head})

# Consume credited food using the normal native forage implementation.
# This disposable fixture controls when to invoke the ordinary local path,
# not how much food is assimilated or which ledger receives it.
func feeding_consume(root:String) -> bool:
	var Persistence=preload("res://core/persistence.gd")
	var sim=Sim.new()
	if not sim.setup(954,false):
		return false
	var scenes=Scenes.new()
	scenes.start(sim)
	var persistence=Persistence.new()
	if not persistence.start(sim,scenes,root.path_join("target"),false,false,true) or not persistence.restored or not partition_native_ready(sim):
		return false
	var request:Variant=JSON.parse_string(FileAccess.get_file_as_string(root.path_join("feeding-subject.json")))
	if not request is Dictionary:
		return false
	var whale:Dictionary={}
	for c in sim.creatures:
		if c.uuid==request.uuid:
			whale=c
	if whale.is_empty() or whale.spec.id!="blue_whale" or sim.life.mode!="natural":
		return false
	var balance=sim.ecology.balance
	var options:Array=balance.individual_stock_options(whale)
	if options!=["krill"]:
		push_error("shared feeding native stage diet "+str(options))
		return false
	var demand:float=clampf(2.5-float(whale.get("digest",0.0)),0.0,2.5)*maxf(0.5,sqrt(balance.biomass(whale)))/8.0
	var opening:float=float(balance.stocks.krill)
	var opening_head:int=persistence.fenced_head
	var result:Dictionary=balance.feed_from_stocks(sim,sim.ecology,whale,options,demand)
	if result.is_empty() or float(result.taken)<=0.0 or absf(opening-float(balance.stocks.krill)-float(result.taken))>0.000001:
		push_error("shared feeding native forage demand="+str(demand)+" result="+str(result))
		return false
	var captured:Dictionary=Snapshot.capture(sim,scenes)
	if captured.is_empty() or not captured.balance.sixPoolGate.passed or not partition_native_ready(sim) or not persistence.flush() or persistence.fenced_head<=opening_head:
		push_error("shared feeding durable inventory head="+str(persistence.fenced_head)+" stage="+persistence.shared_v2_error)
		return false
	return save_json(root.path_join("feeding-result.json"),{"head":persistence.fenced_head,"taken":result.taken,"uuid":whale.uuid})

func frame_transaction(root:String,name:String) -> bool:
	var Persistence=preload("res://core/persistence.gd")
	var sim=Sim.new()
	if not sim.setup(951,false):
		return false
	var scenes=Scenes.new()
	scenes.start(sim)
	var persistence=Persistence.new()
	if not persistence.start(sim,scenes,root.path_join(name),false,false,true):
		return false
	var opening:int=sim.creatures.size()
	var elapsed:float=sim.elapsed
	for i in range(10):
		sim.tick()
	var before:float=sim.elapsed
	# Use the exact idle persistence entry invoked by the foreground loop.
	persistence.poll(0.1)
	var expect:int=-1 if name=="source" else 1
	if persistence.failed or not sim.world_ready or sim.creatures.size()!=opening+expect or sim.elapsed<before:
		push_error("shared V2 frame adoption failed "+name+" stage="+persistence.shared_v2_error+" opening="+str(opening)+" current="+str(sim.creatures.size())+" ready="+str(sim.world_ready)+" failed="+str(persistence.failed)+" result="+FileAccess.get_file_as_string(OS.get_environment("NEONOCEAN_RUNTIME_DIR").path_join("v2-frame-result.json")))
		return false
	var head:int=persistence.fenced_head
	for i in range(10):
		sim.tick()
	if sim.elapsed<=before or before<=elapsed or not sim.graph_consistent() or not persistence.flush() or persistence.fenced_head<=head:
		push_error("shared V2 continuation failed "+name)
		return false
	var captured:Dictionary=Snapshot.capture(sim,scenes)
	if captured.is_empty() or not captured.balance.sixPoolGate.passed:
		return false
	return true

# A native-required partition test must never silently pass on GDScript.
func partition_native_ready(sim) -> bool:
	if OS.get_environment("NEONOCEAN_SHARED_PARTITION_NATIVE")!="1":
		return true
	var kernel=sim.native_motion.kernel
	return sim.native_motion.active() and sim.native_backend!="gdscript" and kernel!=null and sim.vitals_kernel==kernel and sim.graph_kernel==kernel and sim.resident_motion_enabled and sim.ecology.environment_kernel==kernel and sim.ecology.balance.stock_kernel==kernel and sim.ecology.balance.material.native_kernel==kernel

# Two concurrently running disposable engines; the test driver advances each
# at explicit local barriers so network loss cannot be confused with restart.
func partition_session(root:String,name:String) -> bool:
	var Persistence=preload("res://core/persistence.gd")
	var sim=Sim.new()
	if not sim.setup(952,false):
		return false
	var scenes=Scenes.new()
	scenes.start(sim)
	var persistence=Persistence.new()
	if not persistence.start(sim,scenes,root.path_join(name),false,false,true):
		return false
	if not partition_native_ready(sim):
		push_error("SHARED partition native authority missing at startup "+name)
		return false
	var runtime:=OS.get_environment("NEONOCEAN_RUNTIME_DIR")
	var serial:int=0
	# Resident and resource partition phases share the same two processes.
	var deadline:int=Time.get_ticks_msec()+180000
	while Time.get_ticks_msec()<deadline:
		var command:=runtime.path_join("partition-command-"+str(serial))
		if not FileAccess.file_exists(command):
			OS.delay_msec(10)
			continue
		var action:=FileAccess.get_file_as_string(command).strip_edges()
		if action=="stop":
			return true
		if action!="advance":
			return false
		var elapsed:float=sim.elapsed
		var head:int=persistence.fenced_head
		for i in range(10):
			sim.tick()
		var before:float=sim.elapsed
		persistence.poll(0.1)
		if persistence.failed or not sim.world_ready or sim.elapsed<before or before<=elapsed or not sim.graph_consistent() or not persistence.flush() or persistence.fenced_head<=head:
			push_error("SHARED partition continuation "+name+" stage="+persistence.shared_v2_error)
			return false
		if not partition_native_ready(sim):
			push_error("SHARED partition native authority missing after boundary "+name)
			return false
		var snapshot:Dictionary=Snapshot.capture(sim,scenes)
		if snapshot.is_empty() or not snapshot.balance.sixPoolGate.passed:
			return false
		var ids:Array=[]
		for resident in sim.creatures:
			ids.append(resident.uuid)
		var out:=runtime.path_join("partition-result-"+str(serial)+".json")
		if not save_json(out+".tmp",{"head":persistence.fenced_head,"elapsed":sim.elapsed,"ids":ids,"revision":persistence.shared_v2_revision,"backend":sim.native_backend}):
			return false
		if DirAccess.rename_absolute(out+".tmp",out)!=OK:
			return false
		serial+=1
	return false

func _initialize() -> void:
	var root:=OS.get_environment("NEONOCEAN_SHARED_RESTORE_DIR")
	var phase:=OS.get_environment("NEONOCEAN_SHARED_RESTORE_PHASE")
	if root.is_empty() or not DirAccess.dir_exists_absolute(root) or phase not in ["generate","generate_organic","generate_birth","generate_pursuit","pursuit_capture","generate_feeding","feeding_consume","restore","mineral_restore","resume","resume_source","resume_target","frame_source","frame_target","partition_source","partition_target"]:
		push_error("shared disposable fixture parameters")
		quit(1)
		return
	var ok:bool=false
	if phase=="partition_source" or phase=="partition_target":
		ok=partition_session(root,"source" if phase=="partition_source" else "target")
	elif phase=="frame_source" or phase=="frame_target":
		ok=frame_transaction(root,"source" if phase=="frame_source" else "target")
	elif phase=="generate_organic":
		ok=generate(root,true)
	elif phase=="generate_birth":
		ok=generate(root,false,true)
	elif phase=="generate_pursuit":
		ok=generate(root,false,false,true)
	elif phase=="pursuit_capture":
		ok=pursuit_capture(root)
	elif phase=="generate_feeding":
		ok=generate(root,false,false,false,true)
	elif phase=="feeding_consume":
		ok=feeding_consume(root)
	elif phase=="mineral_restore":
		ok=restore_pair(root,true)
	else:
		ok=generate(root) if phase=="generate" else (restore_pair(root) if phase=="restore" else resume_pair(root,["source"] if phase=="resume_source" else (["target"] if phase=="resume_target" else ["source","target"])))
	print("SHARED actual engine migration "+phase+": "+("PASS" if ok else "FAIL"))
	quit(0 if ok else 1)
