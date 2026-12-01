extends RefCounted
## Candidate decisions over observed information, no writes to canonical ecology.
const Micro = preload("res://core/microhabitat_v1.gd")
const MAX_OPTIONS: int = 32

static func shelter(layout: Dictionary, origin: Vector2, body_radius: float, reach: float, occupancy: Dictionary) -> String:
	var ids: Array[String] = Micro.shelter_candidates(layout,origin,body_radius,reach)
	var best: String = ""
	var nearest: float = INF
	for row in layout.get("features",[]):
		if not ids.has(str(row.id)):
			continue
		var used: int = int(occupancy.get(row.id,0))
		if used<0 or used>=int(row.slots):
			continue
		var center: Vector2 = row.center
		var distance: float = origin.distance_squared_to(center)
		if distance<nearest:
			nearest=distance
			best=str(row.id)
	return best

static func choose(layout: Dictionary, origin: Vector2, radius: float, options: Array, purpose: String, preferred: String="") -> Dictionary:
	if purpose not in ["benthic","forage","migration"]:
		return {}
	var best: Dictionary = {}
	var score: float = -INF
	for i in range(mini(MAX_OPTIONS,options.size())):
		if not options[i] is Dictionary:
			continue
		var row: Dictionary = options[i]
		var p: Variant = row.get("position")
		if not p is Vector2 or not Micro.reachable(layout,origin,p,radius):
			continue
		var quality: Variant = row.get("quality")
		var resource: Variant = row.get("resource",0.0)
		if not Micro.number(quality) or not Micro.number(resource):
			continue
		var value: float = clampf(float(quality),0.0,1.0)-origin.distance_to(p)/1280.0
		if purpose=="benthic" and str(row.get("substrate",""))==preferred:
			value+=0.25
		if purpose=="forage":
			value+=clampf(float(resource),0.0,1.0)
		if value>score:
			score=value
			best={"position":p,"score":score}
	return best

static func contact_possible(layout: Dictionary, predator: Vector2, prey: Vector2, reach: float, body_radius: float) -> bool:
	# Camouflage changes detection probability, not physical contact geometry.
	return is_finite(reach) and reach>=0.0 and predator.distance_to(prey)<=reach and not Micro.blocked(layout,predator,prey,body_radius)
