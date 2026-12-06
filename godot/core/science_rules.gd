extends RefCounted
## Bounded runtime projection of the Raspberry-Pi science sidecar.
##
## This loader accepts only the sidecar's signed-in-code JSON shape.  It never
## executes source text, edits a world snapshot, or changes physiology/food
## ownership.  Rules are sampled at a fixed-tick boundary and only adjust an
## already-selected steering vector within small, allow-listed envelopes.

const MAX_BYTES:int=32768
const MAX_ACTIVE:int=256
const MAX_HISTORY:int=4
const RULE_TYPES:Array[String]=["cooperative_hunt","predator_defense","group_travel","seasonal_migration","parental_care","dive_profile","courtship_display","habitat_preference"]

var _path:String=""
var _revision:int=0
var _active:Array=[]
var _last_check_ms:int=-100000
var _state:String="unconfigured"

func clear() -> void:
	_path=""
	_revision=0
	_active=[]
	_last_check_ms=-100000
	_state="unconfigured"

func _valid_id(value:Variant) -> bool:
	if not value is String:
		return false
	var text:String=value
	return not text.is_empty() and text.length()<=128 and text.find("/")<0 and text.find("\\")<0 and text.find(" ")<0 and text.find("\n")<0

func _valid_digest(value:Variant) -> bool:
	if not value is String or value.length()!=64:
		return false
	for ch in String(value):
		if "0123456789abcdef".find(ch)<0:
			return false
	return true

func _valid_number(value:Variant) -> bool:
	return (typeof(value)==TYPE_INT or typeof(value)==TYPE_FLOAT) and is_finite(float(value)) and float(value)>=0.0 and float(value)<=1.0

func _valid_rule(value:Variant) -> bool:
	if not value is Dictionary:
		return false
	var row:Dictionary=value
	var required:Array[String]=["candidateId","speciesId","ruleType","parameters","conditions","baselineVersion","evidenceDigest","activatedAt","automatic"]
	for key in required:
		if not row.has(key):
			return false
	if not _valid_id(row.candidateId) or not _valid_id(row.speciesId) or row.ruleType not in RULE_TYPES:
		return false
	if not row.parameters is Dictionary or not row.conditions is Dictionary or not _valid_digest(row.evidenceDigest):
		return false
	if typeof(row.activatedAt) not in [TYPE_INT,TYPE_FLOAT] or not is_finite(float(row.activatedAt)) or float(row.activatedAt)<0.0 or not (row.automatic is bool):
		return false
	var parameters:Dictionary=row.parameters
	for key in parameters:
		if key not in ["strength","range"] or not _valid_number(parameters[key]):
			return false
	if not parameters.has("strength") or not parameters.has("range"):
		return false
	return canonical_string(row.conditions).length()<=4096 and String(row.baselineVersion).length()<=64

func canonical_string(value:Variant) -> String:
	# JSON.stringify is used only for a bounded size check; no source text is
	# interpreted as code.
	return JSON.stringify(value)

func _valid_document(value:Variant) -> bool:
	if not value is Dictionary:
		return false
	var document:Dictionary=value
	if document.keys().size()!=5 or document.get("schemaVersion")!=1 or not (document.get("ecologyWrites") is bool) or document.get("ecologyWrites")!=false:
		return false
	if typeof(document.get("revision"))!=TYPE_INT or int(document.revision)<0:
		return false
	if not document.active is Array or document.active.size()>MAX_ACTIVE or not document.history is Array or document.history.size()>MAX_HISTORY:
		return false
	for row in document.active:
		if not _valid_rule(row):
			return false
	return true

func _load(path:String) -> void:
	_active=[]
	_revision=0
	if path.is_empty() or not path.is_absolute_path() or not path.ends_with("science-rules-v1.json") or path.length()>512:
		_state="unconfigured"
		return
	var file:=FileAccess.open(path,FileAccess.READ)
	if file==null:
		_state="missing"
		return
	if file.get_length()>MAX_BYTES:
		_state="oversize"
		return
	var parsed:Variant=JSON.parse_string(file.get_as_text())
	if not _valid_document(parsed):
		_state="invalid"
		return
	_revision=int(parsed.revision)
	_active=parsed.active.duplicate(true)
	_state="active" if not _active.is_empty() else "empty"

func refresh_if_changed(force:bool=false) -> void:
	var configured:=OS.get_environment("NEONOCEAN_SCIENCE_RULES")
	if configured.is_empty():
		var world_root:=OS.get_environment("NEONOCEAN_WORLD_ROOT")
		if not world_root.is_empty():
			configured=world_root.path_join("science-rules-v1.json")
	if configured!=_path:
		_path=configured
		force=true
	var now:=Time.get_ticks_msec()
	if not force and now-_last_check_ms<1000:
		return
	_last_check_ms=now
	_load(_path)

func steer(creature:Dictionary, desired:Vector2, speed:float, now:float, action:String, blocked:bool=false) -> Vector2:
	if blocked or _active.is_empty():
		return desired
	var spec:Dictionary=creature.get("spec",{})
	var species_id:=str(spec.get("id",""))
	var result:=desired
	for row in _active:
		if str(row.get("speciesId",""))!=species_id:
			continue
		var parameters:Dictionary=row.parameters
		var strength:=clampf(float(parameters.strength),0.0,1.0)
		var reach:=clampf(float(parameters.range),0.0,1.0)
		var gain:=strength*(0.5+0.5*reach)
		match str(row.ruleType):
			"cooperative_hunt","group_travel":
				if action in ["cruise","pursuit","follow"]:
					result*=1.0+gain*0.08
			"predator_defense":
				if action in ["escape","combat_retreat","defend","intervene"]:
					result*=1.0+gain*0.12
			"seasonal_migration":
				if action=="cruise":
					result.x+=float(creature.get("dir",1.0))*speed*gain*0.16
			"parental_care":
				if action in ["follow","guard","nursery"]:
					result*=1.0+gain*0.06
			"dive_profile":
				if action in ["cruise","surface"]:
					result.y+=sin(now*0.2+float(creature.get("phase",0.0)))*speed*gain*0.12
			"courtship_display":
				if action=="courtship":
					result*=1.0+gain*0.05
			"habitat_preference":
				# Habitat ownership remains in RegionalEnvironment.  This rule
				# is intentionally observational until a bounded habitat target
				# is supplied by that owner.
				pass
	return result

func summary() -> Dictionary:
	return {"state":_state,"revision":_revision,"active":_active.size(),"pathConfigured":not _path.is_empty(),"ecologyWrites":false}
