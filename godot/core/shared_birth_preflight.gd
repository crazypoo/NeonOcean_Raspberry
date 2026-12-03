extends SceneTree
## Detached local parent check. No ticks, birth, funding debit or persistence.
const Sim=preload("res://core/ocean_simulation.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Life=preload("res://core/life_engine.gd")
const Balance=preload("res://core/ecobalance.gd")

func check(input:Dictionary) -> Dictionary:
	var sim=Sim.new()
	if not sim.setup(731,false) or not Snapshot.restore(sim,input.data):
		return {}
	var kernel=sim.native_motion.kernel
	if not sim.native_motion.active() or sim.native_backend=="gdscript" or kernel==null or sim.vitals_kernel!=kernel or sim.graph_kernel!=kernel or sim.ecology.balance.material.native_kernel!=kernel:
		return {}
	var parent:Dictionary={}
	for resident in sim.creatures:
		if resident.uuid==input.uuid:
			parent=resident
			break
	if parent.is_empty() or parent.spec.id!="humpback_whale" or input.role not in ["mother","father"]:
		return {}
	var reasons:Array[String]=[]
	if sim.life.mode!="natural" or not sim.life.breeding_enabled or sim.ecology.balance.boundary_mode(sim.ecology)!="open":
		reasons.append("policy")
	if parent.sex!=("female" if input.role=="mother" else "male") or parent.stage!="adult" or parent.protected or parent.brooding or parent.partner_uuid!="" or not sim.life.conception_condition(parent):
		reasons.append("parent")
	if sim.life.clock<float(parent.cooldown_until) or sim.life.clock<float(parent.reproductive_ready_at) or float(parent.age_seconds)<float(parent.breeding_age_until):
		reasons.append("cooldown")
	if not Life.breeding_habitat(parent,sim.ecology):
		reasons.append("habitat")
	if not Life.seasonal_conception(parent,sim.ecology,sim.life.mode):
		reasons.append("season")
	if not Life.Genetics.valid_genome(parent.genome):
		reasons.append("genome")
	var population:=0
	for resident in sim.creatures:
		population+=int(resident.spec.id==parent.spec.id)
	var room:int=sim.life.species_quota_room(sim,parent,population)
	if sim.ecology.balance.regional_birth_room(sim,parent,room)<=0 or (input.role=="mother" and sim.life.available(sim)<=0):
		reasons.append("capacity")
	var real:Array=Life.real_profile(parent)
	if real.is_empty():
		return {}
	var reserve:float=maxf(0.0,float(parent.digest_mass))
	var tissue:float=maxf(0.0,Balance.structural_mass(parent)-Balance.body_target(parent)*0.65)
	var duration:float=float(real[4])*Life.YEAR_SECONDS/12.0
	return {"eligible":reasons.is_empty(),"reasons":reasons,"reserve":reserve,"tissue":tissue,"gestationSeconds":duration}

func _initialize() -> void:
	var root:=OS.get_environment("NEONOCEAN_SHARED_BIRTH_CHECK_DIR")
	if root.is_empty():
		quit(1)
		return
	var input:Variant=JSON.parse_string(FileAccess.get_file_as_string(root.path_join("input.json")))
	if not input is Dictionary or not input.get("data") is Dictionary:
		quit(1)
		return
	var result:=check(input)
	if result.is_empty():
		quit(1)
		return
	var file:=FileAccess.open(root.path_join("result.json"),FileAccess.WRITE)
	if file==null:
		quit(1)
		return
	file.store_string(JSON.stringify(result,"",true,true))
	file.close()
	quit(0)
