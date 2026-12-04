extends RefCounted
## Local-only preference attached to a committed resident handoff.
## A hint never authorizes contact, injury, conception or resource writes.

static func target(c:Dictionary,kind:String,clock:float,live:Dictionary,enabled:bool,completed:bool=false) -> String:
	var hint:Variant=c.get("sharedRendezvous")
	if not hint is Dictionary:
		c.erase("sharedRendezvous")
		return ""
	if hint.get("kind")!=kind:
		return ""
	var until:Variant=hint.get("until")
	var uid:Variant=hint.get("target")
	var request:Variant=hint.get("request")
	if not enabled or hint.get("version")!=1 or not (until is float or until is int) or not is_finite(float(until)) or float(until)<=clock or float(until)>clock+30.000001 or not uid is String or uid==c.uuid or not live.has(uid) or not valid_request(request):
		c.erase("sharedRendezvous")
		return ""
	var peer:Dictionary=live[uid]
	if (not completed and float(peer.get("health",0.0))<=0.0) or bool(peer.get("protected",false)) or bool(peer.get("favorite",false)) or not str(peer.get("companion_name","")).is_empty():
		c.erase("sharedRendezvous")
		return ""
	return uid

static func valid_request(value:Variant) -> bool:
	if not value is String or value.length()!=64:
		return false
	for i in range(64):
		var code:int=value.unicode_at(i)
		if not ((code>=48 and code<=57) or (code>=97 and code<=102)):
			return false
	return true

static func prefer(c:Dictionary,kind:String,uid:String) -> float:
	var hint:Variant=c.get("sharedRendezvous")
	if hint is Dictionary and hint.get("kind")==kind and hint.get("target")==uid:
		return 0.75
	return 1.0

static func consume(c:Dictionary,kind:String) -> void:
	var hint:Variant=c.get("sharedRendezvous")
	if hint is Dictionary and hint.get("kind")==kind:
		c.erase("sharedRendezvous")


# Durable local conception provenance, NOT the detached sharedGestation
# authority. Both parents remain actual local residents at conception.
static func breeding_origin(c:Dictionary,mate:String,clock:float,live:Dictionary,enabled:bool) -> Dictionary:
	if target(c,"breeding",clock,live,enabled)!=mate:
		return {}
	return {"request":c.sharedRendezvous.request,"father":str(c.uuid),"mother":mate}

static func valid_origin(raw:Variant,mother:Variant,father:Variant) -> bool:
	return raw is Dictionary and raw.size()==3 and valid_request(raw.get("request")) and mother is String and father is String and mother!=father and raw.get("mother")==mother and raw.get("father")==father

static func birth_details(reservation:Dictionary,parents:Array) -> Dictionary:
	var result:Dictionary={"parents":parents.duplicate()}
	var origin:Variant=reservation.get("sharedBreedingOrigin")
	if parents.size()==2 and valid_origin(origin,parents[0],parents[1]):
		result.merge({"sharedRequest":origin.request,"sharedActor":origin.father,"sharedTarget":origin.mother})
	return result

# An event is emitted only by the existing successful native-facing
# encounter path. A selected target is not a completed encounter.
static func complete(c:Dictionary,kind:String,uid:String,clock:float,live:Dictionary,enabled:bool,terminal:bool=true) -> Dictionary:
	if target(c,kind,clock,live,enabled,true)!=uid:
		return {}
	var hint:Dictionary=c.sharedRendezvous
	var request:Variant=hint.get("request")
	if not request is String or request.length()!=64:
		consume(c,kind)
		return {}
	var evidence:Dictionary={"sharedRequest":request,"sharedActor":str(c.uuid),"sharedTarget":uid}
	# A lethal-enabled hunt can require several contacts. Keep the original
	# deadline (never extend it) through intermediate injuries.
	if terminal:
		consume(c,kind)
	return evidence
