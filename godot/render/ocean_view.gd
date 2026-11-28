extends Node2D
const Simulation = preload("res://core/ocean_simulation.gd")
const SIZE := Vector2(1280, 720)
const BG := Color("#02070c")
var sim = Simulation.new()
const FeedingIPC = preload("res://core/feeding_ipc.gd")
var feeding_ipc = FeedingIPC.new()
const ResourceCatalog = preload("res://core/resource_catalog.gd")
var resource_catalog = ResourceCatalog.new()
const SceneEngine = preload("res://core/scene_engine.gd")
var scenes = SceneEngine.new()
const Persistence=preload("res://core/persistence.gd")
var persistence=Persistence.new()
var initialized:=false
const Quality=preload("res://core/quality_controller.gd")
var quality=Quality.new()
var runtime_dir: String=""
var heartbeat_timer:=0.0
var quitting:=false
var pairing: Dictionary={}
var pairing_timer:=0.0
var decoration_cache: Array=[]
var decoration_key: String=""
var accumulator: float = 0.0
var dropped_sim_seconds:=0.0
var sim_frame_us:=0
var draw_us:=0
var steps_per_frame:=2
var sim_budget_us:=10000
var visual_time: float = 0.0
var expressions: Array[Dictionary] = []
var debug_visible: bool = false
var territory_visible: bool = false
var scale_mode: int = 0
const SCALE_NAMES := ["balanced", "emphasized", "compact"]

func _ready() -> void:
	if not sim.setup():
		push_error("Invalid bundled species catalog")
		get_tree().quit(1)
		return
	sim.ocean_event.connect(_on_event)
	Engine.max_fps = 60
	feeding_ipc.start(sim)
	resource_catalog.start(sim)
	scenes.start(sim)
	if not persistence.start(sim,scenes):
		push_error("World recovery failed; refusing to replace saved world")
		get_tree().quit(1)
		return
	if persistence.restored:
		resource_catalog.revision=-1
		resource_catalog.refresh()
	initialized=true
	runtime_dir=OS.get_environment("NEONOCEAN_RUNTIME_DIR")
	if OS.get_environment("NEONOCEAN_QUALITY") in Quality.NAMES:
		quality.automatic=false
		quality.tier=Quality.NAMES.find(OS.get_environment("NEONOCEAN_QUALITY"))
	if OS.get_environment("NEONOCEAN_FULLSCREEN")=="1" and DisplayServer.get_name()!="headless":
		DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_FULLSCREEN)
	scale_mode=int(scenes.visual.scale)

func _process(delta: float) -> void:
	if not initialized:
		return
	if not runtime_dir.is_empty() and FileAccess.file_exists(runtime_dir.path_join("stop")):
		quitting=true
		get_tree().quit()
		return
	pairing_timer+=delta
	if pairing_timer>=0.25 and not runtime_dir.is_empty():
		pairing_timer=0.0
		var pair_path:=runtime_dir.path_join("pairing.json")
		if FileAccess.file_exists(pair_path):
			var state=JSON.parse_string(FileAccess.get_file_as_string(pair_path))
			if state is Dictionary:
				pairing=state
	quality.sample(delta)
	Engine.max_fps=quality.target_fps()
	feeding_ipc.poll()
	resource_catalog.poll(delta)
	var before: Dictionary=scenes.visual
	scenes.poll(delta)
	if before!=scenes.visual:
		scale_mode=int(scenes.visual.scale)
	visual_time += delta
	var debt: float=accumulator+delta
	accumulator=minf(debt,Simulation.STEP*2.0)
	dropped_sim_seconds+=maxf(0.0,debt-accumulator)
	var started:=Time.get_ticks_usec()
	var steps:=0
	while accumulator>=Simulation.STEP and steps<steps_per_frame:
		sim.tick()
		accumulator-=Simulation.STEP
		steps+=1
		if Time.get_ticks_usec()-started>=sim_budget_us:
			break
	sim_frame_us=Time.get_ticks_usec()-started
	for event in expressions:
		event.age += delta
	expressions = expressions.filter(func(e: Dictionary) -> bool: return float(e.age) < 1.6)
	persistence.poll(delta)
	var key: String=str(scenes.last_key)+JSON.stringify(scenes.preview)
	if key!=decoration_key:
		decoration_key=key
		decoration_cache=scenes.decorations()
	heartbeat_timer+=delta
	if heartbeat_timer>=2.0 and not runtime_dir.is_empty():
		heartbeat_timer=0.0
		write_health()
	queue_redraw()

func _exit_tree() -> void:
	if initialized:
		if not persistence.flush():
			push_warning("Final world save failed")
			get_tree().quit(1)

func write_health() -> void:
	var file:=FileAccess.open(runtime_dir.path_join("health.tmp"),FileAccess.WRITE)
	if file==null:
		return
	file.store_string(JSON.stringify({"fps":quality.fps,"quality":Quality.NAMES[quality.tier],"autoQuality":quality.automatic,"population":sim.creatures.size(),"memoryBytes":Performance.get_monitor(Performance.MEMORY_STATIC),"savedAt":persistence.last_saved,"saveErrors":persistence.save_errors,"saveDurationMs":persistence.last_duration_ms,"scene":scenes.active.get("id",""),"simFrameMs":float(sim_frame_us)/1000.0,"drawCpuMs":float(draw_us)/1000.0,"tickMs":float(sim.tick_us)/1000.0,"movementMs":float(sim.movement_us)/1000.0,"ecologyMs":float(sim.ecology_us)/1000.0,"lifeMs":float(sim.life_us)/1000.0,"droppedSimSeconds":dropped_sim_seconds,"renderer":RenderingServer.get_video_adapter_name(),"timestamp":Time.get_unix_time_from_system()}))
	file.close()
	DirAccess.rename_absolute(runtime_dir.path_join("health.tmp"),runtime_dir.path_join("health.json"))

func _on_event(event: Dictionary) -> void:
	if not scenes.shows_event(str(event.type)):
		return
	# Birth/brood/courtship/death get priority over routine feeding labels.
	var important: bool = str(event.type) in ["creature.life.birth","creature.life.brood","creature.life.courtship","creature.life.mutation","creature.life.death","creature.territory.clash","creature.territory.takeover","creature.eco.capture"]
	if expressions.size() >= 6:
		var replace_index := -1
		for i in range(expressions.size()):
			if not expressions[i].get("important",false):
				replace_index = i
				break
		if replace_index < 0 and not important:
			return
		expressions.remove_at(maxi(0,replace_index))
	event = event.duplicate(true)
	event.important = important
	event.age = 0.0
	expressions.append(event)

func pairing_action(name: String) -> void:
	if pairing.is_empty() or runtime_dir.is_empty():
		return
	var file:=FileAccess.open(runtime_dir.path_join(name),FileAccess.WRITE)
	if file!=null:
		file.close()

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed and event.button_index==MOUSE_BUTTON_LEFT and not pairing.is_empty():
		var pos:=get_global_mouse_position()
		if Rect2(940,0,340,76).has_point(pos):
			pairing_action("pair-open")
			return
		if Rect2(1100,76,180,64).has_point(pos) and int(pairing.get("count",0))>0 and not pairing.get("resetPending",false):
			pairing_action("pair-reset")
			return
		if pairing.get("resetPending",false) and Rect2(290,350,700,70).has_point(pos):
			pairing_action("pair-reset")
			return
	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		sim.drop_food(get_global_mouse_position().x)
	if event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_F2:
				pairing_action("pair-open")
			KEY_F1:
				pairing_action("pair-reset")
			KEY_SPACE:
				sim.drop_food(SIZE.x * 0.5)
			KEY_F11:
				var full := DisplayServer.window_get_mode() == DisplayServer.WINDOW_MODE_FULLSCREEN
				DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED if full else DisplayServer.WINDOW_MODE_FULLSCREEN)
			KEY_F3:
				debug_visible = not debug_visible
			KEY_F4:
				scale_mode = (scale_mode + 1) % SCALE_NAMES.size()
			KEY_F5:
				sim.life.time_scale = 10 if sim.life.time_scale == 1 else 1
			KEY_F6:
				var index: int = Simulation.Life.MODES.find(sim.life.mode)
				sim.life.set_mode(Simulation.Life.MODES[(index+1)%3])
			KEY_F7:
				territory_visible = not territory_visible
			KEY_F8:
				scenes.cycle()
				scale_mode=int(scenes.visual.scale)
			KEY_F9:
				if persistence.enabled:
					persistence.save()
			KEY_F10:
				quality.cycle()
			KEY_ESCAPE:
				if DisplayServer.window_get_mode() == DisplayServer.WINDOW_MODE_FULLSCREEN:
					DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED)
				else:
					get_tree().quit()

func glow(points: PackedVector2Array, color: Color, width: float = 2.4) -> void:
	var glow_level: float=float(scenes.visual.get("glow",1.0))
	if glow_level>0.0 and quality.tier>0:
		if quality.tier==2:
			draw_polyline(points, Color(color, 0.10*glow_level), width * 3.8, true)
		draw_polyline(points, Color(color, 0.24*glow_level), width * 2.0, true)
	draw_polyline(points, color, width, quality.tier>0)

func path(coords: Array, color: Color, width: float = 2.4) -> void:
	var points := PackedVector2Array()
	for xy in coords:
		points.append(Vector2(float(xy[0]), float(xy[1])))
	glow(points, color, width)

func ring(pos: Vector2, radius: float, color: Color, width: float = 1.6) -> void:
	if quality.tier>0:
		draw_arc(pos, radius, 0, TAU, quality.arc_segments(), Color(color, 0.15), width * 3, true)
	draw_arc(pos, radius, 0, TAU, quality.arc_segments(), color, width, quality.tier>0)

func _draw() -> void:
	var draw_started:=Time.get_ticks_usec()
	draw_set_transform(Vector2.ZERO)
	draw_rect(Rect2(Vector2.ZERO, SIZE), scenes.background())
	var t := visual_time
	for i in range(ceili(float(scenes.visual.get("seaweed",16))*quality.density())):
		var x := 25.0+float(i)*1230.0/maxf(1.0,float(ceili(float(scenes.visual.get("seaweed",16))*quality.density())))
		var h := float(45 + (i * 29) % 95)
		var pts := PackedVector2Array()
		for j in range(21):
			var f := float(j) / 20.0
			pts.append(Vector2(x + sin(t * 1.1 + f * 4.5 + i) * 16.0 * f, SIZE.y - 5 - h * f))
		glow(pts, Color("#36E7A2"), 2.1)
	for i in range(ceili(float(scenes.visual.get("bubbles",24))*quality.density())):
		var p := Vector2(18 + (i * 137) % 1230 + sin(t * 0.9 + i) * 7, SIZE.y - fposmod(t * (18 + i % 5 * 5) + i * 83, SIZE.y))
		ring(p, float(2 + i % 6), Color("#428EAF"), 1.0)
	for d in decoration_cache:
		if int(d.z)<=0:
			_draw_decoration(d)
	if territory_visible and scenes.preview.is_empty():
		for site in sim.ecology.territory.sites:
			var tint := Color("#64DDBD") if site.owner!="" else Color("#526878")
			if sim.ecology.territory.contests.has(site.id):
				tint=Color("#FF996B")
			draw_arc(site.pos,float(site.radius),0,TAU,48,Color(tint,0.45),1.6,true)
	for item in sim.ecology.detritus:
		draw_circle(item.pos,clampf(float(item.amount)*1.2,1.0,5.0),Color("#9B8660"),true)
	for food in sim.foods:
		var c := Color("#FFDC72")
		draw_circle(food.pos, 6.0, Color(c, 0.12))
		draw_circle(food.pos, 2.8, c)
	for brood in sim.life.broods:
		if brood.kind not in ["egg","bud"]:
			continue
		var p: Vector2 = brood.pos
		if not Simulation.Behavior.visible(p, 30.0):
			continue
		for i in range(int(brood.count)):
			ring(p+Vector2((i-(float(brood.count)-1.0)/2.0)*10.0,8.0+sin(i*2.0)*3.0),3.5,Color("#F4BB75"),1.3)
	var ordered: Array = sim.creatures.duplicate()
	ordered.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a.pos.y < b.pos.y)
	for creature in ordered:
		if Simulation.Behavior.visible(creature.pos, minf(400.0,100.0*float(creature.spec.scale)*1.8)):
			_draw_creature(creature)
	draw_set_transform(Vector2.ZERO)
	for d in decoration_cache:
		if int(d.z)>0:
			_draw_decoration(d)
	var dim: float=1.0-float(scenes.visual.get("brightness",1.0))*scenes.daylight()
	if dim>0.0:
		draw_rect(Rect2(Vector2.ZERO,SIZE),Color(0,0,0,dim))
	var font := ThemeDB.fallback_font
	for event in expressions:
		var pos: Vector2 = event.position
		var label: String = event.text
		if not scenes.shows_event(str(event.type)):
			continue
		if not Simulation.Behavior.visible(pos, 50.0):
			continue
		var tint := Color("#FFDA73")
		if str(event.type).begins_with("creature.life."):
			tint = Color("#FF90C0")
			if event.type == "creature.life.courtship":
				for side in [-1,1]:
					var center: Vector2 = pos+Vector2(side*11.0,-46.0-float(event.age)*16.0)
					var points := PackedVector2Array()
					for i in range(33):
						var a := float(i)*TAU/32.0
						points.append(center+Vector2(16.0*pow(sin(a),3.0),-(13.0*cos(a)-5.0*cos(2*a)-2.0*cos(3*a)-cos(4*a)))*0.36)
					glow(points,Color(tint,1.0-float(event.age)/1.6),1.5)
				label = ""
			elif event.type == "creature.life.birth":
				tint = Color("#83EFB8")
			elif event.type == "creature.life.mutation":
				tint = Color("#F6D26E")
			elif event.type == "creature.life.death":
				tint = Color("#A4B1C4")
		elif str(event.type).begins_with("creature.territory."):
			tint=Color("#76DCEB") if event.type in ["creature.territory.claim","creature.territory.takeover"] else Color("#FF9875")
			if event.type=="creature.territory.clash":
				for i in range(8):
					var ray := Vector2.from_angle(float(i)*TAU/8.0)
					var radius := 8.0+float(event.age)*20.0
					glow(PackedVector2Array([pos+ray*radius,pos+ray*(radius+10.0)]),Color(tint,1.0-float(event.age)/1.6),1.4)
		elif str(event.type).begins_with("creature.eco."):
			tint=Color("#8CE6C0") if event.type=="creature.eco.symbiosis" else Color("#FFC074")
		elif event.type == "creature.escape.ink":
			tint = Color("#BA86FF")
			for i in range(6):
				var offset := Vector2(cos(i * TAU / 6.0), sin(i * TAU / 6.0)) * (10.0 + float(event.age) * 34.0)
				draw_circle(pos + offset, 6.0 + float(event.age) * 7.0, Color(tint, 0.15 * (1.0 - float(event.age) / 1.6)))
		elif event.type == "creature.surface":
			tint = Color("#8CEBFF")
			for i in range(3):
				ring(pos + Vector2((i - 1) * 14.0, -16.0 - float(event.age) * 22.0 - i * 7.0), 3.0 + i, Color(tint, 0.6))
		var screen_scale:=maxf(0.2,minf(float(get_window().size.x)/1280.0,float(get_window().size.y)/720.0))
		var size:=clampi(ceili(11.0/screen_scale),16,34)
		pos += Vector2(-font.get_string_size(label, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x * 0.5, -35.0 - float(event.age) * 16.0)
		draw_string(font, pos, label, HORIZONTAL_ALIGNMENT_LEFT, -1, size, Color(tint, 1.0 - float(event.age) / 1.6))
	if debug_visible and get_window().size.x<700:
		draw_string(font,Vector2(16,34),"FPS %d | %s | pop %d" % [Engine.get_frames_per_second(),Quality.NAMES[quality.tier],sim.creatures.size()],HORIZONTAL_ALIGNMENT_LEFT,-1,30,Color.WHITE)
		draw_string(font,Vector2(16,70),"Save errors %d | food %d" % [persistence.save_errors,sim.foods.size()],HORIZONTAL_ALIGNMENT_LEFT,-1,30,Color.WHITE)
	elif debug_visible:
		draw_string(font, Vector2(16, 26), "FPS %d | visible %d / world %d | food %d | eaten %d | scale %s" % [Engine.get_frames_per_second(), sim.visible_count(), sim.creatures.size(), sim.foods.size(), sim.consumed, SCALE_NAMES[scale_mode]], HORIZONTAL_ALIGNMENT_LEFT, -1, 18, Color.WHITE)
		draw_string(font, Vector2(16, 50), "Life %s x%d | births %d | broods %d | deaths %d | rare %d" % [sim.life.mode, sim.life.time_scale, sim.life.births, sim.life.broods.size(), sim.life.deaths, sim.life.mutations], HORIZONTAL_ALIGNMENT_LEFT, -1, 17, Color.WHITE)
		draw_string(font,Vector2(16,73),"Water O2 %.0f | quality %.0f | nutrients %.0f | captures %d | clashes %d | relations %d" % [sim.ecology.oxygen,sim.ecology.quality,sim.ecology.nutrients,sim.ecology.captures,sim.ecology.territory.clashes,sim.ecology.social.relations.size()],HORIZONTAL_ALIGNMENT_LEFT,-1,17,Color.WHITE)

	draw_pairing()
	if debug_visible:
		draw_string(ThemeDB.fallback_font,Vector2(16,105),"Tick %.1f ms | Sim %.1f ms | Draw CPU %.1f ms | Lost %.1fs" % [float(sim.tick_us)/1000.0,float(sim_frame_us)/1000.0,float(draw_us)/1000.0,dropped_sim_seconds],HORIZONTAL_ALIGNMENT_LEFT,-1,22,Color.WHITE)
	draw_us=Time.get_ticks_usec()-draw_started

func draw_pairing() -> void:
	if pairing.is_empty():
		return
	var font:=ThemeDB.fallback_font
	draw_rect(Rect2(940,0,340,76),Color("#102b3e"))
	draw_string(font,Vector2(956,29),str(pairing.get("name","NeonOcean")),HORIZONTAL_ALIGNMENT_LEFT,-1,25,Color("#6be4ff"))
	draw_string(font,Vector2(956,58),"Add phone  |  F2",HORIZONTAL_ALIGNMENT_LEFT,-1,23,Color.WHITE)
	if int(pairing.get("count",0))>0:
		draw_rect(Rect2(1100,76,180,64),Color("#102b3e"))
		draw_string(font,Vector2(1115,116),"Unbind all",HORIZONTAL_ALIGNMENT_LEFT,-1,25,Color("#ffcb80"))
	if pairing.get("resetPending",false):
		draw_rect(Rect2(260,180,760,260),Color("#132431"))
		draw_string(font,Vector2(290,270),"Remove all phone permissions?",HORIZONTAL_ALIGNMENT_LEFT,-1,38,Color.WHITE)
		draw_string(font,Vector2(290,340),"Tap Confirm or press F1 again.",HORIZONTAL_ALIGNMENT_LEFT,-1,30,Color("#ffcb80"))
		draw_rect(Rect2(290,350,700,70),Color("#65442f"))
		draw_string(font,Vector2(320,397),"Confirm unbind all phones",HORIZONTAL_ALIGNMENT_LEFT,-1,33,Color.WHITE)
	elif pairing.get("open",false):
		draw_rect(Rect2(260,165,760,360),Color("#102331"))
		draw_string(font,Vector2(300,230),"PAIR YOUR OCEAN",HORIZONTAL_ALIGNMENT_LEFT,-1,42,Color("#6be4ff"))
		var code=pairing.get("code")
		draw_string(font,Vector2(300,345),str(code) if code!=null else "Connect in NeonOcean App",HORIZONTAL_ALIGNMENT_LEFT,-1,76 if code!=null else 40,Color.WHITE)
		draw_string(font,Vector2(300,410),"Enter code in system Bluetooth prompt",HORIZONTAL_ALIGNMENT_LEFT,-1,28,Color("#9bbdca"))
		draw_string(font,Vector2(300,468),"%d seconds remaining" % int(pairing.get("remaining",0)),HORIZONTAL_ALIGNMENT_LEFT,-1,28,Color.WHITE)

func _draw_decoration(d: Dictionary) -> void:
	var p := Vector2(float(d.x)*1280.0,float(d.y)*720.0)
	var c := Color(str(d.color))
	draw_set_transform(p,deg_to_rad(float(d.rotation)),Vector2.ONE*float(d.scale))
	match str(d.kind):
		"cave":
			path([[-44,29],[-33,-4],[-15,-22],[12,-28],[38,-9],[48,29]],c)
			path([[-20,29],[-16,2],[1,-7],[17,2],[21,29]],c)
		"shell":
			var shell := PackedVector2Array()
			for i in range(42):
				var a := float(i)*TAU/17.0
				shell.append(Vector2(cos(a),sin(a))*float(i)*0.55)
			glow(shell,c)
		"weed","coral","anemone":
			for i in range(5):
				path([[(i-2)*10,12],[(i-2)*13+sin(visual_time+i)*7,-10],[(i-2)*16,-35-float(i%3)*9]],c)
		"rock":
			path([[-42,20],[-30,-8],[-8,-30],[23,-21],[40,20],[-42,20]],c)
		"wreck":
			path([[-60,4],[50,4],[34,28],[-40,28],[-60,4]],c)
			path([[-12,4],[-12,-48],[25,-15],[-12,-15]],c)
		"chest":
			path([[-28,20],[-28,-12],[-20,-24],[20,-24],[28,-12],[28,20],[-28,20]],c)
			path([[-28,-6],[28,-6]],c)
			ring(Vector2(0,2),4,c)
	draw_set_transform(Vector2.ZERO)

func _draw_creature(c: Dictionary) -> void:
	var spec: Dictionary = c.spec
	var color: Color = Simulation.Life.color_for(c)
	var s: float = float(spec.scale) * Simulation.Life.size_factor(c)
	var shape: String = spec.shape
	if scale_mode == 1:
		s *= 1.18 if Simulation.Behavior.MIGRATORY.has(shape) else 0.82
	elif scale_mode == 2:
		s *= 0.72 if Simulation.Behavior.MIGRATORY.has(shape) else 1.12
	var frequency := 7.0
	if shape in ["whale", "orca", "turtle"]:
		frequency = 2.4
	elif shape in ["squid", "shrimp", "krill"]:
		frequency = 12.0
	var wave := sin(visual_time * frequency + float(c.phase)) * 5.0
	var direction: float = float(c.dir)
	if shape in ["jelly", "squid", "coral", "anemone", "seaweed", "starfish", "phyto", "zoo", "octopus"]:
		direction = 1.0
	var pulse := 1.0
	if shape in ["jelly", "anemone", "octopus"]:
		pulse += sin(visual_time * 2.5 + float(c.phase)) * 0.09
	draw_set_transform(c.pos, 0.0, Vector2(s * direction * pulse, s / pulse))
	match str(spec.shape):
		"fish":
			path([[-34,-12+wave],[-16,0],[-34,12-wave],[-34,-12+wave]],color)
			for i in range(3):
				var x := -6 + i * 12
				path([[x,-14],[x-7,-7],[x-9,0],[x-7,7],[x,14]],color)
			ring(Vector2(27,0),4,color)
			path([[35,-6],[43,0],[35,6]],color)
		"shark":
			path([[-55,0],[-32,-13],[-6,-19],[25,-13],[49,-5],[58,0],[32,10],[-8,18],[-55,5],[-72,22+wave],[-66,0],[-72,-22-wave],[-55,0]],color)
			path([[-18,-17],[-2,-41],[9,-16]],color)
			path([[-4,15],[-24,34],[16,15]],color)
			for i in range(3):
				path([[12+i*5,-7],[12+i*5,6]],color,1.6)
			ring(Vector2(41,-5),2.4,color)
		"whale", "orca":
			path([[-64,-5],[-40,-19],[-7,-25],[37,-23],[66,-15],[77,0],[65,15],[36,23],[-9,24],[-39,17],[-64,6],[-83,18+wave],[-76,0],[-83,-18-wave],[-64,-5]],color)
			path([[-13,20],[-32,36],[-44,26],[-32,17]],color)
			path([[24,9],[43,15],[65,8]],color,1.7)
			if spec.shape == "orca":
				path([[-12,-24],[-3,-49],[8,-38],[13,-24]],color)
				path([[29,-10],[39,-15],[51,-10],[39,-5],[29,-10]],color)
			ring(Vector2(62,-7),2.5,color)
		"dolphin":
			path([[-48,4],[-28,-13],[-4,-23],[20,-19],[39,-8],[60,-2],[60,5],[34,7],[18,19],[-17,21],[-48,12],[-65,23+wave],[-58,6],[-65,-9-wave],[-48,4]],color)
			path([[-12,-21],[-11,-39],[7,-33],[4,-21]],color)
			path([[4,17],[-18,36],[-21,24],[-12,15]],color)
			ring(Vector2(32,-7),2.5,color)
		"seal":
			path([[-48,9],[-23,-9],[13,-13],[19,-28],[34,-34],[49,-25],[48,-10],[53,-2],[37,9],[31,22],[-8,27],[-48,17],[-62,29+wave],[-57,14],[-62,0],[-48,9]],color)
			path([[3,14],[-18,37],[-25,28],[-11,16]],color)
			path([[45,-10],[59,-14]],color,1.4)
			path([[45,-6],[59,-1]],color,1.4)
			ring(Vector2(36,-21),2.3,color)
		"squid", "jelly":
			if spec.shape == "squid":
				path([[0,-48],[-15,-25],[-23,-8],[-20,8],[0,17],[20,8],[23,-8],[15,-25],[0,-48]],color)
				path([[-15,-25],[-34,-7],[-20,5]],color)
				path([[15,-25],[34,-7],[20,5]],color)
				ring(Vector2(-8,0),3,color)
				ring(Vector2(8,0),3,color)
			else:
				path([[-28,0],[-26,-17],[-17,-29],[0,-35],[17,-29],[26,-17],[28,0],[14,8],[0,0],[-14,8],[-28,0]],color)
			var arms := 10 if spec.shape == "squid" else 6
			for i in range(arms):
				var pts := PackedVector2Array()
				for j in range(16):
					var f := float(j)/15.0
					pts.append(Vector2(-22.0 + i * 44.0 / (arms-1) + sin(visual_time * 2.0 + f*5.0 + i) * 10.0 * f, 7 + f * (55 if i%3 == 0 else 43)))
				glow(pts,color,1.8)
		"shrimp":
			path([[-35,-8],[-18,-21],[4,-18],[21,-6],[22,11],[9,23],[-11,25],[-29,13],[-8,14],[4,5],[-7,-5],[-23,-4],[-35,-8]],color)
			path([[-35,-8],[-60,-24],[-69,-32]],color,1.5)
			path([[-30,-9],[-49,-32],[-55,-43]],color,1.5)
			for i in range(4):
				path([[-24+i*8,1],[-28+i*8,15+wave*0.3],[-22+i*8,23]],color,1.5)
			ring(Vector2(-28,-9),2.5,color)
		"clownfish":
			path([[-38,0],[-20,-19],[8,-22],[28,-12],[39,0],[28,12],[8,22],[-20,19],[-38,0],[-53,-19+wave],[-53,19-wave],[-38,0]],color)
			for x in [-18, 6]:
				path([[x,-18],[x+6,-5],[x+6,5],[x,18]],Color("#F4EDFF"),4.0)
			ring(Vector2(25,-5),3,color)
		"seahorse":
			path([[13,-43],[-3,-48],[-16,-34],[-6,-19],[-18,0],[-12,22],[1,34],[17,34],[23,23],[15,16],[5,21],[10,28]],color)
			path([[13,-43],[31,-32],[31,-25],[12,-25],[7,-12],[12,1],[3,13]],color)
			path([[-13,-5],[-30,-12+wave],[-20,12],[-11,14]],color)
			ring(Vector2(9,-34),3,color)
		"octopus":
			path([[-25,0],[-27,-16],[-17,-32],[0,-38],[17,-32],[27,-16],[25,0],[10,11],[-10,11],[-25,0]],color)
			for i in range(8):
				var pts := PackedVector2Array()
				for j in range(16):
					var t := float(j)/15.0
					pts.append(Vector2(-23.0+i*6.5+(i-3.5)*13.0*t+sin(visual_time*3.0+t*5.0+i)*12.0*t, 5+t*(32.0+float(i%3)*8.0)))
				glow(pts,color,2.1)
			ring(Vector2(-10,-9),3,color)
			ring(Vector2(10,-9),3,color)
		"krill":
			path([[-40,-5],[-25,-16],[-6,-15],[12,-7],[23,7],[11,16],[-3,10],[-17,2],[-40,-5]],color,3.0)
			path([[-38,-5],[-60,-22],[-73,-24]],color,2.3)
			for i in range(5):
				path([[-27+i*9,0],[-30+i*9,15+wave]],color,2.5)
			ring(Vector2(-30,-8),4,color)
		"crab", "hermit":
			if shape == "hermit":
				var spiral := PackedVector2Array()
				for i in range(45):
					var a := float(i)*TAU/18.0
					var radius := float(i)*0.55
					spiral.append(Vector2(-9,-13)+Vector2(cos(a),sin(a))*radius)
				glow(spiral,color,2.5)
			else:
				path([[-25,0],[-21,-18],[0,-25],[21,-18],[25,0],[15,12],[-15,12],[-25,0]],color)
			for sign_x in [-1, 1]:
				for i in range(3):
					var x: float = float(sign_x)*(12+i*6)
					path([[x,7],[x+sign_x*13,17+sin(visual_time*8+i)*4],[x+sign_x*21,26]],color,1.8)
				var sx: float = float(sign_x)
				path([[sx*20,-6],[sx*37,-20],[sx*49,-15+wave],[sx*44,-6],[sx*37,-20],[sx*51,-27+wave]],color)
			ring(Vector2(-9,-9),3,color)
			ring(Vector2(9,-9),3,color)
		"turtle":
			path([[-39,0],[-29,-20],[0,-27],[29,-20],[39,0],[29,20],[0,27],[-29,20],[-39,0]],color)
			path([[30,-9],[43,-15],[58,-9],[60,1],[48,9],[34,8]],color)
			path([[-22,-17],[-6,-34-wave],[8,-27],[-1,-19]],color)
			path([[14,18],[-6,44+wave],[-23,39],[-15,21]],color)
			path([[-38,-2],[-53,0],[-38,6]],color)
			path([[-19,-8],[0,-19],[19,-8],[19,8],[0,19],[-19,8],[-19,-8]],color,1.7)
			ring(Vector2(51,-5),2,color)
		"coral":
			for i in range(5):
				var x := float(i-2)*13.0
				var h := 42.0+float((i*17)%31)
				path([[0,10],[x*0.6,-15],[x,-h],[x-9,-h-12]],color,2.8)
				path([[x*0.8,-h*0.6],[x+15,-h*0.8],[x+19,-h-5]],color,2.0)
		"anemone":
			path([[-24,8],[-22,-10],[0,-16],[22,-10],[24,8],[-24,8]],color)
			for i in range(9):
				var pts := PackedVector2Array()
				for j in range(16):
					var t := float(j)/15.0
					pts.append(Vector2(-18+i*4.5+(i-4)*5.0*t+sin(visual_time*2.0+t*4.0+i)*7*t,-10-t*(30+i%3*7)))
				glow(pts,color,1.9)
		"starfish":
			var pts := PackedVector2Array()
			for i in range(11):
				var a := -PI/2+float(i)*PI/5
				var radius := 35.0+wave*0.3 if i%2==0 else 15.0
				pts.append(Vector2(cos(a),sin(a))*radius)
			glow(pts,color,2.8)
			ring(Vector2.ZERO,6,color)
		"snail":
			path([[-36,12],[-28,3],[17,3],[30,-12],[35,-13],[42,8],[34,15],[-36,15],[-36,12]],color)
			var spiral := PackedVector2Array()
			for i in range(52):
				var a := float(i)*TAU/20
				var radius := float(i)*0.55
				spiral.append(Vector2(-7,-12)+Vector2(cos(a),sin(a))*radius)
			glow(spiral,color,2.6)
			path([[33,-9],[37,-27],[40,-27]],color,1.8)
			path([[29,-9],[27,-25],[30,-27]],color,1.8)
		"seaweed":
			for i in range(5):
				var pts := PackedVector2Array()
				for j in range(20):
					var t := float(j)/19.0
					pts.append(Vector2((i-2)*10.0*t+sin(visual_time*1.2+t*5.0+i)*11.0*t,-t*(55+i%3*14)))
				glow(pts,color,2.4)
		"phyto":
			ring(Vector2.ZERO,14,color,4)
			for i in range(6):
				var a := float(i)*TAU/6
				var p := Vector2(cos(a),sin(a))
				glow(PackedVector2Array([p*15,p*25]),color,3.5)
		"zoo":
			path([[0,-24],[-14,-10],[-12,10],[0,20],[12,10],[14,-10],[0,-24]],color,3.5)
			path([[-7,-14],[-25,-30+wave]],color,3.0)
			path([[7,-14],[25,-30-wave]],color,3.0)
			path([[0,18],[-6,30],[5,38]],color,3.0)
	draw_set_transform(Vector2.ZERO)
