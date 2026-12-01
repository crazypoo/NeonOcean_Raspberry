extends RefCounted
## Process-shared immutable bundled definitions. Load on owner thread at setup.
## Mutable world state, OTA definitions and native runtime indices are not shared.
static var _catalog:Dictionary={}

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
