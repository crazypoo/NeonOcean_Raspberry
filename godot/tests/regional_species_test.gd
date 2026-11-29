extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Catalog=preload("res://core/ocean_catalog.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const SceneEngine=preload("res://core/scene_engine.gd")
const Regional=preload("res://core/ecobalance.gd")
const Geometry=preload("res://render/creature_geometry.gd")
var failures:=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func _initialize() -> void:
	var sim=Sim.new()
	check(sim.setup(42),"default setup")
	check(sim.creatures.size()==80,"legacy defaults unchanged")
	var defs: Dictionary=sim.population_definitions()
	check(defs.size()==120 and Regional.REGIONAL_PROFILES.size()==94,"regional resource count")
	for sid in Regional.REGIONAL_PROFILES:
		check(defs.has(sid) and int(defs[sid].count)==0,"optional "+sid)
		check(sim.life.REAL_AGE.has(sid),"life "+sid)
		check(sim.ecology.REGIONAL_DIET.has(sid),"diet "+sid)
		check(Regional.REGIONAL_STOCK_DIET.has(sid),"stock "+sid)
		var fresh=Sim.new()
		fresh.setup(42,false)
		var spec: Dictionary=defs[sid].duplicate(true)
		var geometry=Geometry.new()
		check(not geometry.generate(Geometry.visual_key(spec),0.4,2.0).is_empty(),"render "+sid)
		var p: Array=Regional.REGIONAL_PROFILES[sid]
		fresh.ecology.temperature=(float(p[3])+float(p[4]))*0.5
		var c: Dictionary=fresh._spawn_individual(spec,Vector2(640,(float(spec.min_y)+float(spec.max_y))*0.5),1.0)
		check(c.uuid.length()==36 and c.age_seconds>0 and c.spec.id==sid,"identity "+sid)
		check(fresh.life.profile(c)[2]>fresh.life.profile(c)[1],"life stages "+sid)
		fresh.world_ready=true
		fresh.tick()
		var scenes=SceneEngine.new()
		var captured: Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(fresh,scenes)))
		var restored=Sim.new()
		restored.setup(44,false)
		check(Snapshot.restore(restored,captured) and restored.creatures.size()==1,"snapshot "+sid)
		if restored.creatures.size()==1:
			check(restored.creatures[0].uuid==c.uuid and restored.creatures[0].spec==c.spec,"identity and spec restore "+sid)
		check(fresh.regional_available(sid),"temperature midpoint "+sid)
		fresh.ecology.temperature=float(p[4])+1.0
		check(not fresh.regional_available(sid),"temperature rejection "+sid)
	var catalog=Catalog.new()
	check(catalog.load_catalog(),"catalog")
	sim.bootstrap_config={"config":{"biomeId":"atlantic_reef"}}
	sim.ecology.temperature=27.0
	check(sim.regional_available("atlantic_goliath_grouper"),"regional match")
	check(not sim.regional_available("seychelles_anemonefish"),"regional mismatch")
	check(not sim.regional_available("antarctic_krill"),"polar mismatch")
	print("regional species: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
