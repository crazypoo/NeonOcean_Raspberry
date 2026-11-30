extends RefCounted
const Vitals=preload("res://core/vital_state.gd")
## Game-scale health accounting, not a diagnosis or measured physiology.
const CAUSES=["heat","cold","salinity","hypoxia","water_quality","starvation","disease","predation","combat","air_deprivation","stress","acclimation","acidification","age"]
const MAX_TOTAL:=1000000000.0
static func ledger(c:Dictionary) -> Dictionary:
	if not c.get("health_history") is Dictionary:
		c.health_history={"damage":{},"burden":{},"recovery":0.0,"last":""}
	return c.health_history
static func injury(c:Dictionary,cause:String,amount:float,floor_health:float=0.0,kernel=null) -> void:
	if not CAUSES.has(cause) or not is_finite(amount) or amount<=0.0:
		return
	var before:=float(c.health)
	Vitals.damage(c,amount,floor_health,kernel)
	var actual:=before-float(c.health)
	if actual<=0.0:
		return
	var h:=ledger(c)
	h.damage[cause]=minf(MAX_TOTAL,float(h.damage.get(cause,0.0))+actual)
	h.burden[cause]=minf(100.0,float(h.burden.get(cause,0.0))+actual)
	h.last=cause
static func heal(c:Dictionary,amount:float,kernel=null) -> void:
	if not is_finite(amount) or amount<=0.0 or float(c.health)<=0.0:
		return
	var before:=float(c.health)
	Vitals.adjust(c,Vitals.HEALTH,amount,kernel)
	var h:=ledger(c)
	h.recovery=minf(MAX_TOTAL,float(h.recovery)+float(c.health)-before)
static func decay(c:Dictionary,seconds:float) -> void:
	var h:=ledger(c)
	for cause in h.burden.keys():
		var value:=maxf(0.0,float(h.burden[cause])-seconds*0.005)
		if value<=0.0:
			h.burden.erase(cause)
		else:
			h.burden[cause]=value
static func cause(c:Dictionary) -> String:
	var h:Variant=c.get("health_history")
	if not h is Dictionary:
		return ""
	if float(c.health)<=0.0 and CAUSES.has(h.get("last","")):
		return str(h.last)
	var best:=""
	var score:=0.0
	for key in CAUSES:
		var value:=float(h.burden.get(key,0.0))
		if value>score:
			score=value
			best=key
	return best
static func valid(h:Variant) -> bool:
	if not h is Dictionary or not h.get("damage") is Dictionary or not h.get("burden") is Dictionary:
		return false
	for key in ["damage","burden"]:
		for reason in h[key]:
			var value:Variant=h[key][reason]
			if not CAUSES.has(reason) or not (value is int or value is float) or not is_finite(float(value)) or value<0 or value>(MAX_TOTAL if key=="damage" else 100.0):
				return false
	var recovery:Variant=h.get("recovery")
	return (recovery is int or recovery is float) and is_finite(float(recovery)) and recovery>=0 and recovery<=MAX_TOTAL and (h.get("last") in CAUSES or h.get("last")=="")
