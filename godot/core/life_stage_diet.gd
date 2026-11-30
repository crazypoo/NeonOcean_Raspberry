extends RefCounted
## Only explicitly curated juvenile prey subsets may hunt before maturity.
## All other taxa keep their prior virtual-stock diet and no juvenile hunts.
## No new adult graph edges, implicit custom prey, or claims of exact wild diets.
const JUVENILE_STOCKS={
	"green_sea_turtle":["seaweed","zoo","benthos"],
	"atlantic_bluefin_tuna":["forage","krill","benthos"],
	"pacific_bluefin_tuna":["zoo","krill","forage"]
}
const JUVENILE_PREY={
	"green_sea_turtle":["seagrass","seaweed","kelp"],
	"atlantic_bluefin_tuna":["shrimp","giant_tiger_prawn","northern_shrimp","krill","antarctic_krill","crystal_krill","squid"],
	"pacific_bluefin_tuna":["shrimp","giant_tiger_prawn","northern_shrimp","krill","antarctic_krill","crystal_krill","squid"]
}
static func immature(c:Dictionary) -> bool:
	return c.get("stage","adult") in ["juvenile","subadult"]
static func stocks(c:Dictionary,base:Array) -> Array:
	return JUVENILE_STOCKS.get(c.spec.id,base) if immature(c) else base
static func can_hunt(c:Dictionary) -> bool:
	return not immature(c) or JUVENILE_PREY.has(c.spec.id)
static func allows(a:Dictionary,b:Dictionary) -> bool:
	if not immature(a):
		return true
	return JUVENILE_PREY.get(a.spec.id,[]).has(b.spec.id)
static func label(c:Dictionary) -> String:
	if not immature(c):
		return "standard"
	if JUVENILE_STOCKS.has(c.spec.id):
		return "juvenile_mixed"
	return "juvenile_proxy"
