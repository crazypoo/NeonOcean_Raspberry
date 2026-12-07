extends RefCounted
## Process-shared immutable bundled definitions. Load on owner thread at setup.
## Mutable world state, OTA definitions and native runtime indices are not shared.
static var _catalog:Dictionary={}
## Versioned, process-shared immutable definitions.  World instances keep only
## references to these rows; population counts and all runtime fields remain
## world-local.  The key includes the signed resource version so an updated
## resource never mutates an existing resident's definition in place.
static var _definition_pool:Dictionary={}

static func freeze(value:Variant) -> void:
	if value is Dictionary:
		for key in value:
			freeze(value[key])
		value.make_read_only()
	elif value is Array:
		for child in value:
			freeze(child)
		value.make_read_only()

static func load_shared() -> Dictionary:
	if not _catalog.is_empty():
		return _catalog
	var raw:Variant=JSON.parse_string(FileAccess.get_file_as_string("res://data/species.json"))
	if not raw is Array or raw.is_empty():
		return {}
	var candidate:Dictionary={}
	for spec in raw:
		if not spec is Dictionary or not spec.get("id") is String or spec.id.is_empty() or candidate.has(spec.id):
			return {}
		candidate[spec.id]=spec
	freeze(candidate)
	_catalog=candidate
	return _catalog

static func detached() -> Dictionary:
	return load_shared().duplicate(true)

static func canonical(spec:Dictionary) -> Dictionary:
	if spec.is_empty():
		return spec
	var candidate:Dictionary=spec.duplicate(true)
	# A count is a scene/population request, not part of an individual
	# definition.  Keeping it out of the pooled row prevents every spawn
	# request from creating a new static object.
	candidate.erase("count")
	var species_id:String=str(candidate.get("id",""))
	var resource_version:String=str(candidate.get("resourceVersion","bundled"))
	var prefix:String=species_id+"@"+resource_version
	var cached:Variant=_definition_pool.get(prefix)
	if cached is Dictionary and cached==candidate:
		return cached
	# A malformed/custom pack must not silently replace the first definition
	# for a version.  Reuse an equal collision row when another world already
	# interned it; otherwise retain a separate deterministic pool entry.
	for pool_key in _definition_pool:
		if str(pool_key).begins_with(prefix+"#"):
			var alternate:Variant=_definition_pool[pool_key]
			if alternate is Dictionary and alternate==candidate:
				return alternate
	freeze(candidate)
	var key:String=prefix if not _definition_pool.has(prefix) else prefix+"#"+str(_definition_pool.size())
	_definition_pool[key]=candidate
	return candidate
