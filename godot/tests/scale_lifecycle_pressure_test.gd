extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Graph=preload("res://core/world_graph.gd")
var failures:=0
func check(ok:bool,label:String) -> bool:
	if not ok:
		failures+=1
		push_error(label)
	return ok

func run() -> void:
	var sim=Sim.new()
	if not check(sim.setup(824,false),"pressure setup"):
		return
	sim.life.set_mode("natural")
	var spec:Dictionary=sim.bundled_region_specs["neon_fish"]
	for i in range(80):
		if not check(not sim._register_individual(spec,Vector2(300+i%20*20,320+i/20*20),1.0).is_empty(),"80 founders"):
			return
	var a:Dictionary=sim.creatures[0]
	var b:Dictionary=sim.creatures[1]
	var parents:Array=[a.uuid,b.uuid]
	var seen:Dictionary={}
	for c in sim.creatures:
		seen[c.uuid]=true
	for cycle in range(5):
		var brood:Dictionary={"parents":parents,"generation":1,"count":20}
		if not check(sim.life._reserve(sim,"broods",brood),"20 reserved births"):
			return
		brood=sim.life._broods[-1]
		if not check(sim.life.available(sim)==0 and sim._register_individual(spec,Vector2(500,300),1.0).is_empty(),"reservation protects full capacity"):
			return
		var newborns:Array=[]
		for j in range(20):
			sim.ecology.balance.feed(a,8.0,true,sim.ecology)
			sim.ecology.balance.feed(b,8.0,true,sim.ecology)
			var child:Dictionary=sim.spawn_child(spec,a.pos,parents,a.genome,1,"Scale fixture",brood)
			if not check(not child.is_empty(),"reserved birth at pressure"):
				return
			if not check(not seen.has(child.uuid) and sim.creatures.size()+sim.life.reserved_count()==100,"unique identity and reserved capacity"):
				return
			seen[child.uuid]=true
			newborns.append(child)
		if not check(int(brood.count)==0 and sim.creatures.size()==100,"all reservations consumed"):
			return
		Graph.remove(sim.life.graph_kernel,"broods",sim.life._broods,brood)
		for child in newborns:
			if not check(sim.life.record_death(sim,child,"scale_fixture"),"death settlement"):
				return
			sim.creatures.erase(child)
			var before:int=sim.life.deaths
			if not check(sim.life.record_death(sim,child,"scale_fixture") and sim.life.deaths==before,"duplicate death no second debit"):
				return
		if not check(sim.creatures.size()==80 and sim.life.reserved_count()==0 and sim.life.available(sim)==20 and sim.graph_consistent(),"reclaimed slots and graph"):
			return
		var gate:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
		if not check(bool(gate.passed),"strict six-pool churn "+JSON.stringify(gate)):
			return
	if not check(sim.life.births==100 and sim.life.deaths==100 and sim.life.lineage.size()==180,"100 births, 100 deaths, history retained"):
		return
	print("SCALE_CHURN "+JSON.stringify({"births":sim.life.births,"deaths":sim.life.deaths,"lineage":sim.life.lineage.size(),"residentSlots":sim.creatures.size(),"backend":sim.native_motion.backend}))

func _initialize() -> void:
	run()
	print("SCALE lifecycle pressure: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
