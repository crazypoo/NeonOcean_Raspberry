extends RefCounted
## Read-only, catalog-only data. Never activate or spawn from this class.
const PATH := "res://data/ocean_catalog_v1.json"
const MAX_BYTES := 131072
const OCEANS := ["pacific","atlantic","indian","arctic","southern"]
var _data: Dictionary = {}

func load_catalog() -> bool:
	_data.clear()
	var f:=FileAccess.open(PATH,FileAccess.READ)
	if f==null or f.get_length()>MAX_BYTES:
		return false
	var raw: Variant=JSON.parse_string(f.get_as_text())
	if not raw is Dictionary or raw.get("schemaVersion")!=1 or raw.get("catalogVersion")!=1:
		return false
	if not raw.get("oceans") is Array or raw.oceans.size()!=5 or not raw.get("biomes") is Array or raw.biomes.size()!=15:
		return false
	var seen: Dictionary={}
	var basins: Dictionary={}
	for o in raw.oceans:
		if not o is Dictionary or not OCEANS.has(o.get("id")) or basins.has(o.id):
			return false
		basins[o.id]=0
	for b in raw.biomes:
		if not b is Dictionary or not b.get("id") is String or seen.has(b.id) or not basins.has(b.get("oceanId")) or b.get("activation")!="catalog_only":
			return false
		seen[b.id]=true
		basins[b.oceanId]+=1
	for count in basins.values():
		if count!=3:
			return false
	_data=raw
	return true

func oceans() -> Array:
	return _data.get("oceans",[]).duplicate(true)

func biomes(ocean_id: String) -> Array:
	var result: Array=[]
	for b in _data.get("biomes",[]):
		if b.oceanId==ocean_id:
			result.append(b.duplicate(true))
	return result

func biome(biome_id: String) -> Dictionary:
	for b in _data.get("biomes",[]):
		if b.id==biome_id:
			return b.duplicate(true)
	return {}

func catalog_version() -> int:
	return int(_data.get("catalogVersion",0))
