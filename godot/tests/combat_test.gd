extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
var failed:=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)
func pick(sim,sid:String,n:int=1) -> Array[Dictionary]:
	var result:Array[Dictionary]=[]
	for c in sim.creatures:
		if c.spec.id==sid and result.size()<n:
			result.append(c)
	return result
func place(c:Dictionary,p:Vector2,satiety:float=50.0) -> void:
	c.pos=p
	c.vel=Vector2.ZERO
	c.satiety=satiety
	c.energy=90.0
	c.health=100.0
	c.action="cruise"
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(42)
	var original_turtle:Dictionary=pick(sim,"sea_turtle")[0]
	var orcas:=pick(sim,"orca",2)
	var whale:Dictionary=pick(sim,"blue_whale")[0]
	var hump:Dictionary=pick(sim,"humpback_whale")[0]
	var pilots:=pick(sim,"pilot_whale",2)
	var sperm:Dictionary=pick(sim,"sperm_whale")[0]
	var shark:Dictionary=pick(sim,"shark")[0]
	var seal:Dictionary=pick(sim,"seal")[0]
	for c in sim.creatures:
		check(sim.ecology.DIET.has(c.spec.shape),"diet exists "+str(c.spec.id))
	place(orcas[0],Vector2(600,220))
	place(orcas[1],Vector2(610,220))
	place(whale,Vector2(620,220),90.0)
	check(not sim.ecology.combat.can_target(orcas[0],whale,{orcas[0].uuid:orcas[0],whale.uuid:whale}),"single orca avoids adult blue whale")
	sim.creatures.assign([orcas[0],orcas[1],whale])
	sim.ecology.step(sim)
	check(sim.ecology.combat.defenses>0,"blue whale defensive strike")
	check(sim.creatures.size()==3 and sim.life.deaths==0,"pet mode nonlethal")
	sim.ecology.reset()
	for c in [orcas[0],hump,seal]:
		c.erase("combat_recover_until")
		c.erase("combat_strike_until")
	place(orcas[0],Vector2(600,220))
	place(seal,Vector2(605,220),90.0)
	place(hump,Vector2(630,220),90.0)
	sim.creatures.assign([orcas[0],seal,hump])
	sim.ecology.step(sim)
	check(sim.ecology.combat.interventions==1,"humpback rescues seal")
	check(seal.health==100.0,"intercepted hunt cannot damage seal")
	sim.ecology.reset()
	orcas[0].erase("combat_recover_until")
	place(orcas[0],Vector2(600,220),90.0)
	place(pilots[0],Vector2(620,220),90.0)
	place(pilots[1],Vector2(630,220),90.0)
	sim.creatures.assign([orcas[0],pilots[0],pilots[1]])
	sim.ecology.step(sim)
	check(sim.ecology.combat.interventions>0,"pilot whales mob orca even when not feeding")
	sim.ecology.reset()
	orcas[0].erase("combat_recover_until")
	place(orcas[0],Vector2(600,320))
	place(shark,Vector2(630,320),95.0)
	sim.creatures.assign([orcas[0],shark])
	# Shark with low energy cannot defend; predation remains supported.
	shark.energy=15.0
	sim.ecology.step(sim)
	check(sim.ecology.combat.strikes==1 and shark.health<100.0,"orca attacks shark")
	check(shark.health>0.0,"nonlethal shark capture")
	sim.ecology.reset()
	for c in [orcas[0],orcas[1],whale]:
		c.erase("combat_recover_until")
		c.erase("combat_strike_until")
	place(orcas[0],Vector2(600,220))
	place(orcas[1],Vector2(610,220))
	place(whale,Vector2(620,220),90.0)
	whale.energy=15.0
	sim.creatures.assign([orcas[0],orcas[1],whale])
	sim.ecology.step(sim)
	check(sim.ecology.combat.strikes==1 and sim.ecology.cooperative_captures==1 and whale.health<100.0,"pack can capture exhausted adult whale")
	sim.ecology.reset()
	for c in [orcas[0],orcas[1],sperm]:
		c.erase("combat_recover_until")
		c.erase("combat_strike_until")
	place(orcas[0],Vector2(600,220))
	place(orcas[1],Vector2(610,220))
	place(sperm,Vector2(620,220),90.0)
	sim.creatures.assign([orcas[0],orcas[1],sperm])
	sim.ecology.step(sim)
	check(sim.ecology.combat.defenses>0,"sperm whale defensive strike")
	sim.ecology.reset()
	for c in [orcas[0],shark]:
		c.erase("combat_recover_until")
		c.erase("combat_strike_until")
	place(orcas[0],Vector2(600,320))
	place(shark,Vector2(630,320),95.0)
	shark.energy=15.0
	shark.health=5.0
	sim.life.set_mode("natural")
	sim.creatures.assign([orcas[0],shark])
	sim.ecology.step(sim)
	check(sim.creatures.size()==1 and sim.life.deaths==1,"natural mode permits lethal shark capture")
	sim.ecology.reset()
	sim.life.set_mode("pet")
	sim.creatures.assign([orcas[0],shark])
	sim.ecology.combat.intensity=0
	place(orcas[0],Vector2(600,320))
	place(shark,Vector2(610,320))
	sim.ecology.step(sim)
	check(shark.health==100.0 and sim.ecology.combat.strikes==0,"combat off")
	# Isolate a turtle encounter; protected/pet individuals must survive and retreat.
	var turtle:Dictionary=original_turtle
	sim.ecology.reset()
	orcas[0].erase("combat_recover_until")
	place(orcas[0],Vector2(600,320),30.0)
	place(turtle,Vector2(610,320),95.0)
	sim.creatures.assign([orcas[0],turtle])
	sim.ecology.combat.intensity=2
	sim.ecology.step(sim)
	check(sim.ecology.combat.strikes==1 and turtle.health<100.0 and turtle.health>0.0,"orca turtle nonlethal encounter")
	check(sim.ecology.combat.recovering(turtle,sim.ecology.clock),"turtle retreats after encounter")
	check(not sim.ecology.combat.can_target(orcas[0],turtle,{}),"turtle protected during retreat")
	print("marine combat tests: ","FAIL" if failed else "PASS")
	quit(1 if failed else 0)
