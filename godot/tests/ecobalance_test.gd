extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
var failures:=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(42)
	var scene=Scenes.new()
	scene.start(sim)
	sim.life.set_mode("natural")
	var b=sim.ecology.balance
	b.migration_enabled=false
	for c in sim.creatures:
		check(b.PROFILES.has(c.spec.shape),"species profile")
	# Accelerated stock subsystem test (not a full motion soak).
	for i in range(360):
		b.step(sim,sim.ecology)
		for k in b.stocks:
			check(float(b.stocks[k])>=0.0 and float(b.stocks[k])<=1000.0,"stock bounded")
	check(b.production>0.0 and b.consumed>0.0,"production and uptake")
	check(b.stocks.size()==6,"six resource stocks")
	var snapshot:=Snapshot.capture(sim,scene)
	var restored=Sim.new()
	restored.setup(12)
	check(Snapshot.restore(restored,snapshot),"restore extended snapshot")
	check(restored.ecology.balance.stocks==b.stocks,"stock round trip")
	snapshot.erase("balance")
	check(Snapshot.restore(restored,snapshot),"old snapshot supported")
	print("eco balance tests: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
