extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
var failures:=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(31)
	var engine=Scenes.new()
	engine.start(sim)
	engine.path=""
	engine.ota_path=""
	check(engine.presets.size()==7,"seven presets")
	var first: Dictionary=sim.creatures[0]
	var uid: String=first.uuid
	var age: float=first.age_seconds
	var genes: Dictionary=first.genome.duplicate(true)
	var before: int=sim.creatures.size()
	engine.state={"active":"coral_reef"}
	engine.refresh()
	check(engine.active.id=="coral_reef" and sim.creatures.size()>=before,"scene activation additive only")
	check(first.uuid==uid and first.age_seconds==age and first.genome==genes,"identity life preserved")
	check(sim.life.lineage.has(uid),"lineage preserved")
	var n: int=sim.creatures.size()
	engine.refresh()
	check(sim.creatures.size()==n,"poll does not duplicate population")
	var preview: Dictionary=engine.presets["deep_ocean"].duplicate(true)
	preview.rules.mode="natural"
	preview.environment.currentX=25
	preview.visual.expressions=[]
	var old_current: Vector2=sim.current
	engine.state.preview={"scene":preview,"until":Time.get_unix_time_from_system()+30.0}
	engine.refresh()
	check(engine.visual.background==preview.visual.background and not engine.shows_event("creature.life.birth"),"preview visual changes")
	check(sim.life.mode=="pet" and sim.current==old_current and sim.creatures.size()==n,"preview does not change simulation")
	engine.state.preview.until=0
	engine.refresh()
	check(engine.preview.is_empty() and engine.visual.background==engine.active.visual.background,"preview expires")
	var custom: Dictionary=engine.presets["open_ocean"].duplicate(true)
	custom.id="custom"
	custom.rules.mode="view"
	custom.environment.currentX=17
	custom.population={"missing_fish":2}
	engine.state.custom={"custom":custom}
	engine.state.active="custom"
	engine.refresh()
	check(sim.current.x==17.0 and sim.life.mode=="view" and engine.missing.has("missing_fish"),"apply environment and missing dependency")
	check(sim.ecology.territory.sites.all(func(s: Dictionary) -> bool: return s.source!=""),"obsolete static shelters removed")
	var schedule: Array=[{"minute":420,"id":"classic"},{"minute":1200,"id":"deep_ocean"}]
	check(Scenes.scheduled_id(schedule,60,"mixed_ocean")=="deep_ocean","schedule midnight wrap")
	check(Scenes.scheduled_id(schedule,700,"mixed_ocean")=="classic","schedule daytime")
	engine.cycle()
	check(not engine.manual_id.is_empty() and sim.life.lineage.has(uid),"local scene cycle preserves identity")
	# The owner override changes only policy, retaining the living world and scene.
	var count_before_mode: int=sim.creatures.size()
	var key_before_mode: String=engine.last_key
	engine.mode_override="natural"
	engine.apply_life_mode(engine.active.rules)
	check(sim.life.mode=="natural" and sim.life.natural_death and sim.creatures.size()==count_before_mode and engine.last_key==key_before_mode,"mode override retains population and scene")
	engine.manual_id="classic"
	engine.refresh()
	check(sim.life.mode=="natural" and sim.life.lineage.has(uid),"scene switch retains global mode")
	engine.mode_override="view"
	engine.apply_life_mode(engine.active.rules)
	check(sim.life.mode=="view" and not sim.life.breeding_enabled and not sim.life.natural_death,"view mode pauses life")
	engine.mode_override="pet"
	engine.apply_life_mode(engine.active.rules)
	check(sim.life.mode=="pet" and not sim.life.natural_death,"pet mode disables natural death")
	engine.manual_id=""
	sim.bootstrap_config={"config":{"biomeId":"pacific_reef"}}
	var regional_count:int=sim.creatures.size()
	var regional_current:Vector2=sim.current
	var regional_oxygen:float=sim.ecology.oxygen
	engine.state.active="custom"
	engine.state.preview={"scene":preview,"until":Time.get_unix_time_from_system()+30.0}
	engine.refresh()
	check(engine.preview==preview and engine.visual==preview.visual,"regional visual preview starts")
	check(sim.life.mode=="pet" and sim.current==regional_current and sim.ecology.oxygen==regional_oxygen and sim.creatures.size()==regional_count,"regional preview preserves real habitat")
	engine.state.preview.until=0
	engine.refresh()
	check(engine.preview.is_empty() and engine.visual==engine.active.visual,"regional preview expires")
	print("scene engine tests: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
