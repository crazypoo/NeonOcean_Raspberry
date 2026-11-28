extends Node2D
const Simulation = preload("res://core/ocean_simulation.gd")
const SIZE := Vector2(1280, 720)
const BG := Color("#02070c")
var sim = Simulation.new()
const FeedingIPC = preload("res://core/feeding_ipc.gd")
var feeding_ipc = FeedingIPC.new()
const ResourceCatalog = preload("res://core/resource_catalog.gd")
var resource_catalog = ResourceCatalog.new()
var accumulator: float = 0.0
var visual_time: float = 0.0
var expressions: Array[Dictionary] = []
var debug_visible: bool = false

func _ready() -> void:
	if not sim.setup():
		push_error("Invalid bundled species catalog")
		get_tree().quit(1)
		return
	sim.ocean_event.connect(_on_event)
	Engine.max_fps = 60
	feeding_ipc.start(sim)
	resource_catalog.start(sim)

func _process(delta: float) -> void:
	feeding_ipc.poll()
	resource_catalog.poll(delta)
	visual_time += delta
	accumulator = minf(accumulator + delta, 0.2)
	while accumulator >= Simulation.STEP:
		sim.tick()
		accumulator -= Simulation.STEP
	for event in expressions:
		event.age += delta
	expressions = expressions.filter(func(e: Dictionary) -> bool: return float(e.age) < 1.6)
	queue_redraw()

func _on_event(event: Dictionary) -> void:
	if expressions.size() >= 6:
		expressions.pop_front()
	event.age = 0.0
	expressions.append(event)

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		sim.drop_food(get_global_mouse_position().x)
	if event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_SPACE:
				sim.drop_food(SIZE.x * 0.5)
			KEY_F11:
				var full := DisplayServer.window_get_mode() == DisplayServer.WINDOW_MODE_FULLSCREEN
				DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED if full else DisplayServer.WINDOW_MODE_FULLSCREEN)
			KEY_F3:
				debug_visible = not debug_visible
			KEY_ESCAPE:
				if DisplayServer.window_get_mode() == DisplayServer.WINDOW_MODE_FULLSCREEN:
					DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED)
				else:
					get_tree().quit()

func glow(points: PackedVector2Array, color: Color, width: float = 2.4) -> void:
	draw_polyline(points, Color(color, 0.10), width * 3.8, true)
	draw_polyline(points, Color(color, 0.24), width * 2.0, true)
	draw_polyline(points, color, width, true)

func path(coords: Array, color: Color, width: float = 2.4) -> void:
	var points := PackedVector2Array()
	for xy in coords:
		points.append(Vector2(float(xy[0]), float(xy[1])))
	glow(points, color, width)

func ring(pos: Vector2, radius: float, color: Color, width: float = 1.6) -> void:
	draw_arc(pos, radius, 0, TAU, 22, Color(color, 0.15), width * 3, true)
	draw_arc(pos, radius, 0, TAU, 22, color, width, true)

func _draw() -> void:
	draw_set_transform(Vector2.ZERO)
	draw_rect(Rect2(Vector2.ZERO, SIZE), BG)
	var t := visual_time
	for i in range(16):
		var x := float(25 + i * 79)
		var h := float(45 + (i * 29) % 95)
		var pts := PackedVector2Array()
		for j in range(21):
			var f := float(j) / 20.0
			pts.append(Vector2(x + sin(t * 1.1 + f * 4.5 + i) * 16.0 * f, SIZE.y - 5 - h * f))
		glow(pts, Color("#36E7A2"), 2.1)
	for i in range(24):
		var p := Vector2(18 + (i * 137) % 1230 + sin(t * 0.9 + i) * 7, SIZE.y - fposmod(t * (18 + i % 5 * 5) + i * 83, SIZE.y))
		ring(p, float(2 + i % 6), Color("#428EAF"), 1.0)
	for food in sim.foods:
		var c := Color("#FFDC72")
		draw_circle(food.pos, 6.0, Color(c, 0.12))
		draw_circle(food.pos, 2.8, c)
	for creature in sim.creatures:
		_draw_creature(creature)
	draw_set_transform(Vector2.ZERO)
	var font := ThemeDB.fallback_font
	for event in expressions:
		var pos: Vector2 = event.position
		var label: String = event.text
		var size := 16
		pos += Vector2(-font.get_string_size(label, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x * 0.5, -35.0 - float(event.age) * 16.0)
		draw_string(font, pos, label, HORIZONTAL_ALIGNMENT_LEFT, -1, size, Color(1, 0.85, 0.45, 1.0 - float(event.age) / 1.6))
	if debug_visible:
		draw_string(font, Vector2(16, 26), "FPS %d | creatures %d | food %d | eaten %d" % [Engine.get_frames_per_second(), sim.creatures.size(), sim.foods.size(), sim.consumed], HORIZONTAL_ALIGNMENT_LEFT, -1, 18, Color.WHITE)

func _draw_creature(c: Dictionary) -> void:
	var spec: Dictionary = c.spec
	var color := Color(str(spec.color))
	var s: float = float(spec.scale)
	var wave := sin(visual_time * 7.0 + float(c.phase)) * 5.0
	var direction: float = float(c.dir)
	if spec.shape == "jelly" or spec.shape == "squid":
		direction = 1.0
	draw_set_transform(c.pos, 0.0, Vector2(s * direction, s))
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
	draw_set_transform(Vector2.ZERO)
