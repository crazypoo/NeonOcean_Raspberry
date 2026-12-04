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

# All durable graph edges are direct signed memberships. Local steering
# elects the best directly observed rank, not a global consensus leader.
static func active_link(c:Dictionary,hint:Variant,now:float) -> bool:
	if not hint is Dictionary:
		return false
	var expiry:Variant=hint.get("expiresAt")
	var edge:Variant=hint.get("edge")
	if hint.get("version")!=1 or hint.get("species")!=c.spec.id or not (expiry is float or expiry is int) or not is_finite(float(expiry)) or float(expiry)<=now or float(expiry)>now+60.000001 or not edge in ["left","right"] or not hint.get("direction") in [-1,1] or not preload("res://core/shared_rendezvous.gd").valid_request(hint.get("group")) or not preload("res://core/shared_rendezvous.gd").valid_request(hint.get("request")):
		return false
	return (edge=="left" and c.pos.x<=115.0) or (edge=="right" and c.pos.x>=1165.0)

static func group_goal(c:Dictionary,enabled:bool,route:Dictionary={}) -> Dictionary:
	var now:=Time.get_unix_time_from_system()
	var healthy:bool=enabled and OS.get_environment("NEONOCEAN_SHARED_V2_FRAME")=="1" and bool(c.spec.school) and c.stage=="adult" and not c.get("protected",false) and not c.get("favorite",false) and str(c.get("companion_name","")).is_empty() and not c.get("brooding",false) and str(c.get("partner_uuid","")).is_empty() and float(c.health)>=55.0 and float(c.energy)>=30.0 and float(c.satiety)>=60.0 and not c.get("environment_risk",false) and not c.get("air_risk",false)
	for field in ["sharedGroupProposal","sharedGroup"]:
		if c.has(field) and (not healthy or not active_link(c,c.get(field),now)):
			c.erase(field)
	var active:Variant=c.get("sharedGroup")
	var leader:String=str(active.get("leader",c.uuid)) if active is Dictionary else str(c.uuid)
	if c.has("sharedGroupLinks"):
		var links:Variant=c.get("sharedGroupLinks")
		active=null
		if not healthy or not links is Dictionary or links.size()>3:
			c.erase("sharedGroupLinks")
			c.erase("sharedGroup")
			return {}
		# The best signed direct peer rank is stable for each lease.
		# Departed or stale neighbors cannot influence new steering.
		var best_rank:float=-1.0
		var local_rank:float=float(c.health)+float(c.energy)+float(c.genome.boldness)*10.0
		var best_peer:String=""
		for owner in links.keys():
			var hint:Variant=links[owner]
			if not active_link(c,hint,now) or hint.get("peerOwner")!=owner:
				links.erase(owner)
				continue
			var peer_rank:Variant=hint.get("peerRank")
			if not (peer_rank is int or peer_rank is float) or not is_finite(float(peer_rank)) or float(peer_rank)<0.0 or float(peer_rank)>210.0:
				links.erase(owner)
				continue
			var peer:String=str(hint.get("peer",""))
			if active==null or float(peer_rank)>best_rank or (float(peer_rank)==best_rank and peer<best_peer):
				active=hint
				best_rank=float(peer_rank)
				best_peer=peer
		if links.is_empty():
			c.erase("sharedGroupLinks")
			c.erase("sharedGroup")
			return {}
		leader=best_peer if best_rank>local_rank or (best_rank==local_rank and best_peer<str(c.uuid)) else str(c.uuid)
		if not route.is_empty():
			var next_link:Variant=links.get(route.get("peerOwner"))
			if next_link is Dictionary and preload("res://core/shared_group_motion.gd").matches(c,route,next_link):
				active=next_link
				leader=str(route.leader)
	if not active is Dictionary:
		return {}
	var p:Vector2=c.pos
	var direction:float=float(active.direction)
	var top:float=float(c.spec.min_y)
	var bottom:float=float(c.spec.max_y)
	if p.y<=top+25.0:
		direction=1.0
	elif p.y>=bottom-25.0:
		direction=-1.0
	var advance:float=80.0 if leader==c.uuid else 50.0
	var x:float=24.0 if active.edge=="left" else 1256.0
	return {"pos":Vector2(x,clampf(p.y+direction*advance,top,bottom))}
