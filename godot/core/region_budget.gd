extends RefCounted
## Allocation of shared WORLD stock surplus to regional recruitment budgets.
## These are non-spendable admission allowances, not physical stock pools.
## Existing residents, migration and already-reserved broods are never evicted.
const Regions=preload("res://core/region_index.gd")
const N:=Regions.COLS*Regions.ROWS
const STOCK_KEYS=["phyto","zoo","krill","seaweed","forage","benthos"]
const STOCK_FLOOR:=35.0

static func blank() -> Array[Dictionary]:
	var rows:Array[Dictionary]=[]
	for i in range(N):
		var d:Dictionary={}
		for key in STOCK_KEYS:
			d[key]=0.0
		rows.append({"region":i,"residentSlots":0,"reservedBirths":0,"demand":d,"allowance":d.duplicate(),"surplus":d.duplicate()})
	return rows

static func add_demand(row:Dictionary,options:Array,amount:float) -> void:
	var valid:Array=[]
	for key in options:
		if STOCK_KEYS.has(key) and not valid.has(key):
			valid.append(key)
	if valid.is_empty():
		return
	for key in valid:
		row.demand[key]+=maxf(0.0,amount)/float(valid.size())

# First cover existing world demand. During a stock shortage no region
# can acquire recruitment surplus by transferring a deficit elsewhere.
# Remaining allowances are weighted by the projected water-layer suitability.
# All units remain gameplay resource indices, not measured biomass/area.
static func allocate(rows:Array,stocks:Dictionary) -> void:
	for key in STOCK_KEYS:
		var supply:=maxf(0.0,float(stocks.get(key,0.0))-STOCK_FLOOR)
		var total_demand:=0.0
		var total_weight:=0.0
		for row in rows:
			total_demand+=float(row.demand[key])
			total_weight+=maxf(0.0,float(row.get("weights",{}).get(key,1.0)))
		var covered:=minf(supply,total_demand)
		var surplus:=maxf(0.0,supply-covered)
		var remaining:=covered
		var remaining_surplus:=surplus
		for i in range(rows.size()):
			var row:Dictionary=rows[i]
			var demand:=float(row.demand[key])
			var weight:=maxf(0.0,float(row.get("weights",{}).get(key,1.0)))
			var existing:=minf(remaining,covered*demand/total_demand) if total_demand>0.0 else 0.0
			var extra:=minf(remaining_surplus,surplus*weight/total_weight) if total_weight>0.0 else 0.0
			remaining=maxf(0.0,remaining-existing)
			remaining_surplus=maxf(0.0,remaining_surplus-extra)
			row.allowance[key]=existing+extra
			row.surplus[key]=extra
		# Rounding remainder stays unallocated; no arbitrary last-cell grant.
		# An entirely unsuitable water column has no recruitment allowance.

static func layer_weights(oxygen:float,light:float,nutrients:float,depth_fraction:float) -> Dictionary:
	var o:=clampf((oxygen-40.0)/50.0,0.0,1.0)
	var l:=clampf(light,0.0,1.0)
	var n:=clampf(nutrients/12.0,0.0,1.0)
	var z:=clampf(depth_fraction,0.0,1.0)
	# Explicit conservative gameplay coefficients: photosynthetic stocks
	# require light; bottom-associated stock favors the lower water column.
	return {"phyto":o*l*n,"seaweed":o*l*n*(0.5+0.5*z),"zoo":o*(0.25+0.75*l),"krill":o*(0.5+0.5*l),"forage":o,"benthos":o*(0.25+0.75*z)}

static func build(sim,previous:Dictionary={}) -> Array[Dictionary]:
	var rows:=blank()
	var live:Dictionary={}
	var credited:=false
	var verified:bool=not previous.is_empty() and sim.life.owns_pair_reservation(previous)
	for row in rows:
		var y:float=Regions.bounds(int(row.region)).get_center().y
		var habitat=sim.ecology.habitat
		var o:float=habitat.oxygen_at(y,sim.ecology.oxygen)
		var l:float=habitat.light_at(y,sim.ecology.light)
		var n:float=habitat.column.concentration_at(habitat.depth(y),sim.ecology.nutrients) if habitat.active() else float(sim.ecology.nutrients)
		row["water"]={"oxygenIndex":o,"lightIndex":l,"nutrientIndex":n,"depthMeters":habitat.depth(y)}
		row["weights"]=layer_weights(o,l,n,y/720.0)
	for c in sim.creatures:
		live[c.uuid]=c
		var region:=Regions.cell(c.pos)
		if region<0:
			continue
		var row:Dictionary=rows[region]
		row.residentSlots+=1
		# Proxy rows represent existing stocks; do not count them as
		# independent biological consumers.
		if sim.ecology.Balance.proxy_stock(c.spec).is_empty():
			add_demand(row,sim.ecology.Balance.individual_stock_options(c),sqrt(sim.ecology.Balance.biomass(c)))
	for pair in sim.life.pairs:
		# Credit only the identical converting reservation, never a count
		# borrowed from an unrelated region or another pair.
		if not credited and verified and pair.a==previous.get("a") and pair.b==previous.get("b") and pair.get("ready")==previous.get("ready") and pair.count==previous.get("count"):
			credited=true
			continue
		var parent:Dictionary=live.get(pair.a,{})
		if parent.is_empty():
			continue
		var region:=Regions.cell(parent.pos)
		if region<0:
			continue
		rows[region].reservedBirths+=int(pair.count)
		add_demand(rows[region],sim.ecology.Balance.stock_options(parent.spec),float(pair.count))
	for brood in sim.life.broods:
		var region:=Regions.cell(brood.pos)
		if region<0:
			continue
		rows[region].reservedBirths+=int(brood.count)
		add_demand(rows[region],sim.ecology.Balance.stock_options(brood.spec),float(brood.count))
	allocate(rows,sim.ecology.balance.stocks)
	return rows

static func slot_limit(world_limit:int) -> int:
	return ceili(float(world_limit)/12.0)

static func slot_room(row:Dictionary,world_limit:int) -> int:
	return maxi(0,slot_limit(world_limit)-int(row.residentSlots)-int(row.reservedBirths))

# Report both constraints even if admission enforcement is disabled.
# Resource surplus is stock-specific; it is not a universal fish count.
static func constraints(sim,rows:Array) -> Dictionary:
	var out:Array[Dictionary]=[]
	var reserved:=0
	var totals:Dictionary={}
	for key in STOCK_KEYS:
		totals[key]={"demand":0.0,"allowance":0.0,"surplus":0.0}
	for row in rows:
		reserved+=int(row.reservedBirths)
		var deficit:Dictionary={}
		for key in STOCK_KEYS:
			var d:float=row.demand[key]
			var a:float=row.allowance[key]
			deficit[key]=maxf(0.0,d-a)
			totals[key].demand+=d
			totals[key].allowance+=a
			totals[key].surplus+=float(row.surplus[key])
		out.append({"region":row.region,"residentSlots":row.residentSlots,"reservedBirths":row.reservedBirths,"slotLimit":slot_limit(sim.runtime_capacity_limit),"slotRoom":slot_room(row,sim.runtime_capacity_limit),"resourceSurplus":row.surplus.duplicate(),"resourceDeficit":deficit})
	var valid: bool = reserved==sim.life.reserved_count()
	for key in STOCK_KEYS:
		var pool:Dictionary=totals[key]
		var supply:=maxf(0.0,float(sim.ecology.balance.stocks.get(key,0.0))-STOCK_FLOOR)
		pool["supply"]=supply
		valid=valid and float(pool.allowance)<=supply+0.000001 and float(pool.surplus)<=maxf(0.0,supply-float(pool.demand))+0.000001
	return {"version":1,"regions":out,"globalSlotRoom":sim.life.available(sim),"reservedBirths":reserved,"worldStockBudget":totals,"valid":valid,"units":"game_stock_index","physicalStockScope":"world","admissionEnabled":sim.scale_region_budget_enabled}

static func room(sim,c:Dictionary,requested:int,previous:Dictionary={}) -> int:
	if requested<=0:
		return 0
	var region:=Regions.cell(c.pos)
	if region<0:
		return 0
	var rows:=build(sim,previous)
	var row:Dictionary=rows[region]
	# Provisional spatial density cap: half of the world contains the
	# normal activity band; hidden cells remain eligible, with the
	# global admission gate always authoritative.
	var slots:=slot_room(row,sim.runtime_capacity_limit)
	var habitat=sim.ecology.habitat
	var y:float=c.pos.y
	var oxygen:float=habitat.oxygen_at(y,sim.ecology.oxygen)
	var light:float=habitat.light_at(y,sim.ecology.light)
	var nutrients:float=habitat.column.concentration_at(habitat.depth(y),sim.ecology.nutrients) if habitat.active() else float(sim.ecology.nutrients)
	if oxygen<40.0 or float(sim.ecology.quality)<45.0:
		return 0
	if sim.ecology.Balance.FoodWeb.producer(c.spec):
		return mini(requested,slots) if light>=0.15 and nutrients>=2.0 else 0
	var options:Array=sim.ecology.Balance.individual_stock_options(c)
	var supply:=0.0
	for key in STOCK_KEYS:
		if options.has(key):
			supply+=float(row.surplus[key])
	var per_child:=maxf(4.0,sqrt(sim.ecology.Balance.biomass(c))*4.0)
	return mini(requested,mini(slots,floori(supply/per_child)))
