extends RefCounted
const Capacity=preload("res://core/capacity_contract.gd")

static func plan(seed:Dictionary,requested:int,requested_capacity:int=-1) -> Dictionary:
	var policy:Variant=JSON.parse_string(FileAccess.get_file_as_string("res://data/scale_founder_policy.json"))
	if not policy is Dictionary or policy.get("version")!=1 or int(policy.releaseLimit)!=Capacity.RELEASE_RESIDENTS:
		return {}
	if requested_capacity>=0 and not Capacity.is_supported_profile(requested_capacity):
		return {}
	var runtime_limit:int=Capacity.runtime_limit(requested_capacity)
	var max_initial:int=runtime_limit-int(policy.birthReserve)
	var baseline:=0
	for sid in seed:
		baseline+=int(seed[sid])
	if requested<baseline or requested>max_initial:
		return {}
	var counts:=seed.duplicate()
	var keys:Array=seed.keys()
	keys.sort()
	var total:=baseline
	while total<requested:
		var selected:String=""
		for sid in keys:
			if not policy.expandable.has(sid) or int(counts[sid])>=mini(int(policy.maxPerSpecies),2*int(seed[sid])):
				continue
			if selected.is_empty() or int(counts[sid])*int(seed[selected])<int(counts[selected])*int(seed[sid]):
				selected=sid
		if selected.is_empty():
			return {}
		counts[selected]=int(counts[selected])+1
		total+=1
	return counts
