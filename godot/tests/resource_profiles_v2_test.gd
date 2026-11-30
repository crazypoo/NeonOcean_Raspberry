extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Life=preload("res://core/life_engine.gd")
const Habitat=preload("res://core/regional_environment.gd")
var failures:=0
func check(ok:bool,label:String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(42,false)
	sim.world_ready=true
	var spec:Dictionary=sim.population_definitions()["neon_fish"].duplicate(true)
	spec.id="authored_v2"
	spec.count=0
	spec.lifecycle={"maturityDays":30,"lifespanDays":365,"gestationDays":3,"interBirthDays":30}
	spec.reproduction={"kind":"egg","habitat":"water","offspring":[1,3],"parentalCare":0.4,"singleEpisode":false,"protandry":false}
	spec.behavior={"aggression":0.2,"territoriality":0.8}
	sim.apply_installed_species({spec.id:spec})
	var a:Dictionary=sim._spawn_individual(spec,Vector2(600,300),1.0)
	var b:Dictionary=sim._spawn_individual(spec,Vector2(610,300),-1.0)
	check(not a.is_empty() and not b.is_empty(),"authored founders")
	if a.is_empty() or b.is_empty():
		quit(1)
		return
	var p:=Life.profile(a)
	check(is_equal_approx(float(p[1]),30.0*86400.0) and is_equal_approx(float(p[2]),365.0*86400.0),"authored biological age")
	check(p[0]=="egg" and p[5]==1 and p[6]==3,"authored offspring")
	check(is_equal_approx(float(a.personality.aggression),0.2) and is_equal_approx(float(a.personality.territoriality),0.8),"authored temperament")
	check(is_equal_approx(float(a.personality.parental_care),0.4),"authored parental care")
	check(a.sex!=b.sex,"balanced authored founders")
	var older:Dictionary=spec.duplicate(true)
	older.lifecycle.lifespanDays=730
	sim.apply_installed_species({spec.id:older})
	check(is_equal_approx(float(Life.profile(a)[2]),365.0*86400.0),"live residents retain signed profile")
	var next:Dictionary=sim._spawn_individual(older,Vector2(620,300),1.0)
	check(not next.is_empty() and is_equal_approx(float(Life.profile(next)[2]),730.0*86400.0),"new residents receive active profile")
	var air:Dictionary=sim.population_definitions()["dolphin"].duplicate(true)
	air.id="authored_dolphin"
	air.physiology={"diveSeconds":45}
	check(is_equal_approx(Habitat.new().breath_limit(air),45.0),"authored dive timing")
	if failures==0:
		print("PASS resource profiles V2")
	quit(0 if failures==0 else 1)
