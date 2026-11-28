extends SceneTree
const Bridge = preload("res://core/feeding_ipc.gd")
const Simulation = preload("res://core/ocean_simulation.gd")

func _initialize() -> void:
	var sim = Simulation.new()
	if not sim.setup():
		quit(1)
		return
	var bridge = Bridge.new()
	bridge.sim = sim
	bridge.token = "01234567890123456789012345678901"
	var request := {"token": bridge.token, "id": "test:1", "op": "drop", "count": 4, "food": "flake", "x": 500}
	var first: Dictionary = bridge.handle(request)
	var replay: Dictionary = bridge.handle(request)
	var ok: bool = first.get("accepted") == 4 and replay == first and sim.foods.size() == 4
	request.count = 5
	ok = ok and not bridge.handle(request).get("ok", false)
	request.token = "wrong"
	ok = ok and not bridge.handle(request).get("ok", false) and sim.foods.size() == 4
	print("feeding IPC receipt test: ", "PASS" if ok else "FAIL")
	quit(0 if ok else 1)
