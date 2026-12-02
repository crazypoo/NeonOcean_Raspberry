extends RefCounted
## Pure, bounded game model. No resident, RNG, memory, stock or native writer.
## Existing ecology owns the thermal offset and settles its costs.
const VERSION:int=1
const EVIDENCE:String="game_approximation"
const SCOPE:String="individual_reversible_plasticity"
const THERMAL_MAX:float=1.5
const THERMAL_SECONDS:float=86400.0
const MAX_STEP:float=10.0

static func finite_number(v:Variant) -> bool:
	return (v is int or v is float) and is_finite(float(v))

static func capacity(stage:String,shape:String) -> float:
	return (0.5 if stage in ["juvenile","elder"] else 1.0)*(0.6 if shape in ["coral","anemone","phyto","seaweed"] else 1.0)

static func limit(lo:float,hi:float,capacity_factor:float) -> float:
	if not is_finite(lo) or not is_finite(hi) or not is_finite(capacity_factor) or hi<lo:
		return 0.0
	return minf(THERMAL_MAX,maxf(0.0,(hi-lo)*0.1))*clampf(capacity_factor,0.0,1.0)

static func offset(value:float) -> float:
	return clampf(value,-THERMAL_MAX,THERMAL_MAX) if is_finite(value) else 0.0

static func allowed(policy:String,known:bool) -> bool:
	return known and policy in ["free","fantasy"]

static func target(lo:float,hi:float,temp:float,oxygen:float,quality:float,health:float,satiety:float,policy:String,known:bool,capacity_factor:float) -> float:
	if not allowed(policy,known) or not is_finite(lo) or not is_finite(hi) or hi<lo or not is_finite(temp) or not is_finite(oxygen) or not is_finite(quality) or not is_finite(health) or not is_finite(satiety):
		return 0.0
	if oxygen<45.0 or quality<50.0 or health<65.0 or satiety<55.0:
		return 0.0
	var deviation:float=temp-clampf(temp,lo,hi)
	var bound:float=limit(lo,hi,capacity_factor)
	return clampf(deviation,-bound,bound) if absf(deviation)<=3.0 else 0.0

static func advance(current:float,desired:float,dt:float) -> float:
	var safe:float=offset(current)
	if not is_finite(dt) or dt<=0.0:
		return safe
	return move_toward(safe,offset(desired),THERMAL_MAX*clampf(dt,0.0,MAX_STEP)/THERMAL_SECONDS)

# This is the existing cost policy, not a new resource transaction.
static func growth_cost(before:float,after:float) -> float:
	return absf(after-before) if absf(after)>absf(before) else 0.0

static func bounds(lo:float,hi:float,current:float,policy:String,known:bool,capacity_factor:float) -> Array:
	var bound:float=limit(lo,hi,capacity_factor)
	var shift:float=clampf(offset(current),-bound,bound) if allowed(policy,known) else 0.0
	return [lo+minf(0.0,shift),hi+maxf(0.0,shift)]

# Detached diagnostic. Salinity and oxygen are observed stress deficits,
# not new tolerances. The caller supplies the canonical habitat ranges.
# Oxygen is the existing game index, not measured mg/L.
static func assess(temp:float,salt:float,oxygen:float,quality:float,thermal:Array,salinity:Array,oxygen_min:float) -> Dictionary:
	if thermal.size()!=2 or salinity.size()!=2:
		return {}
	for value in [temp,salt,oxygen,quality,oxygen_min,thermal[0],thermal[1],salinity[0],salinity[1]]:
		if not finite_number(value):
			return {}
	if float(thermal[0])>float(thermal[1]) or float(salinity[0])>float(salinity[1]) or oxygen_min<0.0 or oxygen_min>100.0 or oxygen<0.0 or oxygen>100.0 or quality<0.0 or quality>100.0 or salt<0.0:
		return {}
	return {"version":VERSION,"evidence":EVIDENCE,"coldGap":maxf(0.0,float(thermal[0])-temp),"heatGap":maxf(0.0,temp-float(thermal[1])),"salinityGap":maxf(0.0,maxf(float(salinity[0])-salt,salt-float(salinity[1]))),"oxygenIndexGap":maxf(0.0,oxygen_min-oxygen),"qualityGap":maxf(0.0,50.0-quality),"canRecover":oxygen>=maxf(45.0,oxygen_min) and quality>=50.0,"salinityAcclimationEnabled":false,"oxygenAcclimationEnabled":false}
