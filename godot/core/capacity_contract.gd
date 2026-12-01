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

# Existing local reservations are never spent by an unreserved founder or arrival.
static func admits(residents:int,reserved:int,lineage:int,amount:int=1,credit:int=0) -> bool:
	if residents<0 or reserved<0 or lineage<0 or amount<=0 or credit<0 or credit>reserved or credit>amount:
		return false
	return residents+reserved+amount-credit<=RELEASE_RESIDENTS and lineage+reserved+amount-credit<=LINEAGE

static func population_counts(creatures:Array,proxy_stocks:Dictionary) -> Dictionary:
	var individual:=0
	var proxy:=0
	var groups:Dictionary={}
	for c in creatures:
		var key:String=str(proxy_stocks.get(c.spec.id,""))
		if key.is_empty():
			individual+=1
		else:
			proxy+=1
			groups[key]=int(groups.get(key,0))+1
	return {"individualCount":individual,"proxyCount":proxy,"proxyGroups":groups,"residentSlots":individual+proxy}

static func describe(residents:int,reserved:int,lineage:int,native_ceiling:int,visible_count:int,initial_count:int=0) -> Dictionary:
	return {"revision":REVISION,"recommendedInitial":SUGGESTED_INITIAL,"initialCount":initial_count,"runtimeLimit":RELEASE_RESIDENTS,"renderLimit":RELEASE_RESIDENTS,"residentCount":residents,"visibleCount":clampi(visible_count,0,residents),"reservedBirths":reserved,"visitorLimit":0,"visitorCount":0,"lineageCount":lineage,"lineageLimit":LINEAGE,"foodLimit":RELEASE_FOOD,"available":available(residents,reserved,lineage),"nativeExplorationMax":clampi(native_ceiling,0,NATIVE_EXPLORATION_MAX),"expandedCapacityEnabled":false,"worldCoordinates":{"width":1280,"height":720,"unit":"logicalPixel"}}
