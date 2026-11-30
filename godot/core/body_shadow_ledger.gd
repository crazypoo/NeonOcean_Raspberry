extends RefCounted
## Shadow only: independent structural body flux, not an activated six-pool balance.
const KEYS=["opening","founders","births","growth","shrinkage","deaths","removals","immigration","emigration","predationTransfer","carcassTransfer","digestFunding","parentTransfer","unfundedBirth","recycledShrinkage","explicitDeathExport"]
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
	out.residual=current-(float(out.opening)+float(out.founders)+float(out.births)+float(out.growth)+float(out.immigration)-float(out.shrinkage)-float(out.deaths)-float(out.removals)-float(out.emigration))
	return out
func restore(raw:Variant,current:float) -> bool:
	if raw==null:
		reset(current)
		return true
	if not raw is Dictionary or raw.size()>KEYS.size():
		return false
	for key in raw:
		if not KEYS.has(key):
			return false
	for key in KEYS:
		var value:Variant=raw.get(key,0.0 if key in ["emigration","digestFunding","parentTransfer","unfundedBirth","recycledShrinkage","explicitDeathExport"] else null)
		if not (value is float or value is int) or not is_finite(float(value)) or value<0.0:
			return false
	values=raw.duplicate(true)
	for key in ["emigration","digestFunding","parentTransfer","unfundedBirth","recycledShrinkage","explicitDeathExport"]:
		values[key]=float(raw.get(key,0.0))
	# Calibration only: preserve discrepancy for diagnosis; never reject a valid
	# five-pool world merely because a shadow flux has not been implemented.
	return is_finite(float(summary(current).residual))
