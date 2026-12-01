extends RefCounted
const Regions=preload("res://core/region_index.gd")
## Fixed world bands, NEVER camera-relative. Full reference is the default.
## Only cached steering/motion is eligible for experimental cadence; ecology,
## biological clock, resource settlement and contact detection run unchanged.
const FULL:=0
const NEAR:=1
const FAR:=2
const SLEEP:=3 # anchored/dormant steering only; not biological sleep
const NEAR_EDGE:=180.0
const FAR_EDGE:=250.0
const HYSTERESIS:=40.0
var tiers:Dictionary={}
var enabled:=false
var clock_audit:Dictionary={}

func clear() -> void:
	tiers.clear()
	clock_audit.clear()

# Compare deltas, not absolute clocks: old saves and view-mode intervals
# need not share a common absolute epoch. No second biological clock.
func audit_clock(life_before:float,eco_before:float,life_after:float,eco_after:float,dt:float,living:bool) -> bool:
	var expected:=dt if living else 0.0
	var life_delta:=life_after-life_before
	var eco_delta:=eco_after-eco_before
	# Float subtraction precision at large persisted clock values.
	var tolerance:=maxf(0.000001,maxf(absf(life_after),absf(eco_after))*0.000000000000002)
	var life_error:=absf(life_delta-expected)
	var eco_error:=absf(eco_delta-expected)
	var ok:=is_finite(life_error) and is_finite(eco_error) and life_error<=tolerance and eco_error<=tolerance
	clock_audit={"passed":ok,"expectedSeconds":expected,"lifeDelta":life_delta,"ecologyDelta":eco_delta,"tolerance":tolerance,"maxLifeError":maxf(float(clock_audit.get("maxLifeError",0.0)),life_error),"maxEcologyError":maxf(float(clock_audit.get("maxEcologyError",0.0)),eco_error),"checkedTicks":int(clock_audit.get("checkedTicks",0))+1}
	return ok

func regional_states(creatures:Array) -> Array[Dictionary]:
	var rows:Array[Dictionary]=[]
	for i in range(Regions.COLS*Regions.ROWS):
		rows.append({"region":i,"full":0,"near":0,"far":0,"dormant":0,"state":"empty"})
	for c in creatures:
		var region:=Regions.cell(c.pos)
		if region<0:
			continue
		var tier:int=int(tiers.get(c.uuid,FULL)) if enabled else FULL
		var row:Dictionary=rows[region]
		var key:String=["full","near","far","dormant"][clampi(tier,0,3)]
		row[key]+=1
	for row in rows:
		row.state="active" if row.full>0 else "near" if row.near>0 else "far" if row.far>0 else "dormant" if row.dormant>0 else "empty"
	return rows

static func urgent(c:Dictionary,profile:Dictionary,hunting:bool,life_mode:String) -> bool:
	if life_mode=="view":
		return false
	# Conservative fence: all possible active predation participants, breathers,
	# hungry, injured, reproductive and protected individuals use full cadence.
	return hunting or bool(profile.get("breather",false)) or float(c.get("health",100.0))<70.0 or float(c.get("satiety",100.0))<75.0 or bool(c.get("brooding",false)) or not str(c.get("partner_uuid","")).is_empty() or bool(c.get("protected",false)) or bool(c.get("favorite",false)) or not str(c.get("companion_name","")).is_empty() or str(c.get("action","")) not in ["cruise","anchored",""]

func classify(uid:String,p:Vector2,critical:bool,anchored:bool) -> int:
	var tier:=FULL
	if enabled and not critical:
		if anchored:
			tier=SLEEP
		else:
			var outside:=maxf(0.0,maxf(-p.x,p.x-1280.0))
			var previous:int=int(tiers.get(uid,FULL))
			if outside>FAR_EDGE+(HYSTERESIS if previous!=FAR else -HYSTERESIS):
				tier=FAR
			elif outside>NEAR_EDGE+(HYSTERESIS if previous==FULL else -HYSTERESIS):
				tier=NEAR
	tiers[uid]=tier
	return tier

# A sleeping region is only a cached-decision category. It never owns a
# biological clock, and any critical occupant wakes all nearby steering.
static func wake_mask(regions:Array[int],critical:Array[bool]) -> Dictionary:
	var result:Dictionary={}
	if critical.size()!=regions.size():
		# Fail safe: wake all cells if the caller supplied a malformed mask.
		for i in range(Regions.COLS*Regions.ROWS):
			result[i]=true
		return result
	for i in range(regions.size()):
		if not critical[i] or regions[i]<0 or regions[i]>=Regions.COLS*Regions.ROWS:
			continue
		var cell:int=regions[i]
		var x:=cell%Regions.COLS
		var y:=floori(float(cell)/Regions.COLS)
		for dy in range(-1,2):
			for dx in range(-1,2):
				if x+dx>=0 and x+dx<Regions.COLS and y+dy>=0 and y+dy<Regions.ROWS:
					result[(y+dy)*Regions.COLS+x+dx]=true
	return result

func retain(ids:Array) -> void:
	var live:Dictionary={}
	for uid in ids:
		live[uid]=true
	for uid in tiers.keys():
		if not live.has(uid):
			tiers.erase(uid)

static func interval_for(tier:int,baseline:int) -> int:
	match tier:
		FULL: return 1
		NEAR: return clampi(baseline,2,3)
		FAR,SLEEP: return 4
	return 1

static func selected(tick:int,index:int,interval:int,force:bool) -> bool:
	return force or (tick+index)%maxi(1,interval)==0

func summary() -> Dictionary:
	var counts:Array[int]=[0,0,0,0]
	for tier in tiers.values():
		counts[int(tier)]+=1
	return {"experimental":enabled,"full":counts[0],"near":counts[1],"far":counts[2],"anchored":counts[3],"biologyCadence":1}
