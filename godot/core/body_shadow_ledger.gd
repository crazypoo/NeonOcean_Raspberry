extends RefCounted
## Shadow only: independent structural body flux, not an activated six-pool balance.
const KEYS=["opening","founders","births","growth","shrinkage","deaths","removals","immigration","predationTransfer","carcassTransfer"]
var values:Dictionary={}
func reset(opening:float) -> void:
	values={}
	for key in KEYS:
		values[key]=0.0
	values.opening=opening
func add(key:String,amount:float) -> void:
	if values.has(key) and is_finite(amount) and amount>=0.0:
		values[key]=float(values[key])+amount
func snapshot() -> Dictionary:
	return values.duplicate(true)
func summary(current:float) -> Dictionary:
	var out:=snapshot()
	out.current=current
	out.residual=current-(float(out.opening)+float(out.founders)+float(out.births)+float(out.growth)+float(out.immigration)-float(out.shrinkage)-float(out.deaths)-float(out.removals))
	return out
func restore(raw:Variant,current:float) -> bool:
	if raw==null:
		reset(current)
		return true
	if not raw is Dictionary or raw.size()!=KEYS.size():
		return false
	for key in KEYS:
		var value:Variant=raw.get(key)
		if not (value is float or value is int) or not is_finite(float(value)) or value<0.0:
			return false
	values=raw.duplicate(true)
	return absf(float(summary(current).residual))<=maxf(0.005,(float(values.founders)+float(values.births)+float(values.growth)+float(values.immigration))*1e-8)
