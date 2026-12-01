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

# The last cell receives the remainder, so no duplicated resource allowance.
static func allocate(rows:Array,stocks:Dictionary) -> void:
	for key in STOCK_KEYS:
		var supply:=maxf(0.0,float(stocks.get(key,0.0))-STOCK_FLOOR)
		var total_weight:=0.0
		for row in rows:
			# Resident/reservation demand weights reflect shared access, while
			# a nonzero base makes an empty cell eligible for future settlement.
			total_weight+=1.0+float(row.demand[key])
		var remaining:=supply
		for i in range(rows.size()):
			var row:Dictionary=rows[i]
			var share:=remaining if i==rows.size()-1 else minf(remaining,supply*(1.0+float(row.demand[key]))/total_weight)
			remaining=maxf(0.0,remaining-share)
			row.allowance[key]=share
			row.surplus[key]=maxf(0.0,share-float(row.demand[key]))

static func build(sim,previous:Dictionary={}) -> Array[Dictionary]:
	var rows:=blank()
	var live:Dictionary={}
	var credited:=false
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
		if not credited and not previous.is_empty() and pair.a==previous.get("a") and pair.b==previous.get("b") and pair.get("ready")==previous.get("ready") and pair.count==previous.get("count"):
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
	var slot_limit:=ceili(float(sim.MAX_VISIBLE_CREATURES)/12.0)
	var slots:=maxi(0,slot_limit-int(row.residentSlots)-int(row.reservedBirths))
	if sim.ecology.Balance.FoodWeb.producer(c.spec):
		return mini(requested,slots)
	var options:Array=sim.ecology.Balance.individual_stock_options(c)
	var supply:=0.0
	for key in STOCK_KEYS:
		if options.has(key):
			supply+=float(row.surplus[key])
	var per_child:=maxf(4.0,sqrt(sim.ecology.Balance.biomass(c))*4.0)
	return mini(requested,mini(slots,floori(supply/per_child)))
