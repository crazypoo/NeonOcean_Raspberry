extends SceneTree
const Cog=preload("res://core/cognition_runtime.gd")
const Profiles=preload("res://core/cognition_profiles.gd")
const Regions=preload("res://core/region_index.gd")
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
var failed:bool=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)
func _initialize() -> void:
	OS.unset_environment("NEONOCEAN_COGNITION")
	var cognition=Cog.new()
	var adult:Dictionary={"uuid":"a","stage":"adult","spec":{"id":"orca","shape":"orca"}}
	var young:Dictionary={"uuid":"b","stage":"juvenile","spec":{"id":"orca","shape":"orca"}}
	var point:Vector2=Vector2(500,300)
	var region:int=Regions.cell(point)
	check(cognition.enabled(),"default on")
	check(Profiles.for_spec(adult.spec).populationModel=="unspecified","no fabricated orca ecotype")
	check(not Profiles.for_spec({"id":"octopus","shape":"octopus"}).cooperation,"independent octopus")
	check(Profiles.for_spec(adult.spec).cognitionSources.has("orca"),"cognition source is distinct from sensory evidence")
	var target:Dictionary={"spec":{"id":"seal","shape":"seal"},"pos":Vector2(550,300),"vel":Vector2.RIGHT}
	check(Cog.role(0,target)=="attack" and Cog.role(1,target)=="intercept" and Cog.role(2,target)=="drive","distinct role model")
	check(Cog.role_position(adult,target,"drive",22.0)!=Cog.role_position(adult,target,"intercept",22.0),"role-specific steering")
	check(Profiles.for_spec({"id":"marine_diatoms","shape":"phyto"}).tier=="response_only","non-neural response")
	check(cognition.record(adult,"food",point,1.0,1),"actual receipt")
	check(not cognition.record(adult,"food",point,1.0,1),"duplicate receipt")
	check(cognition.record(young,"food",point,1.0,1),"juvenile receipt")
	check(cognition.strength("a","food",region,1.0)>cognition.strength("b","food",region,1.0),"age learning factor")
	for i in range(20):
		cognition.record(adult,"visit",Vector2(-620.0+float(i%8)*320.0,20.0+float(floori(float(i)/8.0))*240.0),2.0+float(i),i+2)
	check(cognition.summary(adult).recordCount<=8,"bounded records")
	var state:Dictionary=cognition.snapshot([adult,young])
	var restored=Cog.new()
	check(restored.restore(state,[adult,young],30.0) and restored.snapshot([adult,young])==state,"experience round trip")
	var malformed:Dictionary=state.duplicate(true)
	malformed.rows["unknown"]={}
	check(not restored.restore(malformed,[adult,young],30.0) and restored.snapshot([adult,young])==state,"atomic invalid restore")
	check(restored.restore(null,[adult,young],30.0) and restored.stats().records==0,"legacy empty")
	check(cognition.strength("b","food",region,400.0)==0.0,"expired memory")
	var sim=Sim.new()
	check(sim.setup(42),"setup")
	var scenes=Scenes.new()
	scenes.start(sim)
	for i in range(120):
		sim.tick()
	check(sim.cognition.stats().records<=sim.creatures.size()*8 and sim.cognition.stats().decisions<=16,"live budget")
	var raw:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,scenes)))
	var copy=Sim.new()
	check(copy.setup(42,false) and Snapshot.restore(copy,raw),"live snapshot")
	check(copy.cognition.snapshot(copy.creatures)==sim.cognition.snapshot(sim.creatures),"persisted owner")
	OS.set_environment("NEONOCEAN_COGNITION","0")
	check(not cognition.enabled() and not cognition.record(adult,"food",point,50.0,50),"explicit diagnostic opt-out")
	OS.unset_environment("NEONOCEAN_COGNITION")
	print("COGNITION runtime: ","FAIL" if failed else "PASS")
	quit(1 if failed else 0)
