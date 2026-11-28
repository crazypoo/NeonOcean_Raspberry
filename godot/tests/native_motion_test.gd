extends SceneTree
const Native=preload("res://core/native_motion.gd")
const Behavior=preload("res://core/ocean_behavior.gd")
const Solver=preload("res://core/neighbor_solver.gd")
const Grid=preload("res://core/spatial_grid.gd")
func _initialize() -> void:
	var native=Native.new()
	native.start()
	if not native.active():
		if OS.get_environment("NEONOCEAN_REQUIRE_NATIVE")=="1":
			push_error("native module required")
			quit(1)
			return
		print("native absent; script fallback: PASS")
		quit()
		return
	var shapes:=PackedInt32Array()
	var speeds:=PackedFloat64Array()
	var phases:=PackedFloat64Array()
	var dirs:=PackedFloat64Array()
	for i in range(23):
		shapes.append(i)
		speeds.append(20.0+i)
		phases.append(float(i)*0.21)
		dirs.append(-1.0 if i%2==0 else 1.0)
	var actual: PackedVector2Array=native.kernel.desired_batch(shapes,speeds,phases,dirs,3.1)
	if actual.size()!=23:
		push_error("native shape length")
		quit(1)
		return
	for i in range(23):
		var expected:=Behavior.desired({"spec":{"shape":Native.SHAPES[i],"speed":speeds[i]},"phase":phases[i],"dir":dirs[i]},3.1)
		if expected.distance_to(actual[i])>0.001:
			push_error("native desired mismatch "+Native.SHAPES[i])
			quit(1)
			return
	var solver=Solver.new()
	solver.positions=[]
	solver.velocities=[]
	solver.shapes=[]
	solver.species_ids=[]
	solver.diets=[]
	solver.predators=[]
	solver.hungry=[]
	solver.schooling=[]
	solver.escape=[]
	solver.eligible=[]
	var codes:=PackedInt32Array()
	var species:=PackedInt32Array()
	var masks:=PackedInt32Array()
	for i in range(100):
		solver.positions.append(Vector2(i*17%190,i*29%230))
		solver.velocities.append(Vector2(i%13,i%7))
		solver.shapes.append(Native.SHAPES[i%23])
		solver.species_ids.append(str(i%5))
		solver.diets.append(Native.SHAPES)
		solver.predators.append(true)
		solver.hungry.append(true)
		solver.schooling.append(true)
		solver.escape.append(true)
		solver.eligible.append(true)
		codes.append(i%23)
		species.append(i%5)
		masks.append(0x7fffff)
	solver.grid=Grid.new()
	solver.grid.rebuild(solver.positions)
	solver.solve()
	var expected: Array[Vector3]=solver.results.duplicate()
	solver.solve_native(native.kernel,PackedVector2Array(solver.positions),PackedVector2Array(solver.velocities),codes,species,masks,0,1,true)
	for i in range(100):
		if expected[i].distance_to(solver.results[i])>0.01:
			push_error("native neighbor mismatch")
			quit(1)
			return
	print("native all species/neighbor parity: PASS (",native.backend,")")
	quit()
