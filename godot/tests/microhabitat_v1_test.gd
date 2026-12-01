extends SceneTree
const Micro = preload("res://core/microhabitat_v1.gd")
const Sim = preload("res://core/ocean_simulation.gd")
const Sense = preload("res://core/micro_perception.gd")
const Decisions = preload("res://core/micro_decisions.gd")
const Runtime = preload("res://core/micro_runtime.gd")
var failures: int = 0

func check(ok: bool, label: String) -> void:
	if not ok:
		failures += 1
		push_error(label)

func _initialize() -> void:
	var scene: Dictionary = {"id":"fixture","decorations":[{"id":"rock","kind":"rock","x":0.5,"y":0.5,"radius":25.0},{"id":"cave","kind":"cave","x":0.2,"y":0.8,"radius":80.0}]}
	var layout: Dictionary = Micro.geometry(scene)
	check(not layout.is_empty() and layout.features.size()==2,"geometry projection")
	check(Micro.geometry({"id":"empty","decorations":[]}).features.is_empty(),"old empty scene")
	check(Micro.geometry({"id":"invalid","decorations":[{"id":"x","kind":"unknown"}]}).is_empty(),"invalid geometry")
	check(Micro.adjacent(0,1) and Micro.adjacent(0,8) and not Micro.adjacent(7,8) and not Micro.adjacent(-1,0),"region adjacency")
	check(Micro.blocked(layout,Vector2(500,360),Vector2(780,360)),"rock occlusion")
	check(not Micro.blocked(layout,Vector2(500,300),Vector2(780,300)),"clear path")
	check(Micro.shelter_candidates(layout,Vector2(200,576),10.0,100.0).has("cave"),"small animal shelter")
	check(Micro.shelter_candidates(layout,Vector2(200,576),30.0,100.0).is_empty(),"large animal denied")
	var candidates: Array = [{"uuid":"behind","pos":Vector2(780,360)},{"uuid":"visible","pos":Vector2(600,300)},{"uuid":"rear","pos":Vector2(450,360)},{"uuid":"far","pos":Vector2(950,360)}]
	var bright: Dictionary = Micro.visual_observations(layout,Vector2(500,360),Vector2.RIGHT,300.0,PI/3.0,1.0,candidates)
	check(bright.visible.size()==1 and bright.visible[0].uuid=="visible","bounded view and obstruction")
	var dark: Dictionary = Micro.visual_observations(layout,Vector2(500,360),Vector2.RIGHT,300.0,PI/3.0,0.0,candidates)
	check(dark.visible.is_empty(),"low light")
	var many: Array = []
	for i in range(200):
		many.append({"uuid":str(i),"pos":Vector2(600,300)})
	var budget: Dictionary = Micro.visual_observations(layout,Vector2(500,360),Vector2.RIGHT,300.0,PI/3.0,1.0,many)
	check(budget.checked==32 and budget.saturated,"explicit candidate saturation")
	var signed_scenes: Array = JSON.parse_string(FileAccess.get_file_as_string("res://data/scenes.json"))
	for signed_scene in signed_scenes:
		check(not Micro.geometry(signed_scene).is_empty(),"legacy signed scene radius zero: "+str(signed_scene.id))
	check(not Micro.blocked(layout,Vector2(500,300),Vector2(780,300),1.0),"clear body path")
	check(not Micro.reachable(layout,Vector2(500,360),Vector2(780,360),1.0),"blocked movement")
	var detour: Dictionary = Micro.detour(layout,Vector2(500,360),Vector2(780,360),1.0)
	check(not detour.is_empty() and not Micro.blocked(layout,Vector2(500,360),detour.position,1.0) and not Micro.blocked(layout,detour.position,Vector2(780,360),1.0),"verified obstacle detour")
	check(Micro.reachable(layout,Vector2(500,300),Vector2(550,300),1.0),"local route")
	var two: Dictionary = scene.duplicate(true)
	two.decorations.append({"id":"rock2","kind":"rock","x":0.65,"y":0.5,"radius":0.0})
	var two_layout: Dictionary = Micro.geometry(two)
	var full_route: Dictionary = Micro.route(two_layout,Vector2(500,360),Vector2(950,360),3.0)
	check(not full_route.is_empty(),"multi-obstacle A*")
	if not full_route.is_empty():
		var prior: Vector2 = Vector2(500,360)
		for waypoint in full_route.waypoints:
			check(not Micro.blocked(two_layout,prior,waypoint,3.0),"all route edges validated")
			prior=waypoint
		check(prior==Vector2(950,360),"route reaches target")
	var reef: Dictionary = Micro.geometry({"id":"reef","decorations":[{"id":"coral","kind":"coral","x":0.5,"y":0.5,"radius":0.0}]})
	check(reef.features[0].obstacles.size()==5,"reef stems and interior gaps")
	check(Sense.profile({"id":"blue_whale","shape":"whale"}).rangeUnit=="logicalPixel","scientific unit distinction")
	var all_specs: Array = JSON.parse_string(FileAccess.get_file_as_string("res://data/species.json"))
	for spec in all_specs:
		var cfg: Dictionary = Sense.profile(spec)
		check(cfg.speciesEvidence in ["species_qualitative","group_qualitative"] and not cfg.sourceIds.is_empty() and cfg.rangeEvidence=="game_approximation","catalog qualitative evidence "+str(spec.id))
	check(Sense.profile({"id":"emperor_penguin","shape":"seal"}).classification=="penguin","taxonomy not rendering shape")
	check(Sense.profile({"id":"sea_otter","shape":"seal"}).classification=="other_mammal","otter distinct from pinniped")
	check(Sense.profile({"id":"oceanic_manta","shape":"fish"}).classification=="filter_fish","ray not teleost")
	check(Sense.profile({"id":"marine_diatoms","shape":"phyto"}).visualRange==0.0,"algae no target vision")
	check(Sense.profile({"id":"tube_worm","shape":"coral"}).targetObservationPolicy=="local_response_only","tube worm local evidence only")
	check(Sense.profile({"id":"custom_shark","shape":"shark"}).speciesEvidence=="unreviewed_custom","custom no invented evidence")
	check(Decisions.shelter(layout,Vector2(200,576),10.0,100.0,{"cave":8})=="","occupied shelter")
	check(Decisions.shelter(layout,Vector2(200,576),10.0,100.0,{})=="cave","available shelter")
	check(not Decisions.contact_possible(layout,Vector2(600,360),Vector2(680,360),100.0,1.0),"rock blocks contact")
	check(Decisions.contact_possible(layout,Vector2(500,300),Vector2(520,300),30.0,1.0),"clear physical contact")
	var options: Array = [{"position":Vector2(510,300),"quality":0.4,"resource":0.1},{"position":Vector2(530,300),"quality":0.4,"resource":0.9}]
	check(Decisions.choose(layout,Vector2(500,300),1.0,options,"forage").position==Vector2(530,300),"observed food preference")
	var sense = Sense.new()
	var rows: Array = [{"uuid":"a","pos":Vector2(500,300),"vel":Vector2.ZERO},{"uuid":"b","pos":Vector2(530,300),"vel":Vector2(20,0),"color":Color.WHITE}]
	check(sense.begin(1,0.0,rows,layout),"sense opening")
	check(sense.emit_perception_signal("b","chemical",1.0),"bounded signal")
	check(sense.query("a",{"id":"marine_diatoms","shape":"phyto"},Vector2.RIGHT,1.0,1.0,Color.BLACK,Vector2.ZERO,7).observations.is_empty(),"non-animal target queries disabled")
	var observed: Dictionary = sense.query("a",{"id":"shark","shape":"shark"},Vector2.RIGHT,1.0,1.0,Color.BLACK,Vector2.ZERO,7)
	check(not observed.observations.is_empty(),"visual and signal observations")
	var used: int = sense.stats().used
	check(sense.query("a",{"id":"shark","shape":"shark"},Vector2.RIGHT,1.0,1.0,Color.BLACK,Vector2.ZERO,7)==observed and sense.stats().used==used,"same frame cached")
	check(sense.begin(1,6.0,[rows[0]],layout),"next frame")
	check(sense.query("a",{"id":"shark","shape":"shark"},Vector2.RIGHT,1.0,1.0,Color.BLACK,Vector2.ZERO,7).observations.is_empty(),"expired or removed target")
	var dense: Array = []
	for i in range(200):
		dense.append({"uuid":str(i),"pos":Vector2(500+float(i%10),300+float(i)/10.0)})
	check(sense.begin(2,7.0,dense,layout),"200 row index")
	for i in range(200):
		sense.query(str(i),{"id":"fish","shape":"fish"},Vector2.RIGHT,1.0,1.0,Color.BLACK,Vector2.ZERO,7)
	check(sense.stats().used<=6400,"global frame budget")
	var authored_scene: Dictionary = scene.duplicate(true)
	authored_scene["schemaVersion"]=2
	authored_scene["microhabitat"]={"version":1,"substrates":[{"region":19,"kind":"sand"}],"shelters":[{"id":"cave","entrance":5,"slots":1}]}
	var authored_layout: Dictionary = Micro.geometry(authored_scene)
	check(not authored_layout.is_empty() and authored_layout.substrates[19]=="sand","authored substrate metadata")
	check(Micro.shelter_candidates(authored_layout,Vector2(200,576),10.0,100.0).is_empty(),"authored entrance")
	check(Decisions.shelter(authored_layout,Vector2(200,576),3.0,100.0,{"cave":1})=="","authored shelter capacity")
	var admission=Runtime.new()
	admission.layout=authored_layout
	check(admission.reserve_shelter("cave","resident_a",3.0),"first reservation")
	check(not admission.reserve_shelter("cave","resident_b",3.0),"same capacity reserved atomically")
	admission.release_reservation("resident_a")
	check(admission.reserve_shelter("cave","resident_b",3.0),"release and reacquire")
	check(not admission.reserve_shelter("cave","resident_c",8.0),"size rejected")
	authored_scene.microhabitat.substrates.append({"region":19,"kind":"rock"})
	check(Micro.geometry(authored_scene).is_empty(),"duplicate substrate rejected")
	var sim = Sim.new()
	check(sim.setup(42),"simulation setup")
	check(sim.ecology.habitat.configure("pacific_reef"),"habitat setup")
	var before: Dictionary = sim.ecology.habitat.state()
	var mass: float = sim.ecology.nutrients
	var upper: Dictionary = Micro.sample(sim,layout,Vector2(100,100))
	var lower: Dictionary = Micro.sample(sim,layout,Vector2(100,680))
	check(not upper.is_empty() and not lower.is_empty(),"canonical sample")
	check(float(upper.depthMeters)<=float(lower.depthMeters) and float(upper.lightIndex)>=float(lower.lightIndex),"depth and light")
	check(sim.ecology.habitat.state()==before and sim.ecology.nutrients==mass,"read only owner and clock")
	if failures==0:
		print("MICRO derived spatial and environmental fixture: PASS")
	quit(0 if failures==0 else 1)
