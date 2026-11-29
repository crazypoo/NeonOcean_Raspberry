extends SceneTree
## Reduced-cadence resource/life/territory soak. This deliberately does not run
## 30-Hz movement, so it is NOT equivalent to a physical real-time soak.
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Persistence=preload("res://core/persistence.gd")
var failed:=false
func check(ok: bool,label: String) -> void:
	if not ok:
		failed=true
		push_error(label)
func _initialize() -> void:
	var days:=7
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--days="):
			days=int(arg.trim_prefix("--days="))
	if days not in [1,7,30]:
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
	sim.ecology.balance.set_flags(5)
	var b=sim.ecology.balance
	var initial_count:int=sim.creatures.size()
	for frame in range(9000):
		sim.tick()
	check(sim.creatures.size()+sim.life.reserved_count()<=100,"full motion 300 seconds capacity")
	for step in range(days*8640):
		sim.ecology.step(sim,10.0)
		for second in range(10):
			sim.life.step(sim)
		if step%360==359:
			check(sim.creatures.size()+sim.life.reserved_count()<=100,"capacity and reservations")
			check(sim.life.lineage.size()+sim.life.reserved_count()<=4096,"active lineage limit")
			for key in b.stocks:
				check(is_finite(float(b.stocks[key])) and float(b.stocks[key])>=0.0 and float(b.stocks[key])<=1000.0,"finite bounded stock")
			print(JSON.stringify({"hour":int((step+1)/360),"population":sim.creatures.size(),"species":b.population(sim).size(),"births":sim.life.births,"deaths":sim.life.deaths,"deathCauses":b.deaths,"immigrants":b.immigrants,"quality":sim.ecology.quality,"oxygen":sim.ecology.oxygen,"nutrients":sim.ecology.nutrients,"stocks":b.stocks}))
			check(not sim.creatures.is_empty(),"open natural ecology must retain life")
			if step<3*360:
				check(int(b.deaths.get("hypoxia",0))<=int(initial_count*0.25),"no startup mass hypoxia under default open surface policy")
			check(persistence.flush(),"durable checkpoint and archive")
			if failed:
				break
		if step%8640==8639:
			print(JSON.stringify({"day":int((step+1)/8640),"population":sim.creatures.size(),"species":b.population(sim).size(),"births":sim.life.births,"deaths":sim.life.deaths,"lineage":sim.life.lineage.size(),"immigrants":b.immigrants,"stockImported":b.stock_imported,"stocks":b.stocks,"oxygen":sim.ecology.oxygen,"quality":sim.ecology.quality,"nutrients":sim.ecology.nutrients}))
	check(sim.life.deaths>0,"natural deaths observed")
	check(sim.life.births>0,"natural births observed")
	check(b.population(sim).size()>=13,"retain at least half of initial species under open policy")
	check(b.production>0.0 and b.consumed>0.0,"production and consumption")
	print("reduced cadence natural ecology soak: ","FAIL" if failed else "PASS")
	quit(1 if failed else 0)
