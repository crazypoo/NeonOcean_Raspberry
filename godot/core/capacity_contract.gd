extends RefCounted
## SCALE capability contract. Experimental native ceiling is not a release grant.
const REVISION:=1
const RELEASE_RESIDENTS:=100
const RELEASE_FOOD:=180
const LINEAGE:=4096
const FAVORITES:=100
const SUGGESTED_INITIAL:=200
const NATIVE_EXPLORATION_MAX:=1000

## The release-safe default remains 100.  A Raspberry launch may opt into one
## of the bounded SCALE profiles through NEONOCEAN_SCALE_POPULATION.  Keeping
## the profile gate here gives Godot, snapshots and native admission one source
## of truth without silently changing old launches.
static func is_supported_profile(profile:int) -> bool:
	return profile in [100,200,300,500,1000]

static func profile_population(profile:int=-1) -> int:
	var requested:int=profile
	if requested<0:
		var raw:String=OS.get_environment("NEONOCEAN_SCALE_POPULATION").strip_edges()
		if raw.is_valid_int():
			requested=int(raw)
	if is_supported_profile(requested):
		return requested
	return RELEASE_RESIDENTS

static func runtime_limit(profile:int=-1) -> int:
	var population:int=profile_population(profile)
	return mini(NATIVE_EXPLORATION_MAX,population+20) if population>RELEASE_RESIDENTS else RELEASE_RESIDENTS

static func available(residents:int,reserved:int,lineage:int,limit:int=-1) -> int:
	var effective:int=runtime_limit() if limit<0 else limit
	if residents<0 or reserved<0 or lineage<0 or effective<0 or effective>NATIVE_EXPLORATION_MAX:
		return 0
	return maxi(0,mini(effective-residents-reserved,LINEAGE-lineage-reserved))

# Existing local reservations are never spent by an unreserved founder or arrival.
static func admits(residents:int,reserved:int,lineage:int,amount:int=1,credit:int=0,limit:int=-1) -> bool:
	var effective:int=runtime_limit() if limit<0 else limit
	if residents<0 or reserved<0 or lineage<0 or amount<=0 or credit<0 or credit>reserved or credit>amount:
		return false
	return effective>=1 and effective<=NATIVE_EXPLORATION_MAX and residents+reserved+amount-credit<=effective and lineage+reserved+amount-credit<=LINEAGE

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

static func describe(residents:int,reserved:int,lineage:int,native_ceiling:int,visible_count:int,initial_count:int=0,limit:int=-1) -> Dictionary:
	var effective:int=runtime_limit() if limit<0 else limit
	return {"revision":REVISION,"recommendedInitial":SUGGESTED_INITIAL,"initialCount":initial_count,"runtimeLimit":effective,"renderLimit":effective,"residentCount":residents,"visibleCount":clampi(visible_count,0,residents),"reservedBirths":reserved,"visitorLimit":0,"visitorCount":0,"lineageCount":lineage,"lineageLimit":LINEAGE,"foodLimit":RELEASE_FOOD,"available":available(residents,reserved,lineage,effective),"nativeExplorationMax":clampi(native_ceiling,0,NATIVE_EXPLORATION_MAX),"expandedCapacityEnabled":effective>RELEASE_RESIDENTS,"worldCoordinates":{"width":1280,"height":720,"unit":"logicalPixel"}}
