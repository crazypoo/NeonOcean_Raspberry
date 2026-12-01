extends RefCounted
## SCALE capability contract. Experimental native ceiling is not a release grant.
const REVISION:=1
const RELEASE_RESIDENTS:=100
const RELEASE_FOOD:=180
const LINEAGE:=4096
const FAVORITES:=100
const SUGGESTED_INITIAL:=200
const NATIVE_EXPLORATION_MAX:=1000

static func available(residents:int,reserved:int,lineage:int,limit:int=RELEASE_RESIDENTS) -> int:
	if residents<0 or reserved<0 or lineage<0 or limit<0 or limit>RELEASE_RESIDENTS:
		return 0
	return maxi(0,mini(limit-residents-reserved,LINEAGE-lineage-reserved))

static func describe(residents:int,reserved:int,lineage:int,native_ceiling:int,visible_count:int,initial_count:int=0) -> Dictionary:
	return {"revision":REVISION,"recommendedInitial":SUGGESTED_INITIAL,"initialCount":initial_count,"runtimeLimit":RELEASE_RESIDENTS,"renderLimit":RELEASE_RESIDENTS,"residentCount":residents,"visibleCount":clampi(visible_count,0,residents),"reservedBirths":reserved,"visitorLimit":0,"available":available(residents,reserved,lineage),"nativeExplorationMax":clampi(native_ceiling,0,NATIVE_EXPLORATION_MAX),"expandedCapacityEnabled":false,"worldCoordinates":{"width":1280,"height":720,"unit":"logicalPixel"}}
