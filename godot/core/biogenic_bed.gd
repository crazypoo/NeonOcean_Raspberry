extends RefCounted
## A bounded projected mineral substrate, separate from the nutritional
## five-pool and structural-body shadow ledgers. No food or living biomass
## is created by these transfers. All quantities are model units.
## Sources: https://oceanacidification.noaa.gov/oap_pubs/low-net-carbonate-accretion-characterizes-floridas-coral-reef/
## https://ocean.si.edu/ocean-life/plants-algae/seagrass-and-seagrass-beds
const Graph=preload("res://core/world_graph.gd")
const COLS:=16
const ROWS:=3
const OPENING:=24.0
const CELL_LIMIT:=6.0
var graph_kernel=null
# A single stable projection handle for the internal native writer.
# Ordinary readers receive a detached nested dictionary.
var _state:Dictionary=opening_state()
var cells:Dictionary:
	get:
		if Graph.read_isolated(graph_kernel):
			var published:Dictionary=Graph.read(graph_kernel,"bed",_state)
			return published.cells
		return _state.cells.duplicate(true)
var carbonate:float:
	get:
		return float(_state.carbonate)
var suspended:float:
	get:
		return float(_state.suspended)
var accreted:float:
	get:
		return float(_state.accreted)
var dissolved:float:
	get:
		return float(_state.dissolved)
var deposited:float:
	get:
		return float(_state.deposited)
var resuspended:float:
	get:
		return float(_state.resuspended)

static func opening_state() -> Dictionary:
	return {"revision":1,"carbonateOpening":OPENING,"sedimentOpening":OPENING,"carbonate":OPENING,"suspended":OPENING,"accreted":0.0,"dissolved":0.0,"deposited":0.0,"resuspended":0.0,"cells":{}}

func _graph_binding_root() -> Dictionary:
	return _state

func _publish(candidate:Dictionary) -> bool:
	if graph_kernel!=null and graph_kernel.has_method("bed_commit") and graph_kernel.graph_active():
		if not graph_kernel.bed_commit(_state,candidate):
			push_error("native benthic bed transaction rejected")
			return false
		return true
	_state.merge(candidate.duplicate(true),true)
	return true

func clear() -> void:
	_publish(opening_state())

static func index_at(pos:Vector2) -> int:
	return clampi(int(floor(pos.x/80.0)),0,COLS-1)+COLS*clampi(roundi((pos.y-550.0)/60.0),0,ROWS-1)

static func center(index:int) -> Vector2:
	return Vector2(40.0+float(index%COLS)*80.0,550.0+float(floori(float(index)/COLS))*60.0)

static func blank() -> Dictionary:
	return {"reef":0.0,"sediment":0.0,"grass":0.0,"algae":0.0}

func step(sim,eco,habitat,dt:float) -> void:
	if sim.life.mode!="natural" or not eco.environment_enabled or not habitat.active() or not is_finite(dt) or dt<=0.0:
		return
	# Existing water quality/temperature indices are stress proxies. No
	# measured alkalinity, calcium concentration, pH or saturation assumed.
	var storm:bool=habitat.event=="storm"
	var quality:=clampf(float(eco.quality)/100.0,0.0,1.0)
	var oxygen:=clampf(float(eco.oxygen)/100.0,0.0,1.0)
	var input:Dictionary={}
	for c in sim.creatures:
		var sid:String=c.spec.id
		var authored:Dictionary=c.spec.get("substrate",{})
		if (not sid in ["coral","cold_water_coral","seagrass","kelp","seaweed"] and authored.is_empty()) or c.pos.y<500.0 or float(c.health)<=0.0 or not eco.runtime_region_spec(c.spec):
			continue
		var key:=str(index_at(c.pos))
		var row:Dictionary=input.get(key,{"reef":0.0,"grass":0.0,"algae":0.0})
		var condition:=clampf(float(c.health)/100.0,0.0,1.0)*(0.35 if c.stage=="juvenile" else 1.0)*quality*oxygen
		var local_light:float=habitat.light_at(float(c.pos.y),float(eco.light))
		if not authored.is_empty():
			var kind:String=str(authored.kind)
			var light_factor:float=local_light if bool(authored.lightRequired) else 1.0
			if kind=="reef" or habitat.has_surface():
				row[kind]=float(row[kind])+condition*light_factor*float(authored.growthFactor)
		elif sid=="coral" or sid=="cold_water_coral":
			# Cold-water corals are heterotrophic; do not require sunlight.
			row.reef=float(row.reef)+condition*(local_light if sid=="coral" else 1.0)
		elif habitat.has_surface():
			var kind:String="grass" if sid=="seagrass" else "algae"
			row[kind]=float(row[kind])+condition*local_light
		input[key]=row
	var work:Dictionary=_state.duplicate(true)
	var keys:Array=work.cells.keys()
	for key in input:
		if not keys.has(key):
			keys.append(key)
	keys.sort()
	for key in keys:
		var row:Dictionary=work.cells.get(key,blank())
		var living:Dictionary=input.get(key,{"reef":0.0,"grass":0.0,"algae":0.0})
		# Accretion and erosion move finite work.carbonate between compartments.
		# Skeleton persists after death; erosion and dissolution are gradual.
		var erosion:=minf(float(row.reef),dt*0.000004*habitat.scene_factor("erosionFactor")*(3.0 if storm else 1.0)*(1.0+(1.0-quality)*4.0))
		row.reef=float(row.reef)-erosion
		work.carbonate+=erosion
		work.dissolved+=erosion
		var growth:=minf(work.carbonate,minf(CELL_LIMIT-float(row.reef),dt*0.000025*habitat.scene_factor("reefGrowthFactor")*minf(2.0,float(living.reef))))
		row.reef=float(row.reef)+growth
		work.carbonate-=growth
		work.accreted+=growth
		# Shoot and canopy coverage are dimensionless geometric indices.
		# Only rooted seagrass stabilizes sediment; kelp/seaweed are not roots.
		row.grass=move_toward(float(row.grass),clampf(float(living.grass)*0.5,0.0,1.0),dt*(0.00001*habitat.scene_factor("vegetationGrowthFactor") if float(living.grass)>0.0 else 0.00004*habitat.scene_factor("erosionFactor")))
		row.algae=move_toward(float(row.algae),clampf(float(living.algae)*0.5,0.0,1.0),dt*(0.00002*habitat.scene_factor("vegetationGrowthFactor") if float(living.algae)>0.0 else 0.00006*habitat.scene_factor("erosionFactor")))
		var erosion_sed:=minf(float(row.sediment),dt*0.00002*habitat.scene_factor("erosionFactor")*(4.0 if storm else 1.0)*(1.0-0.85*float(row.grass)))
		row.sediment=float(row.sediment)-erosion_sed
		work.suspended+=erosion_sed
		work.resuspended+=erosion_sed
		var trap:=minf(work.suspended,minf(CELL_LIMIT-float(row.sediment),dt*0.00005*habitat.scene_factor("sedimentTrapFactor")*float(row.grass)))
		row.sediment=float(row.sediment)+trap
		work.suspended-=trap
		work.deposited+=trap
		if float(row.reef)+float(row.sediment)+float(row.grass)+float(row.algae)>0.0:
			work.cells[key]=row
		else:
			work.cells.erase(key)
	_publish(work)

# Advect the canonical deposited mineral sediment in two projected bed axes.
# The pool is not food or dissolved nutrients. Closed edges, cap-aware
# simultaneous flux per axis, and a single validated owner publish.
func advect_sediment(flow:Vector2,dt:float) -> Dictionary:
	if not flow.is_finite() or not is_finite(dt) or dt<0.0:
		return {"ok":false}
	var work:Dictionary=_state.duplicate(true)
	var values: Array[float] = []
	var total_before:float=0.0
	for i in range(COLS*ROWS):
		var amount:float=float(work.cells.get(str(i),blank()).sediment)
		values.append(amount)
		total_before+=amount
	for axis in range(2):
		var velocity:float=flow.x if axis==0 else flow.y
		var factor:float=clampf(absf(velocity)*dt/(80.0 if axis==0 else 60.0)*0.05,0.0,0.1)
		var next_values:Array[float]=values.duplicate()
		for i in range(COLS*ROWS):
			var x:int=i%COLS
			var y:int=floori(float(i)/COLS)
			var offset:int=1 if velocity>=0.0 else -1
			var nx:int=x+offset if axis==0 else x
			var ny:int=y+offset if axis==1 else y
			if nx<0 or nx>=COLS or ny<0 or ny>=ROWS:
				continue
			var j:int=ny*COLS+nx
			var flux:float=minf(values[i]*factor,maxf(0.0,CELL_LIMIT-values[j]))
			next_values[i]-=flux
			next_values[j]+=flux
		values=next_values
	var total_after:float=0.0
	for i in range(values.size()):
		if not valid_number(values[i],CELL_LIMIT):
			return {"ok":false}
		total_after+=values[i]
		var key:String=str(i)
		var row:Dictionary=work.cells.get(key,blank())
		row.sediment=values[i]
		if float(row.reef)+float(row.sediment)+float(row.grass)+float(row.algae)>0.0:
			work.cells[key]=row
		else:
			work.cells.erase(key)
	if absf(total_before-total_after)>0.0000001 or not restore(work):
		return {"ok":false}
	return {"ok":true,"before":total_before,"after":total_after,"closedBoundary":true,"pool":"depositedMineralSediment","axes":"projected_bed_xy"}

func cover(pos:Vector2) -> float:
	var uncovered:=1.0
	for key in _state.cells:
		var row:Dictionary=_state.cells[key]
		var weight:=clampf(1.0-pos.distance_to(center(int(key)))/100.0,0.0,1.0)
		var structure:=clampf(float(row.reef)/CELL_LIMIT*0.6+float(row.grass)*0.3+float(row.algae)*0.3,0.0,0.8)
		uncovered*=1.0-weight*structure
	return clampf(1.0-uncovered,0.0,0.8)

func state() -> Dictionary:
	return _state.duplicate(true)

static func valid_number(v:Variant,limit:float=INF) -> bool:
	return (v is int or v is float) and is_finite(float(v)) and float(v)>=0.0 and float(v)<=limit

func restore(raw:Variant) -> bool:
	if raw==null:
		return _publish(opening_state())
	if not raw is Dictionary or raw.get("revision")!=1 or raw.size()!=10 or raw.get("carbonateOpening")!=OPENING or raw.get("sedimentOpening")!=OPENING:
		return false
	for key in ["carbonate","suspended","accreted","dissolved","deposited","resuspended"]:
		if not valid_number(raw.get(key)):
			return false
	if not raw.get("cells") is Dictionary or raw.cells.size()>COLS*ROWS:
		return false
	var reef:=0.0
	var sediment:=0.0
	for key in raw.cells:
		if not key is String or not key.is_valid_int() or str(int(key))!=key or int(key)<0 or int(key)>=COLS*ROWS:
			return false
		var row:Variant=raw.cells[key]
		if not row is Dictionary or row.size()!=4:
			return false
		for field in ["reef","sediment","grass","algae"]:
			if not valid_number(row.get(field),CELL_LIMIT if field in ["reef","sediment"] else 1.0):
				return false
		reef+=float(row.reef)
		sediment+=float(row.sediment)
	var tolerance:=0.00001
	for delta in [float(raw.carbonate)+reef-OPENING,float(raw.suspended)+sediment-OPENING,float(raw.accreted)-float(raw.dissolved)-reef,float(raw.deposited)-float(raw.resuspended)-sediment]:
		if not is_finite(float(delta)) or absf(float(delta))>tolerance:
			return false
	return _publish(raw)
