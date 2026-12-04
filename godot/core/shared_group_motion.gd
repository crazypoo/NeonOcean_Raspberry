extends RefCounted
## Same-user, short-lived movement projection only. No network access,
## persistent state, native ownership, health or resource authority.
const MAX_BYTES:=32768
const MAX_ROWS:=16
const Rendezvous=preload("res://core/shared_rendezvous.gd")

static func number(v:Variant,lo:float,hi:float) -> bool:
	return (v is int or v is float) and is_finite(float(v)) and float(v)>=lo and float(v)<=hi

static func uuid(v:Variant) -> bool:
	if not v is String or v.length()!=36:
		return false
	for i in range(36):
		if i in [8,13,18,23]:
			if v[i]!="-":
				return false
		elif not "0123456789abcdef".contains(v[i]):
			return false
	return true

static func parse(value:Variant,scope:Dictionary,revision:int,wall:float,now:int,prior:Dictionary={}) -> Dictionary:
	if revision<0 or scope.is_empty() or not value is Dictionary or value.get("version")!=1 or value.get("scope")!=scope:
		return {}
	var stamp:Variant=value.get("publishedAt")
	var status:Variant=value.get("status")
	if not number(stamp,wall-3.0,wall) or not status is Dictionary or status.get("controlRevision")!=revision or status.get("ecologyWrites")!=false or not Rendezvous.valid_request(status.get("epoch")):
		return {}
	var term:Variant=status.get("localDurableRound")
	var group:Variant=status.get("ecologyGroupView")
	if not term is Dictionary or not Rendezvous.valid_request(term.get("digest")) or not Rendezvous.valid_request(term.get("membershipEpoch")) or not group is Dictionary or group.get("complete")!=true or group.get("consistent")!=true or group.get("writes")!=false:
		return {}
	var decision:Variant=group.get("decision")
	var steering:Variant=group.get("steering")
	if not decision is Dictionary or decision.get("state")!="confirmed" or decision.get("writes")!=false or not number(decision.get("expectedOwners"),2,5) or decision.get("confirmedOwners")!=decision.get("expectedOwners") or not steering is Dictionary or steering.get("version")!=1 or not Rendezvous.valid_request(steering.get("digest")) or steering.get("digest")!=decision.get("digest"):
		return {}
	var expiry:Variant=steering.get("expiresAt")
	if not number(expiry,wall,float(stamp)+3.000001) or not number(decision.get("expiresAt"),float(expiry),float(stamp)+60.000001) or float(expiry)<=wall:
		return {}
	var rows:Variant=steering.get("rows")
	if not rows is Array or rows.is_empty() or rows.size()>MAX_ROWS:
		return {}
	var result:Dictionary={}
	for row in rows:
		if not row is Dictionary or row.size()!=12 or not uuid(row.get("subject")) or not uuid(row.get("peer")) or not uuid(row.get("leader")) or row.subject==row.peer or result.has(row.subject) or not row.get("species") is String or row.species.is_empty() or row.species.length()>48:
			return {}
		for field in ["owner","scope","peerOwner","peerScope","group","request","leaderOwner","component"]:
			if not Rendezvous.valid_request(row.get(field)):
				return {}
		if row.owner==row.peerOwner:
			return {}
		result[row.subject]=row.duplicate(true)
	var deadline:int=now+maxi(0,floori((float(expiry)-wall)*1000.0))
	# Re-reading a mailbox never extends its monotonic deadline, even
	# when the system wall clock has moved backwards.
	if prior.get("scope")==scope and prior.get("epoch")==status.epoch and prior.get("revision")==revision:
		if float(stamp)<float(prior.get("stamp",-1.0)):
			return {}
		if float(stamp)==float(prior.get("stamp",-1.0)):
			if prior.get("digest")!=steering.digest or prior.get("rows")!=result:
				return {}
			deadline=mini(deadline,int(prior.get("deadline",0)))
	if deadline<=now:
		return {}
	return {"scope":scope.duplicate(true),"epoch":status.epoch,"revision":revision,
		"stamp":float(stamp),"deadline":deadline,"wallExpiry":float(expiry),
		"digest":steering.digest,"rows":result}

static func read(path:String,scope:Dictionary,revision:int,wall:float,now:int,prior:Dictionary={}) -> Dictionary:
	if path.is_empty() or not FileAccess.file_exists(path):
		return {}
	var file:=FileAccess.open(path,FileAccess.READ)
	if file==null or file.get_length()>MAX_BYTES:
		return {}
	var value:Variant=JSON.parse_string(file.get_as_text())
	file.close()
	return parse(value,scope,revision,wall,now,prior)

static func active(plan:Dictionary,wall:float,now:int) -> bool:
	return not plan.is_empty() and now<int(plan.get("deadline",0)) and wall<float(plan.get("wallExpiry",0.0)) and wall>=float(plan.get("stamp",0.0))

static func matches(c:Dictionary,route:Dictionary,link:Dictionary) -> bool:
	# Never install an edge from a projection: the local durable contact
	# must still be present and match the exact selected route.
	if route.get("subject")!=c.uuid or route.get("species")!=c.spec.id:
		return false
	for field in ["peer","peerOwner","peerScope","group","request","species"]:
		if route.get(field)!=link.get(field):
			return false
	return true
