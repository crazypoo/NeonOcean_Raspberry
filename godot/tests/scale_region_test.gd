extends SceneTree
const Regions=preload("res://core/region_index.gd")
const Observation=preload("res://render/observation_window.gd")
const RenderLOD=preload("res://render/scale_render_lod.gd")
const LOD=preload("res://core/scale_lod.gd")
const Scheduler=preload("res://core/region_scheduler.gd")
const Budget=preload("res://core/region_budget.gd")
const RegionEvents=preload("res://core/region_events.gd")
const Sim=preload("res://core/ocean_simulation.gd")
const Pipeline=preload("res://core/sim_pipeline.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
var failures:=0

func check(ok:bool,label:String) -> void:
	if not ok:
		failures+=1
		push_error(label)

func spatial_case() -> void:
	for count in [100,200,500,1000]:
		var index=Regions.new()
		var rows:Array=[]
		for i in range(count):
			rows.append({"uuid":str(i),"pos":Vector2(-640+float(i*97%2561),float(i*73%721))})
		check(index.sync(rows),"region baseline")
		var area:=Rect2(-200,180,1000,320)
		for halo in [0.0,165.0,400.0]:
			var brute:Array[int]=[]
			for i in range(count):
				if area.grow(halo).has_point(rows[i].pos):
					brute.append(i)
			check(index.query(area,halo)==brute,"ghost halo equals brute force")
		var cursor:Dictionary=index.migration_batch()
		rows[0].pos=Vector2(0,100)
		check(index.sync(rows),"crossing one")
		rows[0].pos=Vector2(640,400)
		check(index.sync(rows),"crossing two")
		var batch:Dictionary=index.migration_batch(cursor.revision,cursor.epoch)
		check(not batch.reset and batch.items.size()==2,"two crossings retained")
		check(index.sync(rows) and index.migration_batch(batch.revision,batch.epoch).items.is_empty(),"no duplicate crossing")
		var opening:Dictionary=index.membership()
		var invalid:Array=rows.duplicate(true)
		invalid.append(rows[0])
		check(not index.sync(invalid) and index.membership()==opening,"atomic duplicate/overflow refusal")
		index.clear()
		check(index.sync(rows) and index.membership()==opening and index.migration_batch(batch.revision,batch.epoch).reset,"restore epoch reset")
	check(Regions.cell(Vector2(-640,0))==0 and Regions.cell(Vector2(1920,720))==23,"world boundary")
	check(Regions.cell(Vector2(319.99,239.99))==2 and Regions.cell(Vector2(320,240))==11,"region edge")

func observation_case() -> void:
	var camera=Observation.new()
	var render=RenderLOD.new()
	render.enabled=true
	var rows:Array=[]
	for i in range(200):
		rows.append({"uuid":str(i),"pos":Vector2(500+i%10,300+i%5),"action":"cruise","health":100.0,"brooding":false,"spec":{"id":"neon_fish","shape":"fish","school":true,"scale":0.02}})
	var original:Array=rows.duplicate(true)
	var plan:Dictionary=render.plan(rows,{},camera,0.3)
	var ids:Dictionary={}
	for c in plan.individual:
		check(not ids.has(c.uuid),"unique sprite")
		ids[c.uuid]=true
	for school in plan.schools:
		for uid in school.ids:
			check(not ids.has(uid),"unique school member")
			ids[uid]=true
	check(ids.size()==200 and not plan.schools.is_empty() and rows==original,"aggregate preserves identities")
	rows[0].protected=true
	rows[1].favorite=true
	rows[2].companion_name="named"
	var protected_plan:Dictionary=render.plan(rows,{},camera,0.3)
	var individual_ids:Array=[]
	for c in protected_plan.individual:
		individual_ids.append(c.uuid)
	check(individual_ids.has("0") and individual_ids.has("1") and individual_ids.has("2"),"protected individuals remain separate")
	check(render.summary.individualSprites+render.summary.aggregatedSlots==render.summary.visibleSlots,"visible partition")
	rows=original.duplicate(true)
	check(camera.configure(Vector2(600,340),2.0),"zoom")
	var point:=Vector2(555,345)
	check(camera.to_world(camera.matrix()*point).is_equal_approx(point),"inverse observation")
	check(not camera.configure(Vector2.ZERO,0.0),"invalid zoom rejected")
	check(Observation.interpolated(Vector2(-640,100),Vector2(1920,100),0.5)==Vector2(1920,100),"wrap interpolation")
	var policy=LOD.new()
	policy.enabled=true
	check(policy.classify("a",Vector2(-300,200),false,false)==LOD.FAR,"far tier")
	check(policy.classify("a",Vector2(-230,200),false,false)==LOD.FAR,"hysteresis")
	check(policy.classify("a",Vector2(-300,200),true,false)==LOD.FULL,"urgent promotion")
	check(LOD.urgent({"health":100.0,"satiety":100.0},{},true,"natural"),"offscreen predation full")

func scheduler_case() -> void:
	var scheduler=Scheduler.new()
	var regions:Array[int]=[]
	var intervals:Array[int]=[]
	var last:Array[int]=[]
	for i in range(24):
		regions.append(i)
		intervals.append(2 if i%2==0 else 4)
		last.append(-1)
	# Full-rate urgent row shares a region with deferred rows, but must
	# never wait behind them.
	regions.append(23)
	intervals.append(1)
	var saturated:=false
	for tick in range(240):
		var selected:Array[bool]=scheduler.plan(tick,regions,intervals,tick==0)
		check(selected.size()==25 and selected[24],"urgent never deferred")
		for i in range(24):
			if selected[i]:
				if last[i]>=0:
					check(tick-last[i]<=intervals[i]+1,"bounded overdue service")
				last[i]=tick
			else:
				check(tick-last[i]<=intervals[i],"no lost due work")
		saturated=saturated or int(scheduler.last_stats.deferredRegions)>0
		if tick==119:
			var state:Dictionary=JSON.parse_string(JSON.stringify(scheduler.state(tick+1)))
			var restored=Scheduler.new()
			check(restored.restore(state),"scheduler JSON recovery")
			var malformed:Dictionary=state.duplicate(true)
			malformed.lastServiced[0]=tick+1
			check(not restored.restore(malformed),"future cursor refused")
			check(restored.state(tick+1)==scheduler.state(tick+1),"failed restore unchanged")
			scheduler=restored
	check(saturated,"soft budget saturation covered")

func budget_case() -> void:
	var rows:=Budget.blank()
	var stocks:Dictionary={}
	for key in Budget.STOCK_KEYS:
		stocks[key]=100.0
	Budget.add_demand(rows[0],["krill","krill","zoo"],20.0)
	Budget.add_demand(rows[23],["krill"],100.0)
	Budget.allocate(rows,stocks)
	for key in Budget.STOCK_KEYS:
		var total:=0.0
		var surplus:=0.0
		for row in rows:
			total+=float(row.allowance[key])
			surplus+=float(row.surplus[key])
			check(float(row.surplus[key])>=0.0 and float(row.surplus[key])<=float(row.allowance[key]),"nonnegative local allowance")
		check(absf(total-65.0)<0.000001 and surplus<=total+0.000001,"shared stock allowance not duplicated")
	check(rows[0].demand.krill==10.0 and rows[0].demand.zoo==10.0,"distinct diet stock options")
	check(rows[23].surplus.krill==0.0,"overloaded region denies recruitment surplus")
	for row in rows:
		check(row.surplus.krill==0.0,"global shortage cannot create local surplus")
	check(stocks.krill==100.0,"budget never debits stock")
	var dark:Dictionary=Budget.layer_weights(90.0,0.0,12.0,1.0)
	check(dark.phyto==0.0 and dark.seaweed==0.0 and dark.benthos>0.0,"dark layer producer limitation")
	var no_oxygen:Dictionary=Budget.layer_weights(35.0,1.0,12.0,0.0)
	for key in Budget.STOCK_KEYS:
		check(no_oxygen[key]==0.0,"hypoxic layer no new stock allowance")

func policy_fixture_case() -> void:
	var fixture:Dictionary=JSON.parse_string(FileAccess.get_file_as_string("res://data/scale_region_policy_fixture.json"))
	check(fixture.version==1,"regional policy fixture version")
	for example in fixture.cases:
		var rows:Array=[{"demand":{},"weights":{},"allowance":{},"surplus":{}},{"demand":{},"weights":{},"allowance":{},"surplus":{}}]
		for i in range(2):
			for key in Budget.STOCK_KEYS:
				rows[i].demand[key]=float(example.demand[i])
				rows[i].weights[key]=float(example.weights[i])
		var stocks:Dictionary={}
		for key in Budget.STOCK_KEYS:
			stocks[key]=float(example.stock)
		Budget.allocate(rows,stocks)
		for i in range(2):
			for key in Budget.STOCK_KEYS:
				check(absf(float(rows[i].allowance[key])-float(example.allowance[i]))<0.0000001,"golden allowance "+str(example.id))
				check(absf(float(rows[i].surplus[key])-float(example.surplus[i]))<0.0000001,"golden surplus "+str(example.id))

func regional_event_case() -> void:
	var lane=RegionEvents.new()
	lane.begin()
	var rows:Array=[]
	for i in range(96):
		rows.append({"pos":Vector2(12+i*71%1256,35+i*53%655),"amount":1.0})
	check(lane.rebuild_detritus(rows),"detritus index")
	for x in range(-640,1921,17):
		var p:=Vector2(x,240.0)
		var expected:Array[int]=[]
		var actual:Array[int]=[]
		for i in range(rows.size()):
			if p.distance_to(rows[i].pos)<32.0:
				expected.append(i)
		for i in lane.candidates(rows,p):
			if p.distance_to(rows[i].pos)<32.0:
				actual.append(i)
		check(actual==expected,"same ordered scavenge candidates")
	var creatures:Array=[]
	for i in range(100):
		creatures.append({"gut_waste":1.0,"next_excretion":10.0 if i%2==0 else 20.0})
	var due:Array[int]=lane.due_excretion(creatures,10.0)
	check(due.size()==50 and due[0]==0 and due[-1]==98,"excretion due order")
	check(lane.last_stats.deadlineBatches==4,"bounded due batches")
	# Duplicate UUIDs are rejected before mutation, even across batches.
	for i in range(creatures.size()):
		creatures[i].uuid=str(i)
	check(lane.prepare_excretion(creatures,due),"unique deadline admission")
	for i in due:
		var uid:String=creatures[i].uuid
		check(lane.claim("excretion",uid),"first claim")
		check(lane.complete_excretion(uid,i,1.0),"receipt exactly once")
	check(lane.deadline_complete(),"all due completed")
	check(lane.finish(),"deadline finalized")
	check(lane.totals.excretionReleased==50 and lane.totals.releasedMass==50.0,"receipt total")
	check(not lane.finish() and not lane.claim("excretion","0") and not lane.complete_excretion("0",0,1.0),"duplicate finalize and receipt rejected")
	check(lane.totals.excretionReleased==50,"no repeated aggregate receipt")
	lane.begin()
	creatures[2].uuid="0"
	check(not lane.prepare_excretion(creatures,due),"duplicate identity refused before work")
	lane.begin()
	check(lane.claim("excretion","0"),"next deadline permits new claim")
	var wake:Dictionary=LOD.wake_mask([0,23],[true,false])
	check(wake.has(0) and wake.has(9) and not wake.has(23),"wake halo bounds")

# Actual resource mutations, not a synthetic event counter test.
# Compare identical durable state through the existing ecology writer.
func regional_settlement_case() -> void:
	var a=Sim.new()
	check(a.setup(731,false),"event parity setup")
	a.world_ready=true
	a.life.set_mode("natural")
	a.ecology.predation_enabled=false
	a.ecology.territory_enabled=false
	a.ecology.balance.set_flags(4)
	var c:Dictionary=a._spawn_individual(a.bundled_region_specs["crab"],Vector2(319,650),1.0)
	if c.is_empty():
		check(false,"scavenger fixture")
		return
	a.ecology.add_waste(Vector2(321,650),3.0)
	a.ecology.balance.queue_waste(c,4.0,true,a.ecology)
	c.next_excretion=0.1
	# No scene population injection in this controlled fixture.
	var scenes=Scenes.new()
	var data:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(a,scenes),"",true,true))
	var b=Sim.new()
	check(b.setup(731,false),"event parity clone setup")
	if not Snapshot.restore(a,data) or not Snapshot.restore(b,data):
		check(false,"event parity baseline restore")
		return
	a.scale_lod_enabled=false
	b.scale_lod_enabled=true
	a.scale_region_budget_enabled=false
	b.scale_region_budget_enabled=false
	var observed_scavenge:=false
	var observed_excretion:=false
	for tick in range(100):
		a.ecology.step(a,0.2)
		b.ecology.step(b,0.2)
		observed_scavenge=observed_scavenge or int(b.ecology.region_events.last_stats.get("scavengeCommits",0))>0
		observed_excretion=observed_excretion or int(b.ecology.region_events.last_stats.get("excretionProcessed",0))>0
		check(not a.lifecycle_fault and not b.lifecycle_fault,"regional event transaction fault fence")
		check(a.ecology.region_events.last_stats.get("overflow",0)==0 and b.ecology.region_events.last_stats.get("overflow",0)==0,"regional fixture no fallback")
	var left:Dictionary=Snapshot.capture(a,scenes)
	var right:Dictionary=Snapshot.capture(b,scenes)
	for key in ["world","life","balance","ecology","territory","social","regionalEnvironment"]:
		check(left[key]==right[key],"regional event reference parity "+key)
	for sim in [a,b]:
		var gate:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
		check(bool(gate.passed),"regional strict six-pool gate "+JSON.stringify(gate))
	check(observed_scavenge and observed_excretion,"both real event paths exercised")
	var receipts:Dictionary=b.ecology.region_events.totals
	check(int(receipts.get("duplicateClaims",-1))==0 and int(receipts.get("excretionDue",-1))==int(receipts.get("excretionProcessed",-2)),"all due events executed once")
	check(is_equal_approx(float(receipts.get("scavengedMass",-1.0)),float(b.ecology.scavenged)),"regional scavenge receipt matches authoritative ledger")
	print("SCALE_EVIDENCE "+JSON.stringify({"case":"event_parity","passed":failures==0,"backend":str(int(b.native_motion.active())),"population":b.creatures.size(),"receipts":receipts,"gate":b.ecology.balance.six_pool_gate(b.creatures,b.ecology.nutrients,b.ecology.waste_total())}))

func living_lod_case() -> void:
	var sim=Sim.new()
	check(sim.setup(731,false),"living LOD setup")
	sim.world_ready=true
	sim.scale_lod_enabled=true
	sim.life.set_mode("natural")
	sim.life.time_scale=1
	sim.life.breeding_enabled=false
	sim.ecology.predation_enabled=false
	sim.ecology.territory_enabled=false
	sim.ecology.balance.set_flags(4)
	var whale:Dictionary=sim._spawn_individual(sim.bundled_region_specs["blue_whale"],Vector2(-550,200),1.0)
	var weed:Dictionary=sim._spawn_individual(sim.bundled_region_specs["seaweed"],Vector2(1000,675),1.0)
	var near:Dictionary=sim._spawn_individual(sim.bundled_region_specs["shark"],Vector2(1510,450),-1.0)
	var far:Dictionary=sim._spawn_individual(sim.bundled_region_specs["shark"],Vector2(1850,450),-1.0)
	if whale.is_empty() or weed.is_empty() or near.is_empty() or far.is_empty():
		check(false,"living LOD resident fixtures")
		return
	var ages:Dictionary={}
	var companions:Dictionary={}
	for c in sim.creatures:
		ages[c.uuid]=float(c.age_seconds)
		companions[c.uuid]=float(c.get("companion_seconds",0.0))
	var covered:Dictionary={}
	for tick in range(360):
		sim.tick()
		if sim.lifecycle_fault:
			check(false,"living LOD world fenced")
			return
		check(sim.scale_lod.tiers.get(whale.uuid)==LOD.FULL,"far breathing resident full cadence")
		for tier in sim.scale_lod.tiers.values():
			covered[str(tier)]=true
	check(covered.size()==4,"all four decision categories exercised")
	check(sim.scale_lod.clock_audit.get("passed",false) and int(sim.scale_lod.clock_audit.get("checkedTicks",0))==360,"runtime clock audit")
	var report:Dictionary=sim.region_status()
	check(report.regionalConstraints.valid and report.regionalConstraints.regions.size()==24,"capacity/resource constraints reported even with admission disabled")
	var lod_rows:int=0
	for row in report.regionLODStates:
		lod_rows+=int(row.full)+int(row.near)+int(row.far)+int(row.dormant)
	check(lod_rows==sim.creatures.size(),"regional tier identity count")
	check(sim.creatures.size()==4,"all four residents retained")
	check(absf(sim.life.clock+sim.life.accumulator-sim.elapsed)<0.00001,"life clock retains all fixed-step time")
	check(absf(sim.ecology.clock+sim.ecology.accumulator-sim.elapsed)<0.00001,"ecology clock retains all fixed-step time")
	for c in sim.creatures:
		check(absf(float(c.age_seconds)-float(ages[c.uuid])-sim.life.clock)<0.001,"dormant/remote resident ages")
		check(absf(float(c.get("companion_seconds",0.0))-float(companions[c.uuid])-sim.life.clock)<0.001,"companion clock continuous")
	var gate:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
	check(bool(gate.passed),"living LOD six-pool gate "+JSON.stringify(gate))
	print("SCALE_EVIDENCE "+JSON.stringify({"case":"living_lod","passed":failures==0,"backend":str(int(sim.native_motion.active())),"population":sim.creatures.size(),"tiers":covered.keys(),"clock":sim.scale_lod.clock_audit,"constraintsValid":report.regionalConstraints.valid,"gate":gate}))

func world_case() -> void:
	var a=Sim.new()
	check(a.setup(81),"reference setup")
	var scene=Scenes.new()
	scene.start(a)
	var data:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(a,scene),"",true,true))
	var b=Sim.new()
	check(b.setup(81,false),"clone setup")
	check(Snapshot.restore(b,data),"layout restore")
	check(a.region_index.membership()==b.region_index.membership(),"layout membership restored")
	var legacy:Dictionary=data.duplicate(true)
	legacy.world.erase("regionLayout")
	legacy.world.erase("regionRuntime")
	check(Snapshot.restore(b,legacy),"legacy schema-1 restore")
	var broken:Dictionary=data.duplicate(true)
	broken.world.regionLayout.columns=9
	check(not Snapshot.restore(b,broken),"reject unsupported layout")
	var bad_runtime:Dictionary=data.duplicate(true)
	bad_runtime.world.regionRuntime.lastServiced[0]=int(bad_runtime.world.regionRuntime.tick)
	check(not Snapshot.restore(b,bad_runtime),"reject invalid region runtime")
	# Compare two restored worlds; no initialization differences or camera
	# writes to the simulation. Full life/resource/identity state is checked.
	check(Snapshot.restore(a,data) and Snapshot.restore(b,data),"same baseline")
	var camera=Observation.new()
	var render=RenderLOD.new()
	render.enabled=true
	for tick in range(180):
		a.tick()
		b.tick()
		camera.configure(Vector2(640+float(tick%20)*10,360),2.0 if tick%2==0 else 4.0)
		render.plan(b.creatures,{},camera,0.4)
		if tick%30==0:
			check(not a.lifecycle_fault and not b.lifecycle_fault,"world not fenced")
	var left:Dictionary=Snapshot.capture(a,scene)
	var right:Dictionary=Snapshot.capture(b,scene)
	for key in ["world","life","balance","ecology","social","territory","regionalEnvironment"]:
		check(left[key]==right[key],"camera independent "+key)
	check(a.region_index.membership()==b.region_index.membership(),"same spatial membership")

func event_case() -> void:
	var pipeline=Pipeline.new()
	for i in range(128):
		pipeline.capture_event({"type":"creature.feed","uuid":str(i)})
	pipeline.capture_event({"type":"creature.life.death","uuid":"urgent"})
	check(pipeline.events.size()==128 and pipeline.events[-1].uuid=="urgent","priority visual event replaces ordinary")
	check(pipeline.omitted_visual_events==1 and pipeline.omitted_priority_events==0,"visual omission accounting")
	for i in range(1,pipeline.events.size()):
		check(pipeline.events[i-1].visualSequence<pipeline.events[i].visualSequence,"ordered visual sequence")

func _initialize() -> void:
	policy_fixture_case()
	regional_event_case()
	regional_settlement_case()
	living_lod_case()
	scheduler_case()
	budget_case()
	spatial_case()
	event_case()
	observation_case()
	world_case()
	print("SCALE spatial/observation/conservation: PASS" if failures==0 else "SCALE failures: %d"%failures)
	quit(0 if failures==0 else 1)
