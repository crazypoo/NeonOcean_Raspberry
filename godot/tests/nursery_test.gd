extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Life=preload("res://core/life_engine.gd")
const Bootstrap=preload("res://core/world_bootstrap.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
var failures:=0
func check(ok:bool,label:String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(77,false)
	var scenes=Scenes.new()
	var request={"schemaVersion":1,"requestId":"00000000-0000-4000-8000-000000000001","modeRevision":0,"lifetimeRevision":0,"config":{"catalogVersion":1,"oceanId":"southern","biomeId":"southern_ice","mode":"pet","timeScale":365,"acceptProvisional":true}}
	check(Bootstrap.generate(sim,scenes,request),"generate ice")
	sim.world_ready=true
	var h=sim.ecology.habitat
	var parents:Array[Dictionary]=[]
	for c in sim.creatures:
		if c.spec.id=="emperor_penguin":
			parents.append(c)
	check(parents.size()>=2,"penguin parents")
	if parents.size()<2:
		quit(1)
		return
	var a:Dictionary=parents[0]
	var b:Dictionary=parents[1]
	a.sex="female"
	b.sex="male"
	check(Life.breeding_habitat(a,sim.ecology),"valid ice platform")
	h.sea_ice=0.30
	var platform:Vector2=h.ice_rest_target(a)
	check(h.ice_rest_available(a) and not h.nursery_for(a.spec,"ice"),"rest before breeding ice threshold")
	check(h.nursery_air(a,platform) and h.ice_collision_y(a,platform)==h.SURFACE_Y,"rest platform air and collision agree")
	a.air_seconds=40.0
	h.air_step(a,platform,1.0,false)
	check(a.air_seconds==0.0,"resting animal breathes")
	var swimmer:Dictionary={"spec":{"id":"orca","shape":"orca"}}
	check(h.ice_collision_y(swimmer,Vector2(640.0,h.SURFACE_Y))>h.SURFACE_Y+14.0,"swimmer blocked under solid ice")
	check(h.ice_collision_y(swimmer,Vector2(320.0,h.SURFACE_Y))==h.SURFACE_Y,"swimmer may use opening")
	h.event="storm"
	check(not h.ice_rest_available(a) and not h.nursery_air(a,platform),"storm closes rest platform")
	h.event=""
	h.sea_ice=0.0
	check(not Life.breeding_habitat(a,sim.ecology),"melt blocks conception")
	h.sea_ice=0.8
	sim.life.start_brood(sim,a,b,1)
	check(sim.life.broods.size()==1,"reserve ice brood")
	if sim.life.broods.is_empty():
		quit(1)
		return
	# Observe the internal row across ticks; edits still use the gateway.
	var brood:Dictionary=sim.life._broods[0]
	a.pos=Vector2(400,400)
	check(not sim.life.nursery_goal(a,sim.ecology).is_empty(),"seek nesting platform")
	sim.life.breeding_enabled=false
	sim.life.step(sim)
	check(not brood.laid,"no underwater laying")
	a.pos=h.nursery_target("ice")
	sim.life.step(sim)
	check(brood.laid,"lay on platform")
	h.sea_ice=0.0
	sim.life.update_brood_field(0,"remaining_biological",0.0)
	var count:int=sim.creatures.size()
	sim.life.step(sim)
	check(sim.creatures.size()==count,"melt pauses hatch")
	check(brood.has("blocked_since") and brood.blocked_reason=="nursery_unavailable","explicit nursery wait state")
	var data:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,scenes)))
	var restored=Sim.new()
	restored.setup(77,false)
	check(Snapshot.restore(restored,data),"nest restore")
	if not restored.life.broods.is_empty():
		var waiting:Dictionary=restored.life.broods[0]
		check(waiting.get("blocked_since",-1)==brood.blocked_since,"waiting timer survives restore")
		var reserved:int=restored.life.reserved_count()
		var lost_count:int=waiting.count
		restored.life.clock=float(waiting.blocked_since)+Life.BROOD_BLOCK_LIMIT
		restored.ecology.habitat.sea_ice=0.0
		restored.life.step(restored)
		check(restored.life.broods.is_empty() and restored.life.reserved_count()==reserved-lost_count,"bounded blocked brood releases reservations")
		check(restored.life.events.any(func(e:Dictionary)->bool: return e.type=="creature.life.brood_loss" and e.count==lost_count),"explicit brood loss event")

	h.sea_ice=0.8
	sim.life.step(sim)
	check(sim.creatures.size()==count+1,"hatch after ice returns")
	# Separate controlled natural-mode fixture for male incubation. Preserve
	# pet-mode legacy behavior tested above and avoid a months-long gestation.
	var natural=Sim.new()
	natural.setup(78,false)
	var ns=Scenes.new()
	check(Bootstrap.generate(natural,ns,request),"natural incubation fixture")
	natural.world_ready=true
	var nh=natural.ecology.habitat
	var np:Array[Dictionary]=[]
	for c in natural.creatures:
		if c.spec.id=="emperor_penguin":
			np.append(c)
	check(np.size()>=2,"male incubation parents")
	if np.size()>=2:
		var female:Dictionary=np[0]
		var male:Dictionary=np[1]
		female.sex="female"
		male.sex="male"
		# First reserve in compatibility mode, then exercise the exact
		# natural handoff state machine without depending on stock calibration.
		nh.sea_ice=0.8
		natural.life.start_brood(natural,female,male,1)
		check(natural.life.broods.size()==1,"incubation reservation fixture")
		if not natural.life.broods.is_empty():
			natural.life.set_mode("natural")
			natural.life.breeding_enabled=false
			var egg:Dictionary=natural.life._broods[0]
			natural.life.update_brood_field(0,"incubator",male.uuid)
			male.brooding=true
			female.pos=nh.nursery_target("ice")
			male.pos=Vector2(400,400)
			natural.life.step(natural)
			check(not egg.laid and not natural.life.nursery_goal(male,natural.ecology).is_empty(),"male must reach egg platform")
			male.pos=nh.nursery_target("ice")
			natural.life.step(natural)
			check(egg.laid and egg.carrier==male.uuid and male.brooding and not female.brooding,"male takes over incubation")
			male.health=0.0
			natural.life.step(natural)
			check(natural.life.broods.is_empty() and natural.life.reserved_count()==0,"incubator death releases egg reservation")
	print("nursery regression: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
