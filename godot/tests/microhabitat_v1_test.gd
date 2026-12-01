extends SceneTree
const Micro = preload("res://core/microhabitat_v1.gd")
const Sim = preload("res://core/ocean_simulation.gd")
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
	check(Micro.reachable(layout,Vector2(500,300),Vector2(550,300),1.0),"local route")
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
