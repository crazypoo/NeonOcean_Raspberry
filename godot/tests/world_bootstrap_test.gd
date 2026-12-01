extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Bootstrap=preload("res://core/world_bootstrap.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
var failures:=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func _initialize() -> void:
	var sim=Sim.new()
	check(sim.setup(42,false),"empty setup")
	var scenes=Scenes.new()
	scenes.start(sim)
	scenes.poll(2.0)
	sim.tick()
	check(sim.creatures.is_empty() and sim.life.lineage.is_empty() and sim.elapsed==0.0,"no implicit generation or simulation")
	check(sim.drop_food(500)==0,"feeding blocked")
	var r={"schemaVersion":1,"requestId":"00000000-0000-4000-8000-000000000001","modeRevision":0,"lifetimeRevision":0,"config":{"catalogVersion":1,"oceanId":"pacific","biomeId":"pacific_reef","mode":"pet","timeScale":30,"acceptProvisional":true}}
	var bad: Dictionary=r.duplicate(true)
	bad.config.biomeId="unknown_biome"
	check(not Bootstrap.generate(sim,scenes,bad) and sim.creatures.is_empty(),"unsupported biome rejected")
	var over:Dictionary=r.duplicate(true)
	over.config.initialCount=200
	check(not Bootstrap.generate(sim,scenes,over) and sim.creatures.is_empty(),"uncertified initial count refused")
	var expanded=Sim.new()
	check(expanded.setup(42,false),"expanded setup")
	var request:Dictionary=r.duplicate(true)
	request.config.initialCount=80
	check(Bootstrap.generate(expanded,Scenes.new(),request),"explicit bounded 80-slot plan")
	check(expanded.creatures.size()==80 and expanded.life.available(expanded)==20 and expanded.bootstrap_config.initialCount==80,"birth reserve and exact count")
	check(Bootstrap.generate(sim,scenes,r),"explicit regional starter")
	check(not sim.world_ready and sim.creatures.size()==58 and sim.life.time_scale==30,"generation remains fenced until durable save")
	check(not Bootstrap.generate(sim,scenes,r),"duplicate generation denied")
	var raw: Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,scenes)))
	var restored=Sim.new()
	restored.setup(12,false)
	check(Snapshot.restore(restored,raw) and restored.world_ready,"committed world restores")
	check(restored.creatures.size()==58 and restored.bootstrap_config.requestId==r.requestId and restored.life.time_scale==30,"identity and configuration survive")
	restored.introduce_combat_species()
	check(restored.creatures.size()==58,"legacy automatic founders blocked")
	print("bootstrap regression: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
