extends SceneTree
const Simulation = preload("res://core/ocean_simulation.gd")
var failures: int = 0
var seen: int = 0

func check(condition: bool, message: String) -> void:
	if not condition:
		push_error(message)
		failures += 1

func _initialize() -> void:
	var a = Simulation.new()
	var b = Simulation.new()
	check(a.setup(17) and b.setup(17), "catalog loads")
	check(a.creatures.size() == 73, "expected initial population")
	check(a.creatures[0].pos == b.creatures[0].pos, "seed reproducibility")
	check(a.drop_food(640, -2) == 0, "reject negative count")
	check(a.drop_food(640, 10, "unknown") == 0, "reject unknown food")
	check(a.drop_food(640, 999) == Simulation.MAX_FOOD, "food cap")
	a.foods.clear()
	a.ocean_event.connect(func(_event: Dictionary): seen += 1)
	var population: Array[Dictionary] = a.creatures.duplicate()
	var c: Dictionary = a.creatures[0]
	# Isolate food consumption from the predator and schooling policies.
	a.creatures.assign([c])
	c.pos = Vector2(640, 320)
	c.satiety = 30.0
	a.foods.append({"pos":c.pos, "kind":"flake", "age":0.0, "speed":0.0, "used":false})
	a.tick()
	check(a.consumed == 1 and seen == 1, "feeding emits exactly one event")
	check(a.foods.is_empty(), "food removed after eating")
	a.creatures.assign(population)
	for i in range(900):
		a.tick()
	for creature in a.creatures:
		var p: Vector2 = creature.pos
		check(p.is_finite() and p.x >= -640 and p.x <= 1920 and p.y >= 0 and p.y <= Simulation.SIZE.y, "bounded finite movement")
	print("NeonOcean simulation checks: ", "PASS" if failures == 0 else "FAIL")
	quit(0 if failures == 0 else 1)
