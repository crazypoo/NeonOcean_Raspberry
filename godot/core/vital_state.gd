extends RefCounted
## Only mutation gateway for live health, energy, stress and satiety.
## Existing dictionaries are synchronous read views, not a second proposal.
const KEYS=["health","energy","stress","satiety"]
const HEALTH=0
const ENERGY=1
const STRESS=2
const SATIETY=3
static func apply(c:Dictionary,field:int,op:int,amount:float,floor:float,kernel=null) -> float:
	var key: String=KEYS[field]
	var before:=float(c.get(key,90.0 if field==ENERGY else 0.0))
	if kernel!=null:
		var committed:float=kernel.vitals_commit(str(c.uuid),field,before,op,amount,floor)
		if is_finite(committed) and committed>=0.0 and committed<=100.0:
			c[key]=committed
			return committed
		# Never import a stale read view mid-transaction or retry native.
		# The last mirrored values become the reference state on fallback.
		kernel.vitals_clear()
	var next:float=before
	match op:
		0: next=clampf(before+amount,0.0,100.0)
		1: next=maxf(minf(before,floor),before-amount)
		2: next=maxf(before,amount)
		3: next=amount
	c[key]=next
	return next
static func adjust(c:Dictionary,field:int,amount:float,kernel=null) -> float:
	return apply(c,field,0,amount,0.0,kernel)
static func damage(c:Dictionary,amount:float,floor:float,kernel=null) -> float:
	return apply(c,HEALTH,1,amount,floor,kernel)
static func minimum(c:Dictionary,field:int,amount:float,kernel=null) -> float:
	return apply(c,field,2,amount,0.0,kernel)
static func set_value(c:Dictionary,field:int,amount:float,kernel=null) -> float:
	return apply(c,field,3,amount,0.0,kernel)

const PHYS_KEYS=["air_seconds","air_recovery","digest","digest_mass","gut_waste","structural_mass"]
static func set_physiology(c:Dictionary,key:String,value:float,kernel=null) -> void:
	if kernel!=null and kernel.has_method("phys_set"):
		var field:int=PHYS_KEYS.find(key)
		var result:float=kernel.phys_set(str(c.uuid),field,float(c.get(key,0.0)),value)
		if is_finite(result) and result>=0.0:
			c[key]=result
			return
		# Disable only physiology, not the separate vital/movement domains.
		kernel.phys_clear()
	c[key]=value
