extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
var failed:=false
func check(ok: bool,label: String) -> void:
	if not ok:
		failed=true
		push_error(label)
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(42)
	var scenes=Scenes.new()
	scenes.start(sim)
	var counts: Dictionary={}
	var sexual_births:=0
	var started:=Time.get_ticks_msec()
	sim.ocean_event.connect(func(event: Dictionary):
		counts[event.type]=int(counts.get(event.type,0))+1)
	# Full motion, food web, life and territory from unmodified default population.
	# No manual placement, age, sex, feeding, satiety, or cooldown overrides.
	for i in range(9000):
		sim.tick()
		if i%300==0:
			check(sim.creatures.size()+sim.life.reserved_count()<=100,"population/reservation bound")
			check(sim.life.deaths==0,"pet mode nonlethal")
	for c in sim.creatures:
		if c.parents.size()==2:
			sexual_births+=1
	print("default ecology 300s: births=",sim.life.births," sexual offspring=",sexual_births," claims=",counts.get("creature.territory.claim",0)," clashes=",sim.ecology.territory.clashes," courtships=",counts.get("creature.life.courtship",0)," population=",sim.creatures.size()," elapsed ms=",Time.get_ticks_msec()-started)
	# At 1x biological gestation, five minutes cannot produce a new sexual
	# generation. The dedicated life test covers actual brood completion.
	check(sexual_births==0,"no implausibly fast sexual births at real scale")
	check(sim.ecology.territory.clashes>0,"default world naturally resolves territory clash")
	check(counts.get("creature.life.courtship",0)>0,"default world courtship")
	print("autonomous ecology: ","FAIL" if failed else "PASS")
	quit(1 if failed else 0)
