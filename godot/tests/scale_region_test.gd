extends SceneTree
const Regions=preload("res://core/region_index.gd")
const Observation=preload("res://render/observation_window.gd")
const RenderLOD=preload("res://render/scale_render_lod.gd")
const LOD=preload("res://core/scale_lod.gd")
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
	check(Snapshot.restore(b,legacy),"legacy schema-1 restore")
	var broken:Dictionary=data.duplicate(true)
	broken.world.regionLayout.columns=9
	check(not Snapshot.restore(b,broken),"reject unsupported layout")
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
	spatial_case()
	event_case()
	observation_case()
	world_case()
	print("SCALE spatial/observation/conservation: PASS" if failures==0 else "SCALE failures: %d"%failures)
	quit(0 if failures==0 else 1)
