extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Expand=preload("res://core/scale_expansion.gd")
var failures:=0
func check(ok:bool,label:String) -> bool:
	if not ok:
		failures+=1
		push_error(label)
	return ok
func run() -> void:
	var sim=Sim.new()
	if not check(sim.setup(51,false),"setup"):
		return
	sim.world_ready=true
	sim.life.set_mode("natural")
	var existing:Dictionary=sim._register_individual(sim.bundled_region_specs["neon_fish"],Vector2(600,300),1.0)
	if not check(not existing.is_empty(),"existing identity"):
		return
	var scenes=Scenes.new()
	var opening:Dictionary=Snapshot.capture(sim,scenes)
	var candidate=Snapshot.prepare(sim,opening,true)
	if not check(candidate!=null,"candidate restore"):
		return
	var request={"op":"population_expand","revision":0,"request":"00000000-0000-4000-8000-000000000042","additions":{"neon_fish":2,"shrimp":1}}
	var result:Dictionary=candidate.population_expand_candidate(request)
	if not check(result.get("ok",false),"valid expansion "+JSON.stringify(result)):
		return
	check(result.affected.size()==3 and candidate.creatures.size()==4,"exact additions")
	check(sim.creatures.size()==1 and sim.population_revision==0,"live world unchanged before commit")
	check(candidate.life.lineage[existing.uuid]==opening.life.lineage[existing.uuid],"original lineage retained")
	check(candidate.population_expand_candidate(request)==result and candidate.creatures.size()==4,"idempotent receipt")
	var conflict:Dictionary=request.duplicate(true)
	conflict.additions.neon_fish=3
	check(not candidate.population_expand_candidate(conflict).ok,"changed intent refused")
	var saved:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(candidate,scenes)))
	var restored=Snapshot.prepare(sim,saved,true)
	if not check(restored!=null,"receipt roundtrip"):
		return
	check(restored.population_expand_candidate(request)==result and restored.creatures.size()==4,"restored receipt idempotent")
	var bad:Dictionary=request.duplicate(true)
	bad.request="00000000-0000-4000-8000-000000000043"
	bad.revision=1
	bad.additions={"shark":1}
	check(not restored.population_expand_candidate(bad).ok and restored.creatures.size()==4,"unapproved species refused")
	check(Expand.normalize({"neon_fish":12,"shrimp":1}).is_empty(),"sum bound")
func _initialize() -> void:
	run()
	print("SCALE expansion transaction: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
