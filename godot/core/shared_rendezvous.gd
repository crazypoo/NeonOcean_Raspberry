extends RefCounted
## Local-only preference attached to a committed resident handoff.
## A hint never authorizes contact, injury, conception or resource writes.

static func target(c:Dictionary,kind:String,clock:float,live:Dictionary,enabled:bool) -> String:
	var hint:Variant=c.get("sharedRendezvous")
	if not hint is Dictionary:
		c.erase("sharedRendezvous")
		return ""
	if hint.get("kind")!=kind:
		return ""
	var until:Variant=hint.get("until")
	var uid:Variant=hint.get("target")
	if not enabled or hint.get("version")!=1 or not (until is float or until is int) or not is_finite(float(until)) or float(until)<=clock or float(until)>clock+30.000001 or not uid is String or uid==c.uuid or not live.has(uid):
		c.erase("sharedRendezvous")
		return ""
	return uid

static func prefer(c:Dictionary,kind:String,uid:String) -> float:
	var hint:Variant=c.get("sharedRendezvous")
	if hint is Dictionary and hint.get("kind")==kind and hint.get("target")==uid:
		return 0.75
	return 1.0

static func consume(c:Dictionary,kind:String) -> void:
	var hint:Variant=c.get("sharedRendezvous")
	if hint is Dictionary and hint.get("kind")==kind:
		c.erase("sharedRendezvous")
