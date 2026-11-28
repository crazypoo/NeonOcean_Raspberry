extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
func _initialize() -> void:
	var a=Sim.new()
	var b=Sim.new()
	a.setup(72)
	b.setup(72)
	a.parallel_neighbors=false
	b.parallel_neighbors=true
	# Compare exact read-only steering outputs on the same initial snapshot, without UUID identity differences.
	for i in range(90):
		a.tick()
		b.tick()
		if a.creatures.size()!=b.creatures.size():
			push_error("population mismatch")
			quit(1)
			return
		for j in range(a.creatures.size()):
			if a.creatures[j].pos.distance_to(b.creatures[j].pos)>0.01 or a.creatures[j].vel.distance_to(b.creatures[j].vel)>0.01:
				push_error("parallel neighbor mismatch")
				quit(1)
				return
	print("parallel neighbor steering parity: PASS")
	quit()
