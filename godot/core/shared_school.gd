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

# New negotiated memberships are stable across renewals; wall expiry is
# authoritative even while a device is sleeping or the simulation is paused.
static func group_goal(c:Dictionary,enabled:bool) -> Dictionary:
	var now:=Time.get_unix_time_from_system()
	var healthy:bool=enabled and OS.get_environment("NEONOCEAN_SHARED_V2_FRAME")=="1" and bool(c.spec.school) and c.stage=="adult" and not c.get("protected",false) and not c.get("favorite",false) and str(c.get("companion_name","")).is_empty() and not c.get("brooding",false) and str(c.get("partner_uuid","")).is_empty() and float(c.health)>=55.0 and float(c.energy)>=30.0 and float(c.satiety)>=60.0 and not c.get("environment_risk",false) and not c.get("air_risk",false)
	for field in ["sharedGroupProposal","sharedGroup"]:
		if not c.has(field):
			continue
		var hint:Variant=c.get(field)
		if not healthy or not hint is Dictionary:
			c.erase(field)
			continue
		var expiry:Variant=hint.get("expiresAt")
		var edge:Variant=hint.get("edge")
		if hint.get("version")!=1 or hint.get("species")!=c.spec.id or not (expiry is float or expiry is int) or not is_finite(float(expiry)) or float(expiry)<=now or float(expiry)>now+60.000001 or not edge in ["left","right"] or not hint.get("direction") in [-1,1] or not preload("res://core/shared_rendezvous.gd").valid_request(hint.get("group")) or not preload("res://core/shared_rendezvous.gd").valid_request(hint.get("request")):
			c.erase(field)
			continue
		if (edge=="left" and c.pos.x>115.0) or (edge=="right" and c.pos.x<1165.0):
			c.erase(field)
	var active:Variant=c.get("sharedGroup")
	if not active is Dictionary:
		return {}
	var p:Vector2=c.pos
	var direction:float=float(active.direction)
	# Both sides turn at the same local depth boundary, while the elected
	# leader swims a slightly larger advance than the follower.
	var top:float=float(c.spec.min_y)
	var bottom:float=float(c.spec.max_y)
	if p.y<=top+25.0:
		direction=1.0
	elif p.y>=bottom-25.0:
		direction=-1.0
	var advance:float=80.0 if active.get("leader")==c.uuid else 50.0
	var x:float=24.0 if active.edge=="left" else 1256.0
	return {"pos":Vector2(x,clampf(p.y+direction*advance,top,bottom))}
