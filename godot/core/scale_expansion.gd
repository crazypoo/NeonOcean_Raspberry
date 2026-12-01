extends RefCounted
const Balance=preload("res://core/ecobalance.gd")
const Capacity=preload("res://core/capacity_contract.gd")
const MAX_BATCH:=12
const RESERVE:=20

static func normalize(raw:Variant) -> Dictionary:
	if not raw is Dictionary or raw.is_empty() or raw.size()>MAX_BATCH:
		return {}
	var out:Dictionary={}
	var total:=0
	var keys:Array=raw.keys()
	for key in keys:
		if not key is String:
			return {}
	keys.sort()
	for sid in keys:
		var n:Variant=raw[sid]
		if not sid is String or sid.is_empty() or sid.length()>48 or not (n is int or n is float) or not is_finite(float(n)) or n<1 or n>MAX_BATCH or n!=int(n):
			return {}
		total+=int(n)
		out[sid]=int(n)
	return out if total<=MAX_BATCH else {}

# Independent conservative game-stock budget. The demand envelope is a
# fixed 4-unit sqrt(mass) recruitment index, not a physical daily ration.
# Allocate one shared stock allowance, not a new allowance per species.
static func budget(sim,additions:Dictionary) -> Dictionary:
	var demand:Dictionary={}
	var available:Dictionary={}
	for key in Balance.STOCK_KEYS:
		demand[key]=0.0
		available[key]=maxf(0.0,float(sim.ecology.balance.stocks.get(key,0.0))-35.0)
	for c in sim.creatures:
		if not Balance.proxy_stock(c.spec).is_empty() or Balance.FoodWeb.producer(c.spec):
			continue
		var options:Array=Balance.individual_stock_options(c)
		if not options.is_empty():
			var per:=sqrt(Balance.biomass(c))/float(options.size())
			for key in options:
				if demand.has(key):
					demand[key]+=per
	# Broods and pairs retain their existing allocation; no spending it twice.
	var live:Dictionary={}
	for c in sim.creatures:
		live[c.uuid]=c
	for row in sim.life.broods:
		add_reserve(demand,row.spec,int(row.count))
	for row in sim.life.pairs:
		if live.has(row.a):
			add_reserve(demand,live[row.a].spec,int(row.count))
	var defs:Dictionary=sim.population_definitions()
	var additional:Dictionary={}
	for key in Balance.STOCK_KEYS:
		additional[key]=0.0
	var body_import:=0.0
	for sid in additions:
		if not defs.has(sid):
			return {"ready":false,"reason":"species_unavailable"}
		var spec:Dictionary=defs[sid]
		if not Balance.proxy_stock(spec).is_empty():
			continue
		var sample:Dictionary={"spec":spec,"stage":"adult","genome":{"size":1.1}}
		var mass:=Balance.structural_mass(sample)
		body_import+=mass*int(additions[sid])
		if Balance.FoodWeb.producer(spec):
			if float(sim.ecology.light)<0.15 or float(sim.ecology.nutrients)<2.0:
				return {"ready":false,"reason":"resource_budget_insufficient"}
			continue
		var options:Array=Balance.stock_options(spec)
		if options.is_empty():
			return {"ready":false,"reason":"resource_budget_insufficient"}
		var per:=maxf(4.0,sqrt(mass)*4.0)*int(additions[sid])/float(options.size())
		for key in options:
			if not additional.has(key):
				return {"ready":false,"reason":"resource_budget_insufficient"}
			additional[key]+=per
	var ready:=float(sim.ecology.oxygen)>=45.0 and float(sim.ecology.quality)>=50.0
	var rows:Dictionary={}
	for key in Balance.STOCK_KEYS:
		var free:=maxf(0.0,float(available[key])-float(demand[key]))
		ready=ready and float(additional[key])<=free+0.000001
		rows[key]={"supply":available[key],"existingDemand":demand[key],"additionalDemand":additional[key],"remaining":free}
	return {"ready":ready,"reason":"" if ready else "resource_budget_insufficient","stockBudget":rows,"bodyImportUpper":body_import,"model":"game_recruitment_index_v1"}

static func add_reserve(demand:Dictionary,spec:Dictionary,n:int) -> void:
	var options:=Balance.stock_options(spec)
	for key in options:
		if demand.has(key):
			demand[key]+=float(n)/maxf(1.0,float(options.size()))

# Called ONLY on the isolated persistence candidate, never the live world.
# Failed partial registration is discarded by the transaction owner.
static func apply(sim,additions:Dictionary) -> Dictionary:
	var total:=0
	for sid in additions:
		total+=int(additions[sid])
	if total>sim.life.available(sim) or sim.creatures.size()+sim.life.reserved_count()+total>Capacity.RELEASE_RESIDENTS-RESERVE:
		return {"ok":false,"error":"birth_reserve_required"}
	var policy:Variant=JSON.parse_string(FileAccess.get_file_as_string("res://data/scale_founder_policy.json"))
	if not policy is Dictionary:
		return {"ok":false,"error":"invalid"}
	var defs:Dictionary=sim.population_definitions()
	var new_managed:=0
	for sid in additions:
		if not policy.expandable.has(sid) or not sim.bundled_region_specs.has(sid) or not defs.has(sid) or defs[sid]!=sim.bundled_region_specs[sid]:
			return {"ok":false,"error":"species_unavailable"}
		var reason:String=sim.habitat_reason(sid,"strict")
		if reason!="ok":
			return {"ok":false,"error":reason}
		new_managed+=int(not sim.population_managed.has(sid))
	if sim.population_managed.size()+new_managed>128:
		return {"ok":false,"error":"capacity_or_species"}
	var forecast:=budget(sim,additions)
	if not forecast.ready:
		return {"ok":false,"error":forecast.reason}
	var affected:Array=[]
	for sid in additions:
		var spec:Dictionary=defs[sid]
		for i in range(int(additions[sid])):
			var pos:=Vector2(sim.rng.randf_range(100,1180),sim.rng.randf_range(float(spec.min_y),float(spec.max_y)))
			if sim.ecology.habitat.active():
				var layer:Dictionary=sim.habitat_spawn_layer(spec,pos.y,false,true)
				if layer.is_empty():
					return {"ok":false,"error":"depth_mismatch"}
				pos.y=float(layer.y)
			var c:Dictionary=sim._register_individual(spec,pos,-1.0 if sim.rng.randf()<0.5 else 1.0)
			if c.is_empty() or sim.lifecycle_fault:
				return {"ok":false,"error":"candidate_invalid"}
			affected.append(c.uuid)
		sim.population_managed[sid]=true
	var gate:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
	if not sim.graph_consistent() or not gate.passed or affected.size()!=total:
		return {"ok":false,"error":"candidate_invalid"}
	return {"ok":true,"affected":affected}
