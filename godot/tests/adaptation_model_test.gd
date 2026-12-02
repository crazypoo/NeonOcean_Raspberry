extends SceneTree
const Model=preload("res://core/adaptation_model.gd")
const Balance=preload("res://core/ecobalance.gd")
const Sim=preload("res://core/ocean_simulation.gd")
var failed:bool=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)

func _initialize() -> void:
	var adult:float=Model.capacity("adult","fish")
	check(adult==1.0 and Model.capacity("juvenile","fish")==0.5 and Model.capacity("elder","coral")==0.3,"age and taxon limits")
	check(is_equal_approx(Model.limit(22.0,31.0,adult),0.9),"range-based cap")
	var target:float=Model.target(22.0,31.0,32.0,80.0,90.0,100.0,90.0,"free",true,adult)
	check(is_equal_approx(target,0.9),"mild warming")
	check(is_equal_approx(Model.target(22.0,31.0,21.0,80.0,90.0,100.0,90.0,"free",true,adult),-0.9),"mild cooling")
	for policy in ["strict","invalid"]:
		check(Model.target(22.0,31.0,32.0,80.0,90.0,100.0,90.0,policy,true,adult)==0.0,"policy fence")
	check(Model.target(22.0,31.0,32.0,80.0,90.0,100.0,90.0,"free",false,adult)==0.0,"custom fence")
	check(Model.target(22.0,31.0,36.0,80.0,90.0,100.0,90.0,"free",true,adult)==0.0,"extreme mismatch")
	for v in [Vector4(44,90,100,90),Vector4(80,49,100,90),Vector4(80,90,64,90),Vector4(80,90,100,54)]:
		check(Model.target(22,31,32,v.x,v.y,v.z,v.w,"free",true,adult)==0.0,"survival gate")
	check(Model.target(22,31,NAN,80,90,100,90,"free",true,adult)==0.0,"nonfinite input fence")
	check(Model.advance(0.2,0.9,-1.0)==0.2 and Model.advance(0.2,0.9,NAN)==0.2,"invalid timestep no progress")
	check(Model.advance(0.0,target,100.0)==Model.advance(0.0,target,10.0),"bounded timestep")
	var current:float=0.0
	var costs:float=0.0
	for i in range(8640):
		var next:float=Model.advance(current,target,10.0)
		costs+=Model.growth_cost(current,next)
		current=next
	check(is_equal_approx(current,0.9) and is_equal_approx(costs,0.9),"bounded cumulative formation cost")
	var relaxed:Array=Model.bounds(22,31,current,"free",true,adult)
	check(is_equal_approx(float(relaxed[1]),31.9) and float(relaxed[0])==22.0,"one-sided thermal range")
	check(Model.bounds(22,31,current,"strict",true,adult)==[22.0,31.0],"strict unchanged")
	for i in range(8640):
		var next:float=Model.advance(current,0.0,10.0)
		check(Model.growth_cost(current,next)==0.0,"recovery no formation charge")
		current=next
	check(is_zero_approx(current),"reversible decay")
	var observation:Dictionary=Model.assess(32,39,35,45,[22,31],[32,37],40)
	check(observation.heatGap==1.0 and observation.salinityGap==2.0 and observation.oxygenIndexGap==5.0 and not observation.canRecover,"detached exposure gaps")
	check(not observation.salinityAcclimationEnabled and not observation.oxygenAcclimationEnabled,"no unauthorized tolerance")
	check(Model.assess(NAN,35,80,90,[22,31],[32,37],40).is_empty(),"invalid diagnostic rejected")
	# Exercise existing ecology writer, not a second state owner.
	var sim=Sim.new()
	check(sim.setup(42,false),"ecology setup")
	var spec:Dictionary=sim.population_definitions()["clownfish"]
	var c:Dictionary={"spec":spec,"stage":"adult","health":100.0,"satiety":90.0,"energy":90.0,"genome":{"speed":1.0},"thermal_acclimation":0.0}
	var genome:Dictionary=c.genome.duplicate(true)
	for i in range(8640):
		Balance.acclimation_step(c,32,80,90,"free",10)
	check(is_equal_approx(float(c.thermal_acclimation),0.9) and c.energy<90.0 and c.satiety<90.0,"existing writer settles cost")
	check(c.genome==genome,"acclimation never rewrites genome")
	print("ADAPTATION foundation and thermal model: ","FAIL" if failed else "PASS")
	quit(1 if failed else 0)
