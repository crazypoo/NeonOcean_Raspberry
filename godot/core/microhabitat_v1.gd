extends RefCounted
## Derived, read-only MICRO V1. No independent world, clock, resources or ownership.
## Geometry is a provisional 2D projection of the signed/active scene, not physics.
const Regions = preload("res://core/region_index.gd")
const MAX_FEATURES: int = 64
const MAX_CANDIDATES: int = 32
const MATERIALS: Dictionary = {"rock":"rock","cave":"rock","coral":"reef","weed":"vegetation","anemone":"reef","shell":"shell","wreck":"structure","chest":"structure"}
const MODEL: String = "game_approximation"

static func number(value: Variant) -> bool:
	return (value is int or value is float) and is_finite(float(value))

static func geometry(scene: Dictionary) -> Dictionary:
	var raw: Variant = scene.get("decorations", [])
	if not raw is Array or raw.size() > MAX_FEATURES or not scene.get("id") is String:
		return {}
	var rows: Array[Dictionary] = []
	var seen: Dictionary = {}
	for value in raw:
		if not value is Dictionary:
			return {}
		var d: Dictionary = value
		var id: String = str(d.get("id", ""))
		var kind: String = str(d.get("kind", ""))
		if id.is_empty() or seen.has(id) or not MATERIALS.has(kind):
			return {}
		for k in ["x","y","radius"]:
			if not number(d.get(k)):
				return {}
		var x: float = float(d.x)
		var y: float = float(d.y)
		var radius: float = float(d.radius)
		if x < 0.0 or x > 1.0 or y < 0.0 or y > 1.0 or radius <= 0.0 or radius > 1280.0:
			return {}
		var center: Vector2 = Vector2(x * 1280.0, y * 720.0)
		seen[id] = true
		rows.append({"id":id,"kind":kind,"material":MATERIALS[kind],"center":center,"radius":radius,"region":Regions.cell(center),"opaque":kind in ["rock","wreck","chest"],"shelter":kind in ["cave","shell","weed","anemone","coral"]})
	return {"version":1,"sceneId":scene.id,"evidence":MODEL,"features":rows}

static func adjacent(from_cell: int, to_cell: int) -> bool:
	if from_cell < 0 or to_cell < 0 or from_cell >= Regions.COLS*Regions.ROWS or to_cell >= Regions.COLS*Regions.ROWS:
		return false
	var ax: int = from_cell % Regions.COLS
	var ay: int = floori(float(from_cell)/float(Regions.COLS))
	var bx: int = to_cell % Regions.COLS
	var by: int = floori(float(to_cell)/float(Regions.COLS))
	return absi(ax-bx)+absi(ay-by)==1

static func in_world(p: Vector2) -> bool:
	var bounds: Rect2 = Rect2(Regions.ORIGIN, Regions.CELL * Vector2(Regions.COLS,Regions.ROWS))
	return p.is_finite() and bounds.has_point(p)

static func blocked(layout: Dictionary, start: Vector2, finish: Vector2) -> bool:
	if layout.is_empty() or not in_world(start) or not in_world(finish):
		return true
	for row in layout.features:
		if not bool(row.opaque):
			continue
		var center: Vector2 = row.center
		var nearest: Vector2 = Geometry2D.get_closest_point_to_segment(center,start,finish) if start != finish else start
		if nearest.distance_squared_to(center) <= float(row.radius)*float(row.radius):
			return true
	return false

static func shelter_candidates(layout: Dictionary, p: Vector2, body_radius: float, reach: float) -> Array[String]:
	var result: Array[String] = []
	if layout.is_empty() or not in_world(p) or not is_finite(body_radius) or body_radius < 0.0 or not is_finite(reach) or reach < 0.0:
		return result
	for row in layout.features:
		var center: Vector2 = row.center
		if bool(row.shelter) and body_radius <= float(row.radius)*0.25 and p.distance_to(center)<=reach and not blocked(layout,p,center):
			result.append(str(row.id))
	return result

static func sample(sim, layout: Dictionary, p: Vector2) -> Dictionary:
	if sim == null or layout.is_empty() or not in_world(p):
		return {}
	var eco = sim.ecology
	var habitat = eco.habitat
	var depth: float = habitat.depth(p.y)
	var light: float = habitat.light_at(p.y,float(eco.light))
	var oxygen: float = habitat.oxygen_at(p.y,float(eco.oxygen))
	var temperature: float = habitat.temperature_at(p.y,float(eco.temperature))
	var salinity: float = habitat.salinity_at(p.y,float(eco.salinity))
	var nutrients: float = habitat.column.concentration_at(depth,float(eco.nutrients))
	var bed_cover: float = habitat.bed.cover(p)
	var flow: Vector2 = sim.current
	var clock: float = habitat.clock
	if not flow.is_finite() or not is_finite(clock):
		return {}
	for v in [depth,light,oxygen,temperature,salinity,nutrients,bed_cover]:
		if not number(v):
			return {}
	var cover: float = clampf(bed_cover,0.0,1.0)
	for row in layout.features:
		var center: Vector2 = row.center
		if center.distance_to(p) <= float(row.radius) and row.kind in ["weed","coral","anemone"]:
			cover = maxf(cover,0.5)
	# Canonical regional light already includes daylight/event effects.
	# This sample never applies another ecology multiplier or transfers mass.
	return {"version":1,"evidence":MODEL,"region":Regions.cell(p),"depthMeters":depth,"layer":habitat.layer_at(p.y),"temperatureC":temperature,"salinityPSU":salinity,"oxygenIndex":oxygen,"lightIndex":light,"nutrientIndex":nutrients,"turbidityProxy":1.0+maxf(0.0,nutrients-12.0)*0.005,"current":flow,"coverIndex":cover,"clock":clock,"event":str(habitat.event),"substrate":"seabed_unspecified" if p.y>=habitat.BOTTOM_Y-40.0 else "water","resourceOwner":"existing_world"}

# Caller supplies an already bounded spatial candidate set. No global scan,
# no memory of stale targets, no biological writes; saturation is explicit.
static func visual_observations(layout: Dictionary, origin: Vector2, heading: Vector2, distance: float, half_angle: float, light: float, candidates: Array) -> Dictionary:
	var visible: Array[Dictionary] = []
	if layout.is_empty() or not in_world(origin) or not heading.is_finite() or heading.length_squared()<=0.000001 or not is_finite(distance) or distance<=0.0 or distance>1280.0 or not is_finite(half_angle) or half_angle<0.0 or half_angle>PI or not is_finite(light):
		return {"valid":false,"visible":visible,"checked":0,"saturated":false}
	var reach: float = distance * clampf(light,0.0,1.0)
	var axis: Vector2 = heading.normalized()
	var checked: int = mini(candidates.size(),MAX_CANDIDATES)
	for i in range(checked):
		if not candidates[i] is Dictionary:
			continue
		var row: Dictionary = candidates[i]
		var pos: Variant = row.get("pos")
		if not pos is Vector2 or not in_world(pos) or not row.get("uuid") is String:
			continue
		var offset: Vector2 = Vector2(pos)-origin
		var length: float = offset.length()
		if length<=0.000001 or length>reach or axis.dot(offset/length)<cos(half_angle) or blocked(layout,origin,pos):
			continue
		visible.append({"uuid":row.uuid,"position":pos,"confidence":clampf(1.0-length/maxf(0.001,reach),0.0,1.0)})
	return {"valid":true,"visible":visible,"checked":checked,"saturated":candidates.size()>MAX_CANDIDATES,"evidence":MODEL}
