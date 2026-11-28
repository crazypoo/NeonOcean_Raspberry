extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Quality=preload("res://core/quality_controller.gd")
var failures:=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func _initialize() -> void:
	var quality=Quality.new()
	for i in range(3):
		quality.observe(25.0)
	check(quality.tier==1,"quality downshift")
	for i in range(3):
		quality.observe(25.0)
	check(quality.tier==0 and quality.target_fps()==30,"low quality fallback")
	for i in range(8):
		quality.observe(30.0)
	check(quality.tier==1,"quality recovery hysteresis")
	quality.cycle()
	check(not quality.automatic and quality.tier==0,"manual override")
	for i in range(20):
		quality.observe(120.0)
	check(quality.tier==0,"manual remains stable")
	var sim=Sim.new()
	sim.setup(17)
	var spec: Dictionary=sim.creatures[0].spec.duplicate(true)
	spec.id="stress_fish"
	spec.count=100
	sim.apply_installed_species({"stress_fish":spec})
	check(sim.creatures.size()==100,"capacity populated")
	var started:=Time.get_ticks_msec()
	for i in range(3600):
		if i%15==0:
			sim.drop_food(float(i%1200),32,"flake")
		sim.tick()
		if i%60==0:
			check(sim.creatures.size()+sim.life.reserved_count()<=100,"population bound")
			check(sim.foods.size()<=180 and sim.ecology.detritus.size()<=96,"particle bounds")
			check(sim.life.events.size()<=512 and sim.ecology.social.relations.size()<=768,"history bounds")
			check(sim.life.lineage.size()<=4096,"lineage bound")
			for c in sim.creatures:
				check(Vector2(c.pos).is_finite() and Vector2(c.vel).is_finite(),"finite movement")
	print("stress 3600 ticks elapsed ms: ",Time.get_ticks_msec()-started)
	print("quality and stress tests: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
