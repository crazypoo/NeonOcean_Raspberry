extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Observe=preload("res://render/observation_window.gd")
var failed:bool=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)
func _initialize() -> void:
	var origin=Sim.new()
	if not origin.setup(717,false):
		quit(1)
		return
	origin.world_ready=true
	origin.life.set_mode("natural")
	origin.life.breeding_enabled=false
	origin.habitat_policy="free"
	var spec:Dictionary=origin.bundled_region_specs["neon_fish"]
	for i in range(4):
		if origin._register_individual(spec,Vector2(300+i*80,300),1.0).is_empty():
			quit(1)
			return
	check(origin.region_index.sync(origin.creatures),"initial region membership")
	var opening:Dictionary=Snapshot.capture(origin,Scenes.new())
	var diagnosis:Dictionary={}
	var a=Snapshot.prepare(origin,opening,false,diagnosis)
	var b=Snapshot.prepare(origin,opening,false,diagnosis)
	if a==null or b==null:
		check(false,"paired restore "+str(diagnosis))
		quit(1)
		return
	a.life.breeding_enabled=false
	b.life.breeding_enabled=false
	a.ecology.balance.migration_enabled=false
	b.ecology.balance.migration_enabled=false
	var camera=Observe.new()
	b.ocean_event.connect(camera.offer_event)
	var uid:String=str(b.creatures[0].uuid)
	for i in range(600):
		if i%100==0:
			camera.follow(uid)
		elif i%100==25:
			camera.automatic()
		elif i%100==50:
			camera.map_jump(Vector2(150,70),Rect2(0,0,200,100))
		if i%100==30:
			camera.set_child_filter(true)
		elif i%100==80:
			camera.set_child_filter(false)
		a.tick()
		b.tick()
		if i==200:
			camera.suspend_presentation()
		if i<200 or i>=400:
			camera.sample(b.creatures,0.1)
			camera.distribution(b.creatures)
		if i%100==99:
			var left:Dictionary=Snapshot.capture(a,Scenes.new())
			var right:Dictionary=Snapshot.capture(b,Scenes.new())
			check(left.world.creatures==right.world.creatures,"resident trajectory at "+str(i))
			check(left.world.rng==right.world.rng and left.life==right.life,"life RNG/events at "+str(i))
			check(left.ecology==right.ecology,"ecology state at "+str(i))
			check(a.graph_consistent() and b.graph_consistent() and not a.lifecycle_fault and not b.lifecycle_fault,"graph consistency")
			if failed:
				break
	if not failed:
		print("OBSERVE paired ecology trajectory: PASS")
	quit(1 if failed else 0)
