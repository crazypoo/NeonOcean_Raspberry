extends SceneTree
const Sim = preload("res://core/ocean_simulation.gd")
const Scene = preload("res://core/scene_engine.gd")
const Column = preload("res://core/water_column.gd")
const Bed = preload("res://core/biogenic_bed.gd")
var failures: int = 0

func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)

func _initialize() -> void:
	OS.set_environment("NEONOCEAN_NATIVE","0")
	OS.unset_environment("NEONOCEAN_MICRO_REFERENCE")
	OS.unset_environment("NEONOCEAN_MICRO")
	OS.set_environment("NEONOCEAN_ASYNC_SIM","0")
	OS.set_environment("NEONOCEAN_BACKGROUND_EXPERIMENT","0")
	var column = Column.new()
	column.configure([{"id":"surface","minDepth":0.0,"maxDepth":200.0},{"id":"twilight","minDepth":200.0,"maxDepth":1000.0},{"id":"deep","minDepth":1000.0,"maxDepth":2000.0}],12.0)
	var initial: float = column.total()
	var before: Array[Dictionary] = column.rows.duplicate(true)
	var down: Dictionary = column.reference_advect(20.0,1.0)
	check(bool(down.ok) and absf(column.total()-initial)<0.000001 and float(column.rows[0].nutrients)<float(before[0].nutrients),"closed downward flux")
	var up: Dictionary = column.reference_advect(-20.0,1.0)
	check(bool(up.ok) and absf(column.total()-initial)<0.000001,"closed upward flux")
	for i in range(1000):
		column.reference_advect(20.0 if i%2==0 else -20.0,0.1)
	check(absf(column.total()-initial)<0.000001,"1000 flux conservation")
	var horizontal_before:PackedFloat64Array=column.packed_spatial()
	var layer_total:float=float(column.rows[0].nutrients)
	var horizontal:Dictionary=column.reference_advect_2d(Vector2(20.0,0.0),1.0)
	check(bool(horizontal.ok) and column.packed_spatial()!=horizontal_before and float(column.rows[0].nutrients)==layer_total,"horizontal mass partition")
	for i in range(1000):
		var receipt:Dictionary=column.reference_advect_2d(Vector2(20.0,5.0) if i%2==0 else Vector2(-20.0,-5.0),0.1)
		check(bool(receipt.ok) and absf(column.total()-initial)<0.000001,"2D dissolved conservation")
	var restored=Column.new()
	var saved:Array[Dictionary]=column.rows.duplicate(true)
	var bands:Array=[]
	for row in saved:
		bands.append({"id":row.id,"minDepth":row.minDepth,"maxDepth":row.maxDepth})
	check(restored.restore(saved,bands,initial) and restored.packed_spatial()==column.packed_spatial(),"spatial save restore")
	var invalid_saved:Array[Dictionary]=saved.duplicate(true)
	invalid_saved[0].horizontalWeights=[1.0,1.0,0.0,0.0,0.0,0.0,0.0,0.0]
	check(not restored.restore(invalid_saved,bands,initial),"invalid spatial save rejected")
	var unchanged: Array[Dictionary] = column.rows.duplicate(true)
	check(not bool(column.reference_advect(20.0,-1.0).ok) and column.rows==unchanged,"invalid flux leaves owner unchanged")
	# Reference or unavailable native solver cannot create a transport permit.
	var no_native:Dictionary=column.advect_shared_boundary(Vector2(4.5,0.0),1.0)
	check(bool(no_native.ok) and column.shared_boundary_budget=={"version":1,"direction":-1,"rows":[]},"reference flux does not accrue native opportunity")
	var opportunity:Array=[]
	for row in column.rows:
		opportunity.append({"id":row.id,"minDepth":row.minDepth,"maxDepth":row.maxDepth,"amount":0.01})
	var budget:Dictionary={"version":1,"direction":0,"rows":opportunity}
	check(column.restore_shared_boundary(budget) and column.shared_boundary_budget==budget,"exact integrated opportunity restore")
	var invalid:Dictionary=budget.duplicate(true)
	invalid.rows[0].maxDepth+=1
	check(not column.restore_shared_boundary(invalid) and column.shared_boundary_budget==budget,"invalid integrated geometry rejects without mutation")
	column.reset_shared_boundary()
	check(column.shared_boundary_budget.rows.is_empty(),"reset discards unused opportunity")
	var bed = Bed.new()
	var seed_bed: Dictionary = bed.state()
	seed_bed.cells["17"]={"reef":0.0,"sediment":4.0,"grass":0.0,"algae":0.0}
	seed_bed.suspended=20.0
	seed_bed.deposited=4.0
	check(bed.restore(seed_bed),"canonical bed fixture")
	for i in range(1000):
		var receipt: Dictionary = bed.advect_sediment(Vector2(12.0,-5.0) if i%2==0 else Vector2(-12.0,5.0),1.0)
		check(bool(receipt.ok) and absf(float(receipt.before)-float(receipt.after))<0.000001,"2D closed bed conservation")
	var end_bed: Dictionary = bed.state()
	check(end_bed.suspended==20.0 and end_bed.deposited==4.0 and end_bed.resuspended==0.0,"no ledger creation")
	check(not bool(bed.advect_sediment(Vector2.ZERO,-1.0).ok) and bed.state()==end_bed,"invalid bed transport atomic")
	var sim = Sim.new()
	check(sim.setup(42),"reference setup")
	var scenes = Scene.new()
	scenes.start(sim)
	check(sim.micro_runtime.enabled,"default reference activation")
	sim.tick()
	var stats: Dictionary = sim.micro_runtime.stats()
	check(bool(stats.frameValid) and int(stats.fields)<=int(stats.fieldLimit),"bounded live tick field")
	check(int(stats.perception.used)<=int(stats.perception.limit),"bounded live tick perception")
	OS.set_environment("NEONOCEAN_MICRO","0")
	sim.micro_runtime.configure(scenes)
	check(not sim.micro_runtime.enabled,"explicit diagnostic opt-out")
	if failures==0:
		print("MICRO reference integration: PASS")
	quit(0 if failures==0 else 1)
