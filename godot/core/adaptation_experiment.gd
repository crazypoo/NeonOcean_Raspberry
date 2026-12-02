extends RefCounted
## Per-world default-on development owner; explicit 0 opts out. Costs use the existing vital gateway.
## Never changes canonical habitat admission, cognition memory, genome, RNG or material pools.
## Reconstructed each water update from the actual local resident roster.
const Model=preload("res://core/adaptation_model.gd")
const Regions=preload("res://core/region_index.gd")
const Cog=preload("res://core/cognition_runtime.gd")
const Vitals=preload("res://core/vital_state.gd")
const SCORE_KEYS:Array[String]=["saltCandidate","oxygenCandidate","pressureLoad","nutritionLoad","avoidanceCandidate","foragingCandidate","localDanger","localFood"]
const VERSION:int=2
const DIRECTION_KEY:String="saltDirection"
const FEATURE_FLAGS:Array[String]=["NEONOCEAN_ADAPTATION_EXPERIMENT","NEONOCEAN_ADAPTATION_COST","NEONOCEAN_ADAPTATION_PHYSIOLOGY","NEONOCEAN_ADAPTATION_MOTION","NEONOCEAN_ADAPTATION_FEEDING","NEONOCEAN_ADAPTATION_ALLOCATION","NEONOCEAN_ADAPTATION_SOCIAL"]
const MAX_ROWS:int=1000
const PILOT_IDS:Array[String]=["clownfish","neon_fish","seahorse"]
var _rows:Dictionary={}
var _next:Dictionary={}
# Transient counters only; never serialized or used as simulation inputs.
var _completed_passes:int=0
var _observations:int=0
var _peak_rows:int=0

static func enabled() -> bool:
	return OS.get_environment("NEONOCEAN_ADAPTATION_EXPERIMENT")!="0"

func clear() -> void:
	_rows.clear()
	_next.clear()

func begin() -> void:
	_next.clear()

func finish() -> void:
	_rows=_next
	_next={}
	_completed_passes+=1
	_observations+=_rows.size()
	_peak_rows=maxi(_peak_rows,_rows.size())

# A detached descriptive contract, not a second simulation authority.
# Never serialize approval, activation or scientific calibration in resident
# data. Consumers can distinguish a game score from a measured tolerance.
static func scope_contract() -> Dictionary:
	return {"modelVersion":VERSION,"scope":Model.SCOPE,"evidence":Model.EVIDENCE,"canonicalPilotIds":PILOT_IDS.duplicate(),"mode":"natural","observationPolicies":["strict","free","fantasy"],"feedbackPolicies":["free","fantasy"],"oxygenUnit":"game_index","vitalsUnit":"game_index","salinityInputUnit":"PSU","salinityFeedbackUnit":"normalized_score","geneticEvolution":false,"empiricallyCalibrated":false,"independentReviewComplete":false,"stateOwner":"world_adaptation","legacyThermalOwner":"resident.thermal_acclimation"}

func runtime_stats() -> Dictionary:
	return {"passes":_completed_passes,"observations":_observations,"peakRows":_peak_rows,"rowLimit":MAX_ROWS}

func summary(uid:String) -> Dictionary:
	return _rows.get(uid,{}).duplicate(true)

func size() -> int:
	return _rows.size()

static func toward(current:float,target:float,seconds:float,dt:float) -> float:
	return move_toward(clampf(current,0.0,1.0),clampf(target,0.0,1.0),clampf(dt,0.0,10.0)/seconds)

func observe(c:Dictionary,canonical:bool,policy:String,mode:String,temperature:float,salinity:float,oxygen:float,quality:float,thermal:Array,salt_range:Array,oxygen_min:float,danger:float,food:float,dt:float,kernel=null,supply:float=-1.0) -> void:
	var uid:String=str(c.get("uuid",""))
	if not enabled() or not canonical or c.get("spec",{}).get("id","") not in PILOT_IDS or mode!="natural" or policy not in ["strict","free","fantasy"] or uid.is_empty() or uid.length()>128 or _next.has(uid) or _next.size()>=MAX_ROWS:
		return
	for v in [c.get("health"),c.get("satiety"),c.get("energy"),danger,food,dt]:
		if not Model.finite_number(v):
			return
	if float(c.health)<=0.0 or dt<=0.0:
		return
	var exposure:Dictionary=Model.assess(temperature,salinity,oxygen,quality,thermal,salt_range,oxygen_min)
	if exposure.is_empty():
		return
	var previous:Dictionary=_rows.get(uid,{})
	var capacity:float=Model.capacity(str(c.get("stage","adult")),str(c.spec.shape))
	var viable:bool=policy!="strict" and float(c.health)>=65.0 and float(c.satiety)>=55.0 and float(c.energy)>=50.0 and quality>=50.0 and not bool(c.get("air_risk",false)) and exposure.coldGap==0.0 and exposure.heatGap==0.0
	# Candidate strengths are normalized game scores, not PSU or oxygen
	# tolerance shifts. Extreme or combined stress cannot grow a candidate.
	var salt_target:float=0.0
	var oxygen_target:float=0.0
	if viable and exposure.salinityGap>0.0 and exposure.salinityGap<=2.0 and oxygen>=maxf(45.0,oxygen_min):
		salt_target=capacity*float(exposure.salinityGap)/2.0
	if viable and exposure.salinityGap==0.0 and exposure.oxygenIndexGap>0.0 and exposure.oxygenIndexGap<=5.0 and oxygen>=25.0:
		oxygen_target=capacity*float(exposure.oxygenIndexGap)/5.0
	var old_direction:float=float(previous.get(DIRECTION_KEY,0.0))
	var direction:float=-1.0 if salinity<float(salt_range[0]) else 1.0 if salinity>float(salt_range[1]) else 0.0
	var old_salt:float=float(previous.get("saltCandidate",0.0))
	# Opposite exposure first removes the old acclimation; it must not
	# reuse the opposite direction or gain relief in the new direction.
	if old_salt>0.0 and direction!=old_direction:
		salt_target=0.0
	var salt_candidate:float=toward(old_salt,salt_target,86400.0,dt)
	var salt_direction:float=old_direction if old_salt>0.0 else direction
	var oxygen_candidate:float=toward(float(previous.get("oxygenCandidate",0.0)),oxygen_target,86400.0,dt)
	# Only positive new physiological candidate growth incurs the optional
	# cost. Loading or decaying a candidate never charges it again.
	var growth:float=maxf(0.0,salt_candidate-float(previous.get("saltCandidate",0.0)))+maxf(0.0,oxygen_candidate-float(previous.get("oxygenCandidate",0.0)))
	if cost_enabled() and growth>0.0:
		var cost:Dictionary=formation_cost(growth)
		if float(c.energy)-float(cost.energy)<50.0 or float(c.satiety)-float(cost.satiety)<55.0:
			salt_candidate=minf(salt_candidate,float(previous.get("saltCandidate",0.0)))
			oxygen_candidate=minf(oxygen_candidate,float(previous.get("oxygenCandidate",0.0)))
		else:
			Vitals.adjust(c,Vitals.ENERGY,-float(cost.energy),kernel)
			Vitals.adjust(c,Vitals.SATIETY,-float(cost.satiety),kernel)
	if salt_candidate<=0.0:
		salt_direction=0.0
	var pressure:Dictionary=pressure_profile(exposure)
	var hunger:float=clampf((70.0-float(c.satiety))/70.0,0.0,1.0)
	var recover:bool=exposure.canRecover and float(c.health)>=65.0 and float(c.energy)>=50.0 and float(c.satiety)>=55.0 and not bool(c.get("air_risk",false)) and danger<=0.1
	var load:float=pressure_step(float(previous.get("pressureLoad",0.0)),pressure,recover,dt)
	var shortage:float=1.0-clampf(supply,0.0,1.0) if is_finite(supply) and supply>=0.0 else 0.0
	var nutrition_recover:bool=recover and float(c.satiety)>=70.0 and is_finite(supply) and supply>=0.75
	var hunger_load:float=nutrition_step(float(previous.get("nutritionLoad",0.0)),maxf(hunger,shortage*0.5),float(c.satiety),nutrition_recover,dt)
	var risk:float=clampf(danger,0.0,1.0)
	var avoidance:float=toward(float(previous.get("avoidanceCandidate",0.0)),risk,3600.0,dt)
	var foraging:float=toward(float(previous.get("foragingCandidate",0.0)),clampf(food,0.0,1.0)*hunger,3600.0,dt)
	_next[uid]={"version":VERSION,"saltCandidate":salt_candidate,"saltDirection":salt_direction,"oxygenCandidate":oxygen_candidate,"pressureLoad":load,"nutritionLoad":hunger_load,"avoidanceCandidate":avoidance,"foragingCandidate":foraging,"localDanger":risk,"localFood":clampf(food,0.0,1.0),"effectApplied":false,"persistent":true,"evidence":Model.EVIDENCE}

func forget_resident(uid:String) -> void:
	_rows.erase(uid)
	_next.erase(uid)

# Exact binary64 scores in a detached optional snapshot section. No saved
# activation flag, no ability to turn on physiology or motion by importing data.
func wire_snapshot(creatures:Array,canonical:Dictionary) -> Dictionary:
	var rows:Dictionary={}
	for c in creatures:
		var uid:String=str(c.uuid)
		if not _rows.has(uid) or c.spec.id not in PILOT_IDS or canonical.get(c.spec.id,{})!=c.spec or float(c.health)<=0.0:
			continue
		var wire:Dictionary={}
		for key in SCORE_KEYS:
			wire[key]=Cog.encode_f64(float(_rows[uid][key]))
		wire[DIRECTION_KEY]=Cog.encode_f64(float(_rows[uid][DIRECTION_KEY]))
		rows[uid]=wire
	return {"version":VERSION,"rows":rows}

func restore(raw:Variant,creatures:Array,canonical:Dictionary) -> bool:
	var decoded:Dictionary={}
	if raw!=null:
		if not raw is Dictionary or raw.size()!=2 or not Model.finite_number(raw.get("version")) or float(raw.version) not in [1.0,float(VERSION)] or not raw.get("rows") is Dictionary or raw.rows.size()>MAX_ROWS:
			return false
		var legacy:bool=float(raw.version)==1.0
		var live:Dictionary={}
		for c in creatures:
			if c.spec.id in PILOT_IDS and canonical.get(c.spec.id,{})==c.spec and float(c.health)>0.0:
				live[str(c.uuid)]=true
		for uid in raw.rows:
			if not uid is String or uid.is_empty() or uid.length()>128 or not live.has(uid):
				return false
			var wire:Variant=raw.rows[uid]
			if not wire is Dictionary or wire.size()!=SCORE_KEYS.size()+(0 if legacy else 1):
				return false
			var row:Dictionary={"version":VERSION,"effectApplied":false,"persistent":true,"evidence":Model.EVIDENCE}
			for key in SCORE_KEYS:
				var score:Variant=Cog.decode_f64(wire.get(key))
				if not Model.finite_number(score) or float(score)<0.0 or float(score)>1.0:
					return false
				row[key]=float(score)
			# V1 has no directional evidence: discard only the ambiguous salt score.
			if legacy:
				row.saltCandidate=0.0
				row[DIRECTION_KEY]=0.0
			else:
				var direction:Variant=Cog.decode_f64(wire.get(DIRECTION_KEY))
				if not Model.finite_number(direction) or float(direction) not in [-1.0,0.0,1.0] or (float(row.saltCandidate)==0.0)!=(float(direction)==0.0):
					return false
				row[DIRECTION_KEY]=float(direction)
			decoded[uid]=row
	clear()
	# A disabled process validates all input but does not activate it.
	if enabled():
		_rows=decoded
	return true

static func motion_enabled() -> bool:
	return enabled() and OS.get_environment("NEONOCEAN_ADAPTATION_MOTION")!="0"

# Only an optional modest throttle of discretionary cruise, never a new
# goal or tolerance. Caller excludes survival/feeding/micro/cognition routes.
func cruise_factor(c:Dictionary,clock:float=-1.0,light:float=0.8) -> float:
	if not motion_enabled() or c.get("action")!="cruise" or bool(c.get("resting",false)) or bool(c.get("environment_risk",false)) or bool(c.get("air_risk",false)):
		return 1.0
	for key in ["health","satiety","energy","stress"]:
		if not Model.finite_number(c.get(key)):
			return 1.0
	if float(c.health)<75.0 or float(c.satiety)<70.0 or float(c.energy)<60.0 or float(c.stress)>40.0:
		return 1.0
	var row:Dictionary=_rows.get(str(c.get("uuid","")),{})
	if row.is_empty() or float(row.localDanger)>0.1:
		return 1.0
	var load:float=maxf(clampf(float(row.pressureLoad),0.0,1.0),rhythm_load(clock,light))
	return 1.0-0.08*minf(load,Model.capacity(str(c.get("stage","adult")),str(c.get("spec",{}).get("shape","fish"))))

# A conservative light-gated game activity rhythm, not measured circadian
# physiology. Existing simulated ecology clock (seconds) is authoritative;
# no extra timer, phase state, RNG or saved field. Noon is the active phase,
# midnight the resting phase; bright water suppresses the rhythm feedback.
# The combined pressure/rhythm throttle retains the existing 8% cap.
static func rhythm_load(clock:float,light:float) -> float:
	if not is_finite(clock) or clock<0.0 or not is_finite(light) or light<0.0 or light>1.0:
		return 0.0
	var night:float=(1.0+cos(TAU*fposmod(clock,86400.0)/86400.0))*0.5
	return 0.5*night*clampf((0.5-light)/0.5,0.0,1.0)

static func cost_enabled() -> bool:
	return enabled() and OS.get_environment("NEONOCEAN_ADAPTATION_COST")!="0"

# Game vital indices only; not a physical energy/mass unit. No direct
# edits to digest, material, tissue, food stocks or health.
static func formation_cost(growth:float) -> Dictionary:
	var bounded:float=clampf(growth,0.0,2.0) if is_finite(growth) else 0.0
	return {"energy":bounded*2.0,"satiety":bounded}

# JSON parses integral schema numbers as floats. Normalize only the schema
# number; resident identity and every binary64 payload must match exactly.
static func wire_equal(left:Variant,right:Variant) -> bool:
	for envelope in [left,right]:
		if not envelope is Dictionary or envelope.size()!=2 or not Model.finite_number(envelope.get("version")) or float(envelope.version)!=float(VERSION) or not envelope.get("rows") is Dictionary or envelope.rows.size()>MAX_ROWS:
			return false
	if left.rows.size()!=right.rows.size():
		return false
	for uid in left.rows:
		if not uid is String or not right.rows.has(uid):
			return false
		var l:Variant=left.rows[uid]
		var r:Variant=right.rows[uid]
		if not l is Dictionary or not r is Dictionary or l.size()!=SCORE_KEYS.size()+1 or r.size()!=SCORE_KEYS.size()+1:
			return false
		for key in SCORE_KEYS+[DIRECTION_KEY]:
			var value:Variant=l.get(key)
			if not value is String or not r.get(key) is String or value!=r[key]:
				return false
			var decoded:Variant=Cog.decode_f64(value)
			if not Model.finite_number(decoded):
				return false
			if key==DIRECTION_KEY:
				if float(decoded) not in [-1.0,0.0,1.0] or (float(Cog.decode_f64(l.saltCandidate))==0.0)!=(float(decoded)==0.0):
					return false
			elif float(decoded)<0.0 or float(decoded)>1.0:
				return false
	return true

static func physiology_enabled() -> bool:
	return cost_enabled() and OS.get_environment("NEONOCEAN_ADAPTATION_PHYSIOLOGY")!="0"

# Only reduce the injury amount, never the canonical stress, risk, habitat
# threshold or oxygen index. The existing health owner settles the injury.
# Prior candidate must be maintained at every actual application; no free
# benefit from enabling physiology on a formerly cost-free checkpoint.
func hypoxia_injury_factor(c:Dictionary,canonical:bool,policy:String,mode:String,oxygen:float,oxygen_min:float,quality:float,components:Dictionary,kernel=null) -> float:
	if not physiology_enabled() or not canonical or mode!="natural" or policy not in ["free","fantasy"] or c.get("spec",{}).get("id","") not in PILOT_IDS or bool(c.get("air_risk",false)):
		return 1.0
	for v in [oxygen,oxygen_min,quality,c.get("health"),c.get("satiety"),c.get("energy")]:
		if not Model.finite_number(v):
			return 1.0
	var gap:float=oxygen_min-oxygen
	if gap<=0.0 or gap>5.0 or oxygen<25.0 or quality<50.0 or float(c.health)<65.0 or float(c.energy)<50.0 or float(c.satiety)<55.0:
		return 1.0
	for key in components:
		if not Model.finite_number(components[key]) or float(components[key])<0.0 or (key!="hypoxia" and float(components[key])>0.000001):
			return 1.0
	if float(components.get("hypoxia",0.0))<=0.0:
		return 1.0
	var row:Dictionary=_rows.get(str(c.get("uuid","")),{})
	if row.is_empty():
		return 1.0
	var strength:float=minf(float(row.oxygenCandidate),Model.capacity(str(c.get("stage","adult")),str(c.spec.shape)))
	if strength<=0.0:
		return 1.0
	# Game indices per existing ten-second settlement, not physical joules.
	var energy_cost:float=0.001*strength
	var satiety_cost:float=0.0005*strength
	if float(c.energy)-energy_cost<50.0 or float(c.satiety)-satiety_cost<55.0:
		return 1.0
	Vitals.adjust(c,Vitals.ENERGY,-energy_cost,kernel)
	Vitals.adjust(c,Vitals.SATIETY,-satiety_cost,kernel)
	return 1.0-0.1*strength

func mark_hypoxia_effect(uid:String,applied:bool) -> void:
	if _next.has(uid):
		_next[uid]["effectApplied"]=applied

# Read-only exposure to existing stage-authorized stocks. Empty or invalid
# stock options are unknown, not evidence of starvation or new diet rights.
static func stock_supply(options:Array,stocks:Dictionary) -> float:
	if options.is_empty():
		return -1.0
	var total:float=0.0
	var seen:Dictionary={}
	for key in options:
		if not key is String or seen.has(key) or not Model.finite_number(stocks.get(key)) or float(stocks[key])<0.0:
			return -1.0
		seen[key]=true
		total+=clampf(float(stocks[key])/35.0,0.0,1.0)
	return total/float(options.size())

# Direction-specific mild osmotic injury buffering. Do not widen actual
# habitat limits or remove canonical risk/refuge, and never transfer a
# high-salinity score to low salinity. Uses the same paid physiology gate.
func salinity_injury_factor(c:Dictionary,canonical:bool,policy:String,mode:String,salinity:float,salt_range:Array,oxygen:float,oxygen_min:float,quality:float,components:Dictionary,kernel=null) -> float:
	if not physiology_enabled() or not canonical or mode!="natural" or policy not in ["free","fantasy"] or c.get("spec",{}).get("id","") not in PILOT_IDS or bool(c.get("air_risk",false)) or salt_range.size()!=2:
		return 1.0
	for v in [salinity,salt_range[0],salt_range[1],oxygen,oxygen_min,quality,c.get("health"),c.get("satiety"),c.get("energy")]:
		if not Model.finite_number(v):
			return 1.0
	var lo:float=float(salt_range[0])
	var hi:float=float(salt_range[1])
	if lo>hi or oxygen<maxf(45.0,oxygen_min) or quality<50.0 or float(c.health)<65.0 or float(c.energy)<50.0 or float(c.satiety)<55.0:
		return 1.0
	var direction:float=-1.0 if salinity<lo else 1.0 if salinity>hi else 0.0
	var gap:float=maxf(lo-salinity,salinity-hi)
	if direction==0.0 or gap>2.0:
		return 1.0
	for key in components:
		if not Model.finite_number(components[key]) or float(components[key])<0.0 or (key!="salinity" and float(components[key])>0.000001):
			return 1.0
	if float(components.get("salinity",0.0))<=0.0:
		return 1.0
	var row:Dictionary=_rows.get(str(c.get("uuid","")),{})
	if row.is_empty() or float(row.get(DIRECTION_KEY,0.0))!=direction:
		return 1.0
	var strength:float=minf(float(row.saltCandidate),Model.capacity(str(c.get("stage","adult")),str(c.spec.shape)))
	if strength<=0.0:
		return 1.0
	var energy_cost:float=0.001*strength
	var satiety_cost:float=0.0005*strength
	if float(c.energy)-energy_cost<50.0 or float(c.satiety)-satiety_cost<55.0:
		return 1.0
	Vitals.adjust(c,Vitals.ENERGY,-energy_cost,kernel)
	Vitals.adjust(c,Vitals.SATIETY,-satiety_cost,kernel)
	return 1.0-0.1*strength


static func feeding_enabled() -> bool:
	return cost_enabled() and OS.get_environment("NEONOCEAN_ADAPTATION_FEEDING")!="0"

# A detached proposal for the existing stock-forage transaction. Shares
# conserve total requested food; no new stock or diet permissions.
# Pressure influences at most 20% of the original equal-weight budget.
func food_plan(c:Dictionary,canonical:bool,policy:String,mode:String,options:Array,stocks:Dictionary,demand:float) -> Dictionary:
	if not feeding_enabled() or not canonical or mode!="natural" or policy not in ["free","fantasy"] or c.get("spec",{}).get("id","") not in PILOT_IDS or options.size()<2 or not is_finite(demand) or demand<=0.0:
		return {}
	for key in ["health","satiety","energy","stress"]:
		if not Model.finite_number(c.get(key)):
			return {}
	if float(c.health)<65.0 or float(c.satiety)<55.0 or float(c.satiety)>=88.0 or float(c.energy)<50.0 or float(c.stress)>40.0 or bool(c.get("air_risk",false)) or bool(c.get("environment_risk",false)) or c.get("action","") in ["escape","defend","surface","combat_retreat","nursery"]:
		return {}
	var row:Dictionary=_rows.get(str(c.get("uuid","")),{})
	if row.is_empty() or float(row.localDanger)>0.1 or float(row.nutritionLoad)<=0.0:
		return {}
	if stock_supply(options,stocks)<0.0:
		return {}
	var supply:PackedFloat64Array=PackedFloat64Array()
	var total:float=0.0
	for key in options:
		# Same saturation term as canonical forage encounter rate.
		var amount:float=float(stocks[key])
		var available:float=amount/(amount+100.0)
		supply.append(available)
		total+=available
	if total<=0.0:
		return {}
	var blend:float=0.2*minf(float(row.nutritionLoad),Model.capacity(str(c.get("stage","adult")),str(c.spec.shape)))
	var equal:float=demand/float(options.size())
	var shares:Dictionary={}
	var assigned:float=0.0
	var moved:float=0.0
	for i in range(options.size()):
		var request:float=demand*((1.0-blend)/float(options.size())+blend*supply[i]/total)
		if i==options.size()-1:
			request=maxf(0.0,demand-assigned)
		shares[options[i]]=request
		assigned+=request
		moved+=maxf(0.0,request-equal)
	var energy_cost:float=0.02*moved
	if moved<=0.000000001 or float(c.energy)-energy_cost<50.0:
		return {}
	return {"shares":shares,"requested":demand,"shifted":moved,"energyCost":energy_cost}


static func allocation_enabled() -> bool:
	return cost_enabled() and OS.get_environment("NEONOCEAN_ADAPTATION_ALLOCATION")!="0"

func nutrition_strength(c:Dictionary,canonical:bool,policy:String,mode:String) -> float:
	if not allocation_enabled() or not canonical or policy not in ["free","fantasy"] or mode!="natural" or c.get("spec",{}).get("id","") not in PILOT_IDS:
		return 0.0
	for key in ["health","energy","satiety","stress"]:
		if not Model.finite_number(c.get(key)):
			return 0.0
	if float(c.health)<65.0 or float(c.energy)<50.0 or float(c.satiety)<65.0 or float(c.stress)>35.0 or bool(c.get("environment_risk",false)) or bool(c.get("air_risk",false)) or c.get("action")!="cruise" or bool(c.get("resting",false)):
		return 0.0
	var row:Dictionary=_rows.get(str(c.get("uuid","")),{})
	if row.is_empty() or float(row.localDanger)>0.1:
		return 0.0
	return minf(float(row.nutritionLoad),Model.capacity(str(c.get("stage","adult")),str(c.spec.shape)))

# Existing feed transaction can retain a slightly greater fraction of actual
# food. No alteration of species definitions or native digestion ABI.
func assimilation_bonus(c:Dictionary,canonical:bool,policy:String,mode:String) -> float:
	return 0.05*nutrition_strength(c,canonical,policy,mode)

# Only transfer positive net nutrition from the *current* digest receipt.
# These are game indices; no physical energy or mass conversion is asserted.
func reserve_credit(c:Dictionary,canonical:bool,policy:String,mode:String,nutrition:float) -> float:
	if not is_finite(nutrition) or nutrition<=0.0 or float(c.get("energy",100.0))>=72.0 or float(c.get("satiety",0.0))<70.0:
		return 0.0
	return nutrition*0.1*nutrition_strength(c,canonical,policy,mode)

static func social_enabled() -> bool:
	return enabled() and OS.get_environment("NEONOCEAN_ADAPTATION_SOCIAL")!="0"

# Read-only adjustment to an already valid discretionary candidate.
# No additional candidates, scans, memory mutations or retained-plan rewrites.
# Parent guidance, object use, urgent motion and other plans are unchanged.
func discretionary_penalty(c:Dictionary,canonical:bool,policy:String,mode:String,kind:String,danger:float) -> float:
	if not social_enabled() or not canonical or mode!="natural" or policy not in ["free","fantasy"] or c.get("spec",{}).get("id","") not in PILOT_IDS or kind not in ["explore","peer_play"] or not is_finite(danger):
		return 0.0
	if c.get("action")!="cruise" or bool(c.get("environment_risk",false)) or bool(c.get("air_risk",false)) or bool(c.get("resting",false)):
		return 0.0
	var row:Dictionary=_rows.get(str(c.get("uuid","")),{})
	if row.is_empty():
		return 0.0
	var capacity:float=Model.capacity(str(c.get("stage","adult")),str(c.spec.shape))
	return capacity*clampf(0.04*float(row.pressureLoad)+0.08*float(row.avoidanceCandidate)*clampf(danger,0.0,1.0),0.0,0.12)


# Game-scale accumulation; environmental risk and canonical injuries are
# independent of this score. Compound or acute exposure never grants relief.
static func pressure_profile(exposure:Dictionary) -> Dictionary:
	var axes:Array=[(float(exposure.coldGap)+float(exposure.heatGap))/5.0,float(exposure.salinityGap)/5.0,float(exposure.oxygenIndexGap)/20.0,float(exposure.qualityGap)/30.0]
	var sum:float=0.0
	var count:int=0
	for value in axes:
		if float(value)>0.0:
			count+=1
			sum+=float(value)
	var compound:bool=count>=2
	var acute:bool=compound or float(exposure.coldGap)+float(exposure.heatGap)>3.0 or float(exposure.salinityGap)>2.0 or float(exposure.oxygenIndexGap)>5.0 or float(exposure.qualityGap)>15.0
	return {"target":clampf(sum+(0.15 if compound else 0.0),0.0,1.0),"acute":acute,"compound":compound}

static func pressure_step(current:float,profile:Dictionary,can_recover:bool,dt:float) -> float:
	var target:float=float(profile.target)
	if target>=current:
		return toward(current,target,600.0 if bool(profile.acute) else 3600.0,dt)
	# Do not label an energy-depleted, oxygen-starved or threatened resident
	# recovered just because the originally observed stressor disappeared.
	if not can_recover:
		return current
	return toward(current,target,21600.0,dt)


# A severe hunger episode accumulates more rapidly. Recovery is deliberately
# slower and requires known stage-authorized food availability, not merely
# disappearance of a measurement. Never alters starvation injury or intake.
static func nutrition_step(current:float,target:float,satiety:float,can_recover:bool,dt:float) -> float:
	if target>=current:
		return toward(current,target,3600.0 if satiety<20.0 else 21600.0,dt)
	if not can_recover:
		return current
	return toward(current,target,21600.0,dt)


# Avoid an already-known high-risk destination only for optional exploration.
# Never grants a new route, hunt, social capability or habitat permission.
# A juvenile/elder has lower plasticity but an identical hard safety fence
# once its learned avoidance reaches the explicit game threshold.
func veto_destination(c:Dictionary,canonical:bool,policy:String,mode:String,kind:String,danger:float) -> bool:
	if not social_enabled() or not canonical or mode!="natural" or policy not in ["free","fantasy"] or kind not in ["explore","peer_play"] or c.get("spec",{}).get("id","") not in PILOT_IDS or not is_finite(danger) or danger<0.5:
		return false
	var row:Dictionary=_rows.get(str(c.get("uuid","")),{})
	return not row.is_empty() and float(row.avoidanceCandidate)>=0.5

# Incremental game-index cost of applied cruise regulation, not mechanical
# energy. Settle only a successfully moving resident; a blocked or wrapped
# position cannot be mistaken for travel. No cost for selecting a proposal.
func settle_cruise(c:Dictionary,factor:float,opening:Vector2,closing:Vector2,dt:float,kernel=null) -> float:
	if not cost_enabled() or not motion_enabled() or not is_finite(factor) or factor>=1.0 or factor<0.92-0.000001 or not is_finite(dt) or dt<=0.0 or not opening.is_finite() or not closing.is_finite() or c.get("action")!="cruise":
		return 0.0
	var distance:float=opening.distance_to(closing)
	if distance<=0.001 or distance>100.0 or bool(c.get("environment_risk",false)) or bool(c.get("air_risk",false)) or bool(c.get("resting",false)) or not Model.finite_number(c.get("energy")):
		return 0.0
	var cost:float=0.02*(1.0-factor)*minf(dt,0.2)
	var before:float=float(c.energy)
	if before-cost<60.0:
		return 0.0
	Vitals.adjust(c,Vitals.ENERGY,-cost,kernel)
	return maxf(0.0,before-float(c.energy))


# Only modulate the rate of an existing non-family schooling interaction.
# This is a bounded social plasticity proxy, not evidence that these taxa
# play, teach, or share memories. No extra scans or relationship entries.
func schooling_weight(c:Dictionary,canonical:bool,policy:String,mode:String) -> float:
	if not social_enabled() or not canonical or policy not in ["free","fantasy"] or mode!="natural" or c.get("spec",{}).get("id","") not in PILOT_IDS or not bool(c.get("spec",{}).get("school",false)):
		return 1.0
	if c.get("action","") in ["escape","surface","defend","guard","combat_retreat","pursuit","nursery"] or bool(c.get("air_risk",false)):
		return 1.0
	var row:Dictionary=_rows.get(str(c.get("uuid","")),{})
	if row.is_empty():
		return 1.0
	return 1.0-0.2*minf(float(row.pressureLoad),Model.capacity(str(c.get("stage","adult")),str(c.spec.shape)))
