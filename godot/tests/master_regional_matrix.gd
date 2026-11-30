extends SceneTree
# Deterministic seeded smoke matrix, not a 72-hour physical or reduced-cadence soak.
const Sim=preload("res://core/ocean_simulation.gd")
const Catalog=preload("res://core/ocean_catalog.gd")
const Bootstrap=preload("res://core/world_bootstrap.gd")
const Scenes=preload("res://core/scene_engine.gd")
var failed:=false

func sample(ocean:Dictionary,biome:Dictionary,seed:int,ticks:int) -> Dictionary:
	var sim=Sim.new()
	sim.setup(seed,false)
	var scenes=Scenes.new()
	var record={"schemaVersion":1,"requestId":"00000000-0000-4000-8000-000000000001","modeRevision":0,"lifetimeRevision":0,"config":{"catalogVersion":1,"oceanId":ocean.id,"biomeId":biome.id,"mode":"natural","timeScale":1,"acceptProvisional":true}}
	var ok:bool=Bootstrap.generate(sim,scenes,record)
	if not ok:
		return {"ready":false,"population":sim.creatures.size()}
	sim.world_ready=true
	for i in range(ticks):
		sim.tick()
	var b=sim.ecology.balance
	var gate:Dictionary=b.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
	var five:Dictionary=b.material.summary(sim.creatures,sim.ecology.nutrients,b.stock_total(),sim.ecology.waste_total())
	return {"fivePoolResidual":five.residual,"ready":true,"population":sim.creatures.size(),"reserved":sim.life.reserved_count(),"lineage":sim.life.lineage.size(),"lifeClock":sim.life.clock,"births":sim.life.births,"deaths":sim.life.deaths,"stocks":b.stocks.duplicate(true),"oxygen":sim.ecology.oxygen,"quality":sim.ecology.quality,"residual":gate.residual,"sixPoolPassed":gate.passed}

func _initialize() -> void:
	var catalog=Catalog.new()
	if not catalog.load_catalog():
		quit(1)
		return
	var ticks:=300
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--ticks="):
			ticks=int(arg.trim_prefix("--ticks="))
	if ticks<300 or ticks>30000:
		push_error("ticks outside smoke matrix bounds")
		quit(1)
		return
	var cases:=0
	for ocean in catalog.oceans():
		for biome in catalog.biomes(ocean.id):
			for seed in [42,91,137]:
				var first:=sample(ocean,biome,seed,ticks)
				var second:=sample(ocean,biome,seed,ticks)
				var valid:bool=first==second and first.ready==biome.runtime.ready
				if first.ready:
					valid=valid and int(first.population)+int(first.reserved)<=100 and int(first.lineage)+int(first.reserved)<=4096 and is_finite(float(first.lifeClock)) and is_finite(float(first.residual)) and is_finite(float(first.fivePoolResidual)) and absf(float(first.fivePoolResidual))<0.005
					for value in first.stocks.values():
						valid=valid and is_finite(float(value)) and float(value)>=0.0
				else:
					valid=valid and first.population==0
				print(JSON.stringify({"biome":biome.id,"seed":seed,"ticks":ticks,"deterministic":first==second,"valid":valid,"metrics":first}))
				if not valid:
					failed=true
				cases+=1
	print("regional seeded smoke matrix cases=",cases," ","FAIL" if failed or cases!=45 else "PASS")
	quit(1 if failed or cases!=45 else 0)
