extends SceneTree
const Sim = preload("res://core/ocean_simulation.gd")
const Grid = preload("res://core/spatial_grid.gd")
var failures: int = 0

func check(ok: bool, label: String) -> void:
	if not ok:
		failures += 1
		push_error(label)

func _initialize() -> void:
	var sim = Sim.new()
	if not sim.setup(2026):
		quit(1)
		return
	var ids: Dictionary = {}
	var anchor: Dictionary = {}
	var migrant: Dictionary = {}
	for c in sim.creatures:
		ids[c.spec.id] = true
		if c.spec.id == "seaweed":
			anchor = c
		if c.spec.id == "blue_whale":
			migrant = c
	check(ids.size() == 26 and sim.creatures.size() == 80, "complete species and population")
	var anchor_pos: Vector2 = anchor.pos
	var whale_id: int = migrant.id
	# Isolate migration from new food-web and habitat goals.
	sim.ecology.predation_enabled=false
	sim.ecology.territory_enabled=false
	sim.ecology.symbiosis_enabled=false
	sim.life.breeding_enabled=false
	migrant.pos = Vector2(1270, 160)
	migrant.dir = 1.0
	migrant.vel = Vector2(30, 0)
	var grid = Grid.new()
	var pts: Array[Vector2] = [Vector2(-20,0), Vector2(20,0), Vector2(1000,0)]
	grid.rebuild(pts)
	var near: Array[int] = grid.nearby(Vector2.ZERO, 100.0)
	check(near.has(0) and near.has(1) and not near.has(2), "spatial grid negative boundary")
	var left_screen := false
	var returned := false
	var was_hidden := false
	for i in range(3600):
		sim.tick()
		var p: Vector2 = migrant.pos
		if p.x > Sim.SIZE.x or p.x < 0.0:
			left_screen = true
			was_hidden = true
		elif was_hidden:
			returned = true
		if returned and i > 900:
			break
	check(left_screen and returned and migrant.id == whale_id, "migrant exits and returns retaining identity")
	check(anchor.pos == anchor_pos and anchor.vel == Vector2.ZERO, "anchored seaweed remains fixed")
	for c in sim.creatures:
		var p: Vector2 = c.pos
		var bounds: Vector2 = Sim.Behavior.bounds(c.spec.shape)
		check(p.is_finite() and p.x >= bounds.x and p.x <= bounds.y and p.y >= float(c.spec.min_y) and p.y <= float(c.spec.max_y), "habitat bounds " + str(c.spec.id))
	check(sim.creatures.size() == 80, "nonlethal world preserves population")
	# Deterministic local predator encounter and food-independent flee response.
	var predator_test = Sim.new()
	predator_test.setup(9)
	var prey: Dictionary = predator_test.creatures[0]
	var shark: Dictionary = {}
	for c in predator_test.creatures:
		if c.spec.id == "shark":
			shark = c
	predator_test.creatures.assign([prey, shark])
	prey.pos = Vector2(600, 320)
	prey.dir = -1.0
	prey.vel = Vector2.ZERO
	shark.pos = Vector2(560, 320)
	shark.vel = Vector2.ZERO
	shark.satiety = 50.0 # Explicitly hungry predator; healthy founders no longer start hungry.
	predator_test.tick()
	check(prey.action == "escape" and prey.vel.x > 0.0, "school fish steers away from predator")
	check(shark.action == "pursuit", "shark pursues without killing prey")
	check(predator_test.creatures.size() == 2, "pursuit remains nonlethal")
	print("world and species tests: ", "PASS" if failures == 0 else "FAIL")
	quit(0 if failures == 0 else 1)
