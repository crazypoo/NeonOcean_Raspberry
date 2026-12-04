extends RefCounted
## Short-lived, owner-local steering received through a signed contact frame.
## No remote resident, relationship, food credit or authority is created.
static func goal(c:Dictionary,clock:float,enabled:bool) -> Dictionary:
	var hint:Variant=c.get("sharedSchool")
	if not hint is Dictionary:
		c.erase("sharedSchool")
		return {}
	var until:Variant=hint.get("until")
	var expiry:Variant=hint.get("expiresAt")
	if not enabled or OS.get_environment("NEONOCEAN_SHARED_V2_FRAME")!="1" or hint.get("version")!=1 or not (until is float or until is int) or not (expiry is float or expiry is int) or not is_finite(float(until)) or not is_finite(float(expiry)) or float(until)<=clock or float(until)>clock+10.000001 or float(expiry)<=Time.get_unix_time_from_system() or float(expiry)>Time.get_unix_time_from_system()+20.000001:
		c.erase("sharedSchool")
		return {}
	var direction:Variant=hint.get("direction")
	var edge:Variant=hint.get("edge")
	if not direction in [-1,1] or not edge in ["left","right"] or not bool(c.spec.school) or bool(c.get("protected",false)) or bool(c.get("favorite",false)) or not str(c.get("companion_name","")).is_empty() or float(c.health)<55.0 or float(c.energy)<30.0 or float(c.satiety)<60.0 or bool(c.get("environment_risk",false)) or bool(c.get("air_risk",false)):
		c.erase("sharedSchool")
		return {}
	var p:Vector2=c.pos
	if (edge=="left" and p.x>115.0) or (edge=="right" and p.x<1165.0):
		c.erase("sharedSchool")
		return {}
	var x:=24.0 if edge=="left" else 1256.0
	var y:=clampf(p.y+float(direction)*80.0,float(c.spec.min_y),float(c.spec.max_y))
	return {"pos":Vector2(x,y)}
