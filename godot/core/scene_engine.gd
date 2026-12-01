extends RefCounted
const Habitat=preload("res://core/regional_environment.gd")
const Micro=preload("res://core/microhabitat_v1.gd")
## One living world; scene activation never deletes existing individuals.
var presets: Dictionary = {}
var catalog: Dictionary = {}
var state: Dictionary = {}
var active: Dictionary = {}
var visual: Dictionary = {}
var preview: Dictionary = {}
var sim
var path := ""
var ota_path := ""
var timer := 0.0
var manual_id := ""
var last_key := ""
var revision: int = 0
var mode_revision: int=0
var mode_override: String=""
var mode_path: String=""
var balance_path: String=""
var balance_revision: int=0
var lifetime_path: String=""
var lifetime_revision: int=0
var missing: Array[String] = []
var transition: float = 1.0
var previous_background := Color("#02070c")

func start(simulation,roots:Dictionary={}) -> void:
	sim=simulation
	var raw = JSON.parse_string(FileAccess.get_file_as_string("res://data/scenes.json"))
	for scene in raw:
		presets[scene.id]=scene
	catalog=presets.duplicate(true)
	var root := str(roots.get("scene",OS.get_environment("NEONOCEAN_SCENE_ROOT")))
	if not root.is_empty():
		path=root.path_join("scenes.json")
	var ota_root := str(roots.get("ota",OS.get_environment("NEONOCEAN_OTA_ROOT")))
	if not ota_root.is_empty():
		ota_path=ota_root.path_join("registry.json")
	var ecology_root:=str(roots.get("ecology",OS.get_environment("NEONOCEAN_ECOLOGY_ROOT")))
	if not ecology_root.is_empty():
		mode_path=ecology_root.path_join("mode.json")
		balance_path=ecology_root.path_join("balance-policy.json")
		lifetime_path=ecology_root.path_join("lifetime.json")
	poll_balance()
	poll_mode()
	poll_lifetime()
	refresh()

func read_json(file_path: String, limit: int) -> Dictionary:
	if file_path.is_empty():
		return {}
	var file := FileAccess.open(file_path,FileAccess.READ)
	if file==null or file.get_length()>limit:
		return {}
	var raw = JSON.parse_string(file.get_as_text())
	return raw if raw is Dictionary else {}

func poll(delta: float) -> void:
	transition=minf(1.0,transition+delta*2.0)
	timer+=delta
	if timer>=1.0:
		timer=0.0
		poll_balance()
		poll_mode()
		poll_lifetime()
		refresh()

func valid(scene: Variant) -> bool:
	if not scene is Dictionary:
		return false
	for k in ["visual","environment","rules","population"]:
		if not scene.get(k) is Dictionary:
			return false
	return scene.get("id") is String and scene.get("decorations") is Array and (scene.get("schemaVersion")==1 or (scene.get("schemaVersion")==2 and Habitat.valid_scene_ecology(scene.get("ecology")))) and (not scene.has("microhabitat") or not Micro.geometry(scene).is_empty())

func refresh() -> void:
	catalog=presets.duplicate(true)
	var registry := read_json(ota_path,524288)
	for sid in registry.get("scenes",{}):
		var item: Dictionary=registry.scenes[sid]
		if item.get("active")!=null and not presets.has(sid):
			var record: Dictionary=item.versions.get(item.active,{})
			if valid(record.get("spec")):
				catalog[sid]=record.spec
	var disk := read_json(path,262144)
	if not disk.is_empty() and disk.get("schemaVersion")==1:
		if int(disk.get("revision",0))!=revision:
			manual_id=""
		state=disk
		revision=int(state.get("revision",0))
	for sid in state.get("custom",{}):
		if valid(state.custom[sid]) and not presets.has(sid):
			catalog[sid]=state.custom[sid]
	var sid: String=state.get("active","mixed_ocean")
	var schedule: Array=state.get("schedule",[])
	if not schedule.is_empty():
		var now := Time.get_time_dict_from_system()
		sid=scheduled_id(schedule,int(now.hour)*60+int(now.minute),sid)
	if not manual_id.is_empty():
		sid=manual_id
	var scene: Dictionary=catalog.get(sid,presets["mixed_ocean"])
	var key := JSON.stringify(scene)
	if not sim.world_ready:
		# Ambient presentation only, with no policy or population effects.
		active=presets["mixed_ocean"].duplicate(true)
		visual=active.visual
		last_key=""
		return
	if not sim.bootstrap_config.is_empty():
		# Regional worlds keep their actual habitat and life policy. Continue
		# through shared visual preview handling, including its expiry.
		if key!=last_key:
			previous_background=background()
			transition=0.0
		active=scene.duplicate(true)
		visual=active.visual
		last_key=key
		missing.clear()
	elif key!=last_key or missing.any(func(id: String) -> bool: return sim.installed_specs.has(id)):
		apply(scene)
		last_key=key
	else:
		active=scene.duplicate(true)
		visual=active.visual
	# Actual activated scene only; preview must never change ecology.
	sim.ecology.habitat.set_scene_ecology(active.get("ecology",{}))
	sim.micro_runtime.configure(self)
	var p: Dictionary=state.get("preview",{})
	var next_preview: Dictionary={}
	if float(p.get("until",0))>Time.get_unix_time_from_system() and valid(p.get("scene")) and manual_id.is_empty():
		next_preview=p.scene
	if next_preview!=preview:
		previous_background=background()
		transition=0.0
		preview=next_preview
	visual=preview.visual if not preview.is_empty() else active.visual

static func scheduled_id(entries: Array, minute: int, fallback: String) -> String:
	if entries.is_empty():
		return fallback
	var result: String=entries[-1].id
	for entry in entries:
		if int(entry.minute)<=minute:
			result=entry.id
	return result

func cycle() -> void:
	var ids: Array=catalog.keys()
	var index: int=ids.find(active.id)
	manual_id=ids[(index+1)%ids.size()]
	refresh()

func apply(scene: Dictionary) -> void:
	if not sim.world_ready:
		return
	if not visual.is_empty():
		previous_background=background()
	transition=0.0
	active=scene.duplicate(true)
	visual=active.visual
	sim.micro_runtime.configure(self)
	var e: Dictionary=active.environment
	var r: Dictionary=active.rules
	sim.ecology.habitat.set_scene_ecology(active.get("ecology",{}))
	sim.current=Vector2(float(e.currentX),float(e.currentY))*sim.ecology.habitat.scene_factor("currentFactor")
	sim.ecology.temperature=float(e.temperature)
	sim.ecology.salinity=float(e.salinity)
	sim.ecology.aeration=float(e.aeration)
	sim.ecology.light=clampf(float(e.light)*sim.ecology.habitat.scene_factor("lightFactor"),0.0,1.0)
	apply_life_mode(r)
	sim.ecology.predation_enabled=r.predation
	sim.ecology.lethal_predation=r.lethal
	sim.ecology.territory_enabled=r.territory
	sim.ecology.symbiosis_enabled=r.symbiosis
	sim.ecology.environment_enabled=r.environment
	# Retain unchanged territory records; remove only scene-owned changed shelters.
	var ter=sim.ecology.territory
	var wanted: Dictionary={}
	for d in active.decorations:
		if d.kind in ["cave","shell","weed","anemone"]:
			wanted[d.id]=d
	for i in range(ter.sites.size()-1,-1,-1):
		var site: Dictionary=ter.sites[i]
		if site.source!="":
			continue
		var d: Dictionary=wanted.get(site.id,{})
		var same: bool=not d.is_empty() and site.kind==d.kind and Vector2(site.pos).is_equal_approx(Vector2(float(d.x)*1280,float(d.y)*720)) and is_equal_approx(float(site.radius),float(d.radius))
		if same:
			wanted.erase(site.id)
		else:
			ter.remove_site_at(i)
	for id in wanted:
		var d: Dictionary=wanted[id]
		ter.add_site(id,d.kind,Vector2(float(d.x)*1280,float(d.y)*720),float(d.radius))
	var definitions: Dictionary={}
	var raw=JSON.parse_string(FileAccess.get_file_as_string("res://data/species.json"))
	for spec in raw:
		definitions[spec.id]=spec
	definitions.merge(sim.installed_specs,true)
	missing.clear()
	for id in active.population:
		if sim.population_managed.has(id):
			continue
		if not definitions.has(id) or not sim.regional_available(id):
			missing.append(id)
			continue
		var n:=0
		for c in sim.creatures:
			if c.spec.id==id:
				n+=1
		if sim.life.mode=="natural" and (sim.ecology.balance.extinct.has(id) or sim.life.lineage.values().any(func(row: Dictionary) -> bool: return row.species_id==id)):
			continue
		var spec: Dictionary=definitions[id].duplicate(true)
		spec.count=maxi(0,int(active.population[id])-n)
		sim._spawn_species(spec)
	print("NeonOcean scene applied ",active.id," missing species ",missing.size())

# Only changes life policy; never reapply population/decorations or reset a world.
func apply_life_mode(r: Dictionary) -> void:
	var effective: String=mode_override if not mode_override.is_empty() else str(r.mode)
	sim.life.set_mode(effective)
	sim.life.breeding_enabled=bool(r.breeding) and effective!="view"
	sim.life.genetics_enabled=bool(r.genetics) and effective!="view"

func poll_balance() -> void:
	var d:=read_json(balance_path,1024)
	var flags: Variant=d.get("flags")
	var rev: Variant=d.get("revision")
	if not (flags is int or flags is float) or not (rev is int or rev is float):
		return
	if not is_finite(float(flags)) or not is_finite(float(rev)) or flags!=int(flags) or rev!=int(rev) or flags<0 or flags>31 or (int(flags)&17)==17 or rev<0 or rev>4294967295:
		return
	sim.ecology.balance.set_flags(int(flags))
	balance_revision=int(rev)

func poll_mode(force: bool=false) -> void:
	var d:=read_json(mode_path,1024)
	if not sim.bootstrap_config.is_empty():
		var baseline: int=int(sim.bootstrap_config.modeRevision)
		if d.is_empty() or float(d.get("revision",-1))<=baseline:
			mode_revision=baseline
			mode_override=str(sim.bootstrap_config.config.mode)
			sim.life.set_mode(mode_override)
			return
	var next: Variant=d.get("mode")
	var rev: Variant=d.get("revision")
	if not (next is int or next is float) or not (rev is int or rev is float):
		return
	if not is_finite(float(next)) or not is_finite(float(rev)) or next!=int(next) or rev!=int(rev) or next<0 or next>2 or rev<0 or rev>4294967295:
		return
	if not force and int(rev)==mode_revision and not mode_override.is_empty():
		return
	mode_override=["view","pet","natural"][int(next)]
	mode_revision=int(rev)
	if not sim.bootstrap_config.is_empty():
		sim.life.set_mode(mode_override)
	elif not active.is_empty():
		apply_life_mode(active.rules)

func background() -> Color:
	if visual.is_empty():
		return Color("#02070c")
	return previous_background.lerp(Color(str(visual.background)),transition)

func daylight() -> float:
	if visual.is_empty() or not visual.dayNight:
		return 1.0
	var now := Time.get_time_dict_from_system()
	var hour := float(now.hour)+float(now.minute)/60.0
	return 0.45+0.55*maxf(0.0,sin((hour-6.0)*PI/12.0))

# Explicit inspection only; no default runtime or preview behavior change.
func microhabitat_layout() -> Dictionary:
	var micro = load("res://core/microhabitat_v1.gd")
	return micro.geometry(active)

func microhabitat_sample(p: Vector2) -> Dictionary:
	var micro = load("res://core/microhabitat_v1.gd")
	return micro.sample(sim,microhabitat_layout(),p)

func decorations() -> Array:
	var source: Dictionary=preview if not preview.is_empty() else active
	var result: Array=source.get("decorations",[]).duplicate(true)
	result.sort_custom(func(a: Dictionary,b: Dictionary) -> bool: return int(a.z)<int(b.z))
	return result

func shows_event(kind: String) -> bool:
	var parts := kind.split(".")
	var category: String=parts[1] if parts.size()>1 and parts[1] in ["feeding","life","territory","eco"] else "other"
	return visual.is_empty() or visual.expressions.has(category)

func poll_lifetime() -> void:
	if lifetime_path.is_empty():
		return
	var d:=read_json(lifetime_path,1024)
	if not sim.bootstrap_config.is_empty():
		var baseline: int=int(sim.bootstrap_config.lifetimeRevision)
		if d.is_empty() or float(d.get("revision",-1))<=baseline:
			sim.life.time_scale=int(sim.bootstrap_config.config.timeScale)
			lifetime_revision=baseline
			return
	if d.is_empty():
		sim.life.time_scale=1
		lifetime_revision=0
		return
	var scale: Variant=d.get("scale")
	var rev: Variant=d.get("revision")
	if not (scale is int or scale is float) or not (rev is int or rev is float):
		return
	if not is_finite(float(scale)) or not is_finite(float(rev)) or scale!=int(scale) or rev!=int(rev) or scale<1 or scale>365 or rev<0 or rev>4294967295:
		return
	sim.life.time_scale=int(scale)
	lifetime_revision=int(rev)
