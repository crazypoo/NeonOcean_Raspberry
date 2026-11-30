extends RefCounted
## Explicit age-dependent proxy. Curated juvenile/subadult prey are subsets
## of the existing adult graph, not added scientific claims or new edges.
## Remaining taxa keep the previous virtual-stock diet and no immature hunts.
const JUVENILE_STOCKS={
	"green_sea_turtle":["seaweed","zoo","benthos"],
	"atlantic_bluefin_tuna":["forage","krill","benthos"],
	"pacific_bluefin_tuna":["zoo","krill","forage"],
	"atlantic_cod":["zoo","krill","benthos"],
	"pacific_halibut":["zoo","krill","benthos"],
	"haddock":["zoo","krill"],
	"atlantic_herring":["zoo"],
	"tiger_shark":["forage"],
	"blue_whale":["krill"],
	"humpback_whale":["krill"],
	"orca":["forage"],
	"sperm_whale":["forage"],
	"beluga":["forage","benthos"],
	"harbor_porpoise":["forage"],
	"hawaiian_monk_seal":["forage"],
	"ringed_seal":["forage","krill"]
}
const JUVENILE_PREY={
	"green_sea_turtle":["seagrass","seaweed","kelp"],
	"atlantic_bluefin_tuna":["shrimp","giant_tiger_prawn","northern_shrimp","krill","antarctic_krill","crystal_krill","squid"],
	"pacific_bluefin_tuna":["shrimp","giant_tiger_prawn","northern_shrimp","krill","antarctic_krill","crystal_krill","squid"],
	"atlantic_cod":["shrimp","giant_tiger_prawn","northern_shrimp","krill","antarctic_krill","crystal_krill"],
	"pacific_halibut":["shrimp","giant_tiger_prawn","northern_shrimp","krill","antarctic_krill","crystal_krill"],
	"haddock":["krill","antarctic_krill","crystal_krill"],
	"atlantic_herring":["zooplankton","arctic_copepod"],
	"tiger_shark":["pacific_sardine","atlantic_herring","capelin","squid"],
	"blue_whale":["krill","antarctic_krill","crystal_krill"],
	"humpback_whale":["krill","antarctic_krill","crystal_krill"],
	"orca":["atlantic_herring","pacific_sardine","capelin"],
	"sperm_whale":["squid"],
	"beluga":["atlantic_herring","pacific_sardine","capelin"],
	"harbor_porpoise":["atlantic_herring","pacific_sardine","capelin"],
	"hawaiian_monk_seal":["atlantic_herring","pacific_sardine","capelin"],
	"ringed_seal":["krill","antarctic_krill","crystal_krill"]
}
const SUBADULT_STOCKS={
	"green_sea_turtle":["seaweed","benthos"],
	"atlantic_bluefin_tuna":["forage","krill"],
	"pacific_bluefin_tuna":["forage","krill"],
	"atlantic_cod":["forage","benthos"],
	"pacific_halibut":["forage","benthos"],
	"haddock":["benthos","krill"],
	"atlantic_herring":["zoo","krill"],
	"tiger_shark":["forage"],
	"blue_whale":["krill"],
	"humpback_whale":["krill"],
	"orca":["forage"],
	"sperm_whale":["forage"],
	"beluga":["forage","benthos"],
	"harbor_porpoise":["forage"],
	"hawaiian_monk_seal":["forage"],
	"ringed_seal":["forage","krill"]
}
const SUBADULT_EXTRA_PREY={
	"atlantic_bluefin_tuna":["atlantic_herring","atlantic_mackerel","capelin"],
	"pacific_bluefin_tuna":["pacific_sardine","capelin"],
	"atlantic_cod":["capelin"],
	"pacific_halibut":["pacific_sardine","atlantic_herring","capelin"],
	"haddock":["shrimp","giant_tiger_prawn","northern_shrimp"],
	"atlantic_herring":["krill","antarctic_krill","crystal_krill"],
	"tiger_shark":["atlantic_cod","atlantic_mackerel","pacific_bluefin_tuna","atlantic_bluefin_tuna"],
	"blue_whale":[],
	"humpback_whale":["atlantic_herring","pacific_sardine","capelin"],
	"orca":["chum_salmon","atlantic_cod","squid"],
	"sperm_whale":[],
	"beluga":["squid"],
	"harbor_porpoise":["squid"],
	"hawaiian_monk_seal":["squid"],
	"ringed_seal":["atlantic_herring","pacific_sardine","capelin"]
}
# Rounded game milk-only cutoffs, derived from age and existing lineage.
const MILK_DAYS={
	"blue_whale":195,
	"humpback_whale":180,
	"orca":365,
	"sperm_whale":180,
	"beluga":365,
	"harbor_porpoise":240,
	"hawaiian_monk_seal":42,
	"ringed_seal":42
}
const NURSING_RADIUS_SQ:=6400.0
static func milk_dependent(c:Dictionary) -> bool:
	var days:float=float(MILK_DAYS.get(c.spec.id,0.0))
	return days>0.0 and not c.get("parents",[]).is_empty() and float(c.get("age_seconds",days*86400.0))<days*86400.0
static func mother(c:Dictionary,live:Dictionary) -> Dictionary:
	if not milk_dependent(c):
		return {}
	for uid in c.get("parents",[]):
		var parent:Dictionary=live.get(uid,{})
		if not parent.is_empty() and parent.uuid!=c.uuid and parent.spec.id==c.spec.id and parent.get("sex","")=="female" and float(parent.get("health",0.0))>0.0 and parent.get("stage","juvenile") in ["adult","elder"]:
			return parent
	return {}
static func phase(c:Dictionary) -> String:
	var stage:String=str(c.get("stage","adult"))
	# growth_phase is derived from age by Life, including after restoration.
	return "subadult" if stage=="juvenile" and c.get("growth_phase")=="subadult" else stage
static func immature(c:Dictionary) -> bool:
	return phase(c) in ["juvenile","subadult"]
static func stocks(c:Dictionary,base:Array) -> Array:
	if milk_dependent(c):
		return []
	var stage:=phase(c)
	if stage=="juvenile":
		return JUVENILE_STOCKS.get(c.spec.id,base)
	if stage=="subadult":
		return SUBADULT_STOCKS.get(c.spec.id,base)
	return base
static func can_hunt(c:Dictionary) -> bool:
	return not milk_dependent(c) and (not immature(c) or JUVENILE_PREY.has(c.spec.id))
static func allows(a:Dictionary,b:Dictionary) -> bool:
	if milk_dependent(a):
		return false
	var stage:=phase(a)
	if stage not in ["juvenile","subadult"]:
		return true
	var sid:String=a.spec.id
	return JUVENILE_PREY.get(sid,[]).has(b.spec.id) or (stage=="subadult" and SUBADULT_EXTRA_PREY.get(sid,[]).has(b.spec.id))
static func label(c:Dictionary) -> String:
	if not immature(c):
		return "standard"
	return "stage_proxy" if JUVENILE_STOCKS.has(c.spec.id) else "adult_proxy"
