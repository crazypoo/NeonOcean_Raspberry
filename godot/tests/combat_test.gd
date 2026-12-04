extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Vitals=preload("res://core/vital_state.gd")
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
# A lethal transaction requires a coherent native roster and opening vital
# values. Never reuse a roster sliced from a different world or resurrect a
# previously removed resident for the next scenario.
func lethal_shark_case() -> void:
	var sim=Sim.new()
	if not sim.setup(42,false):
		check(false,"lethal shark fixture setup")
		return
	sim.world_ready=true
	var orca:Dictionary=sim._register_individual(sim.bundled_region_specs["orca"],Vector2(600,320),1.0)
	var shark:Dictionary=sim._register_individual(sim.bundled_region_specs["shark"],Vector2(630,320),1.0)
	if orca.is_empty() or shark.is_empty():
		check(false,"lethal shark fixture registration")
		return
	for c in [orca,shark]:
		Vitals.set_value(c,Vitals.HEALTH,100.0,sim.vitals_kernel)
		Vitals.set_value(c,Vitals.ENERGY,90.0,sim.vitals_kernel)
		Vitals.set_value(c,Vitals.STRESS,0.0,sim.vitals_kernel)
	Vitals.set_value(orca,Vitals.SATIETY,50.0,sim.vitals_kernel)
	Vitals.set_value(shark,Vitals.SATIETY,95.0,sim.vitals_kernel)
	Vitals.set_value(shark,Vitals.ENERGY,15.0,sim.vitals_kernel)
	Vitals.set_value(shark,Vitals.HEALTH,5.0,sim.vitals_kernel)
	sim.life.set_mode("natural")
	check(sim.region_index.sync(sim.creatures) and sim.graph_consistent(),"lethal shark fixture owner parity")
	var uid:String=str(shark.uuid)
	sim.ecology.step(sim)
	check(sim.creatures.size()==1 and sim.life.deaths==1 and not sim.lifecycle_fault,"natural mode permits lethal shark capture")
	check(sim.life.lineage[uid].get("death_cause","")=="predation","lethal shark death cause")
	var gate:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
	check(gate.passed and sim.graph_consistent(),"lethal shark six pool and graph "+str(gate.residual))
	print("ADAPTATION_COMBAT_DEATH "+JSON.stringify({"deaths":sim.life.deaths,"cause":sim.life.lineage[uid].get("death_cause",""),"fault":sim.lifecycle_fault,"residual":gate.residual,"passed":gate.passed}))

# Detached deterministic selection fixture; native integration uses the
# same selector and then charges each actual local defender.
func shared_guard_case() -> void:
	var sim=Sim.new()
	if not sim.setup(42):
		check(false,"shared guard fixture setup")
		return
	sim.ecology.biome_id="atlantic_shelf"
	sim.ecology.combat.intensity=2
	var seal:Dictionary=pick(sim,"seal")[0].duplicate(true)
	var hump:Dictionary=pick(sim,"humpback_whale")[0].duplicate(true)
	place(seal,Vector2(30,220),90.0)
	place(hump,Vector2(48,220),90.0)
	for c in [seal,hump]:
		c.stage="adult"
		c.protected=false
		c.favorite=false
		c.companion_name=""
		c.brooding=false
		c.environment_risk=false
		c.air_risk=false
		c.combat_recover_until=0.0
		c.combat_strike_until=0.0
	var live:Dictionary={seal.uuid:seal,hump.uuid:hump}
	var members:Array[Dictionary]=sim.ecology.combat.shared_guard_members(seal,live,sim.ecology)
	check(members.size()==1 and members[0].uuid==hump.uuid,"shared remote capture local rescue")
	var factor:float=sim.ecology.combat.shared_guard_factor(members)
	check(factor>=0.35 and factor<1.0,"shared guard reduces real damage")
	hump.energy=20.0
	check(sim.ecology.combat.shared_guard_members(seal,live,sim.ecology).is_empty(),"exhausted rescuer excluded")
	hump.energy=90.0
	hump.pos=Vector2(600,220)
	check(sim.ecology.combat.shared_guard_members(seal,live,sim.ecology).is_empty(),"distant rescuer excluded")
	hump.pos=Vector2(48,220)
	hump.combat_strike_until=sim.ecology.clock+5.0
	check(sim.ecology.combat.shared_guard_members(seal,live,sim.ecology).is_empty(),"guard cannot repeat during cooldown")

func _initialize() -> void:
	lethal_shark_case()
	shared_guard_case()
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
	# Lethal case is independently registered above; the remaining fixtures are nonlethal.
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
