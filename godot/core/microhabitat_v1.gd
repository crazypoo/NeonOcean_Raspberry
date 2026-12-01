extends RefCounted
## Derived, read-only MICRO V1. No independent world, clock, resources or ownership.
## Geometry is a provisional 2D projection of the signed/active scene, not physics.
const Regions = preload("res://core/region_index.gd")
const MAX_FEATURES: int = 64
const MAX_CANDIDATES: int = 32
const MATERIALS: Dictionary = {"rock":"rock","cave":"rock","coral":"reef","weed":"vegetation","anemone":"reef","shell":"shell","wreck":"structure","chest":"structure"}
const MODEL: String = "game_approximation"
# Conservative projected footprints from the existing renderer.
# Legacy scene radius denotes shelter, not an opaque footprint.
const FOOTPRINT: Dictionary = {"rock":48.0,"wreck":68.0,"chest":38.0,"coral":55.0,"weed":55.0,"anemone":55.0,"shell":24.0,"cave":56.0}
const OUTLINES: Dictionary = {
	"rock":[Vector2(-42,20),Vector2(-30,-8),Vector2(-8,-30),Vector2(23,-21),Vector2(40,20)],
	"wreck":[Vector2(-60,4),Vector2(50,4),Vector2(34,28),Vector2(-40,28)],
	"chest":[Vector2(-28,20),Vector2(-28,-12),Vector2(-20,-24),Vector2(20,-24),Vector2(28,-12),Vector2(28,20)]
}

static func outline(kind: String, center: Vector2, scale_value: float, rotation: float) -> PackedVector2Array:
	var points: PackedVector2Array = PackedVector2Array()
	for local in OUTLINES.get(kind,[]):
		points.append(center+Vector2(local).rotated(rotation)*scale_value)
	return points

# Static collision envelopes of the five rendered coral stems. The render
# animation is cosmetic; open water between stems is traversable.
static func coral_obstacles(center: Vector2,scale_value: float,rotation: float) -> Array[PackedVector2Array]:
	var result: Array[PackedVector2Array] = []
	for i in range(5):
		var a: Vector2 = Vector2(float(i-2)*10.0,12.0)
		var b: Vector2 = Vector2(float(i-2)*16.0,-35.0-float(i%3)*9.0)
		var side: Vector2 = (b-a).orthogonal().normalized()*2.5
		var poly: PackedVector2Array = PackedVector2Array()
		for corner in [a+side,b+side,b-side,a-side]:
			poly.append(center+Vector2(corner).rotated(rotation)*scale_value)
		result.append(poly)
	return result

static func number(value: Variant) -> bool:
	return (value is int or value is float) and is_finite(float(value))

static func authored(scene: Dictionary) -> Dictionary:
	if not scene.has("microhabitat"):
		return {"substrates":{},"shelters":{}}
	var raw: Variant = scene.microhabitat
	if scene.get("schemaVersion")!=2 or not raw is Dictionary or raw.size()!=3 or not number(raw.get("version")) or raw.get("version")!=1 or not raw.get("substrates") is Array or not raw.get("shelters") is Array or raw.substrates.size()>24 or raw.shelters.size()>32:
		return {}
	var substrates: Dictionary = {}
	var shelters: Dictionary = {}
	var candidates: Dictionary = {}
	for d in scene.get("decorations",[]):
		if d is Dictionary and d.get("kind") in ["cave","shell","weed","anemone","coral"]:
			candidates[str(d.get("id",""))]=true
	for row in raw.substrates:
		if not row is Dictionary or row.size()!=2 or not number(row.get("region")) or not row.get("kind") in ["sand","sediment","reef","rock"]:
			return {}
		var region: float = float(row.region)
		if region!=floorf(region) or region<0.0 or region>=24.0 or substrates.has(int(region)):
			return {}
		substrates[int(region)]=row.kind
	for row in raw.shelters:
		if not row is Dictionary or row.size()!=3 or not row.get("id") is String or not candidates.has(row.id) or shelters.has(row.id) or not number(row.get("entrance")) or not number(row.get("slots")):
			return {}
		var entrance: float = float(row.entrance)
		var slots: float = float(row.slots)
		if entrance<1.0 or entrance>45.0 or slots!=floorf(slots) or slots<1.0 or slots>8.0:
			return {}
		shelters[row.id]={"entrance":entrance,"slots":int(slots)}
	return {"substrates":substrates,"shelters":shelters}

static func geometry(scene: Dictionary) -> Dictionary:
	var raw: Variant = scene.get("decorations", [])
	if not raw is Array or raw.size() > MAX_FEATURES or not scene.get("id") is String:
		return {}
	var metadata: Dictionary = authored(scene)
	if metadata.is_empty():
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
		if x < 0.0 or x > 1.0 or y < 0.0 or y > 1.0 or radius < 0.0 or radius > 180.0:
			return {}
		var center: Vector2 = Vector2(x * 1280.0, y * 720.0)
		var scale_raw: Variant = d.get("scale",1.0)
		var rotation_raw: Variant = d.get("rotation",0.0)
		if not number(scale_raw) or not number(rotation_raw) or float(scale_raw)<0.2 or float(scale_raw)>3.0 or absf(float(rotation_raw))>180.0:
			return {}
		var scale_value: float = float(scale_raw)
		var rotation: float = deg_to_rad(float(rotation_raw))
		var footprint: float = float(FOOTPRINT[kind])*scale_value
		var shelter_radius: float = radius if radius>0.0 else footprint
		var custom: Dictionary = metadata.shelters.get(id,{})
		var obstacles: Array[PackedVector2Array] = []
		if kind=="coral":
			obstacles=coral_obstacles(center,scale_value,rotation)
		elif OUTLINES.has(kind):
			obstacles.append(outline(kind,center,scale_value,rotation))
		seen[id] = true
		rows.append({"id":id,"kind":kind,"material":MATERIALS[kind],"center":center,"radius":shelter_radius,"footprint":footprint,"outline":outline(kind,center,scale_value,rotation),"region":Regions.cell(center),"opaque":not obstacles.is_empty(),"obstacles":obstacles,"shelter":kind in ["cave","shell","weed","anemone","coral"],"entrance":minf(shelter_radius*0.25,float(custom.get("entrance",shelter_radius*0.25))),"slots":mini(clampi(floori(shelter_radius/20.0),1,8),int(custom.get("slots",8)))})
	return {"version":1,"sceneId":scene.id,"evidence":MODEL,"features":rows,"substrates":metadata.substrates}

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

static func blocked(layout: Dictionary, start: Vector2, finish: Vector2, body_radius: float=0.0) -> bool:
	if layout.is_empty() or not in_world(start) or not in_world(finish) or not is_finite(body_radius) or body_radius<0.0:
		return true
	for row in layout.features:
		if not bool(row.opaque):
			continue
		# Broad phase uses conservative outline bounds, then exact segment tests.
		var center: Vector2 = row.center
		var near: Vector2 = Geometry2D.get_closest_point_to_segment(center,start,finish) if start!=finish else start
		if near.distance_to(center)>float(row.footprint)+body_radius+8.0:
			continue
		for polygon in row.get("obstacles",[row.outline]):
			var poly: PackedVector2Array = polygon
			if Geometry2D.is_point_in_polygon(start,poly) or Geometry2D.is_point_in_polygon(finish,poly):
				return true
			for i in range(poly.size()):
				var a: Vector2 = poly[i]
				var b: Vector2 = poly[(i+1)%poly.size()]
				if start!=finish and Geometry2D.segment_intersects_segment(start,finish,a,b)!=null:
					return true
				# Minimum distance between two disjoint 2D segments occurs at an endpoint.
				if start.distance_to(Geometry2D.get_closest_point_to_segment(start,a,b))<=body_radius or finish.distance_to(Geometry2D.get_closest_point_to_segment(finish,a,b))<=body_radius:
					return true
				if start!=finish and (a.distance_to(Geometry2D.get_closest_point_to_segment(a,start,finish))<=body_radius or b.distance_to(Geometry2D.get_closest_point_to_segment(b,start,finish))<=body_radius):
					return true
	return false

static func reachable(layout: Dictionary, start: Vector2, finish: Vector2, radius: float) -> bool:
	if blocked(layout,start,finish,radius):
		return false
	var a: int = Regions.cell(start)
	var b: int = Regions.cell(finish)
	return a==b or adjacent(a,b)

# Bounded two-segment detour for one obstruction. Validate the entire route.
static func detour(layout: Dictionary,start: Vector2,finish: Vector2,radius: float) -> Dictionary:
	if not in_world(start) or not in_world(finish) or not is_finite(radius) or radius<0.0:
		return {}
	if not blocked(layout,start,finish,radius):
		return {"position":finish,"length":start.distance_to(finish)}
	var best: Dictionary = {}
	var distance: float = INF
	var checked: int = 0
	for row in layout.get("features",[]):
		if not bool(row.opaque):
			continue
		var center: Vector2 = row.center
		var near: Vector2 = Geometry2D.get_closest_point_to_segment(center,start,finish) if start!=finish else start
		if near.distance_to(center)>float(row.footprint)+radius:
			continue
		var extent: float = float(row.footprint)+radius+8.0
		for direction in [Vector2.UP,Vector2.DOWN,Vector2.LEFT,Vector2.RIGHT,Vector2(-1,-1).normalized(),Vector2(1,-1).normalized(),Vector2(-1,1).normalized(),Vector2(1,1).normalized()]:
			if checked>=16:
				return best
			checked+=1
			var waypoint: Vector2 = center+Vector2(direction)*extent
			if blocked(layout,start,waypoint,radius) or blocked(layout,waypoint,finish,radius):
				continue
			var length: float = start.distance_to(waypoint)+waypoint.distance_to(finish)
			if length<distance:
				distance=length
				best={"position":waypoint,"length":length}
	return best

# A* over the entire finite logical world, with exact segment validation.
# Resolution is a model approximation: narrow passages below grid spacing
# may be conservatively rejected. No unchecked diagonal or wrap crossing.
static func route(layout: Dictionary,start: Vector2,finish: Vector2,radius: float) -> Dictionary:
	if blocked(layout,start,start,radius) or blocked(layout,finish,finish,radius):
		return {}
	if not blocked(layout,start,finish,radius):
		return {"position":finish,"waypoints":[finish],"length":start.distance_to(finish)}
	const STEP: float = 32.0
	const WIDTH: int = 80
	const HEIGHT: int = 22
	const LIMIT: int = WIDTH*HEIGHT
	var origin: Vector2 = Regions.ORIGIN+Vector2(16,16)
	var opening: Vector2i = Vector2i((start-origin)/STEP)
	var goal_cell: Vector2i = Vector2i((finish-origin)/STEP)
	var frontier: Array[Vector2i] = []
	var cost: Dictionary = {}
	var parent: Dictionary = {}
	var closed: Dictionary = {}
	for dy in range(-1,2):
		for dx in range(-1,2):
			var cell: Vector2i = opening+Vector2i(dx,dy)
			if cell.x<0 or cell.x>=WIDTH or cell.y<0 or cell.y>=HEIGHT:
				continue
			var p: Vector2 = origin+Vector2(cell)*STEP
			if blocked(layout,start,p,radius):
				continue
			frontier.append(cell)
			cost[cell]=start.distance_to(p)
			parent[cell]=Vector2i(-1,-1)
	var expanded: int = 0
	while not frontier.is_empty() and expanded<LIMIT:
		var best_index: int = 0
		var best_score: float = INF
		for i in range(frontier.size()):
			var candidate: Vector2i = frontier[i]
			var score: float = float(cost[candidate])+(origin+Vector2(candidate)*STEP).distance_to(finish)
			if score<best_score:
				best_score=score
				best_index=i
		var cell: Vector2i = frontier[best_index]
		frontier.remove_at(best_index)
		closed[cell]=true
		expanded+=1
		var p: Vector2 = origin+Vector2(cell)*STEP
		if absi(cell.x-goal_cell.x)<=1 and absi(cell.y-goal_cell.y)<=1 and not blocked(layout,p,finish,radius):
			var points: Array[Vector2] = [finish]
			var cursor: Vector2i = cell
			while cursor!=Vector2i(-1,-1):
				points.push_front(origin+Vector2(cursor)*STEP)
				cursor=parent[cursor]
			# String-pull the first reachable waypoint; every shortcut is checked.
			var first: Vector2 = points[0]
			for waypoint in points:
				if blocked(layout,start,waypoint,radius):
					break
				first=waypoint
			return {"position":first,"waypoints":points,"length":float(cost[cell])+p.distance_to(finish),"expanded":expanded}
		for direction in [Vector2i(1,0),Vector2i(-1,0),Vector2i(0,1),Vector2i(0,-1)]:
			var neighbor: Vector2i = cell+Vector2i(direction)
			if neighbor.x<0 or neighbor.x>=WIDTH or neighbor.y<0 or neighbor.y>=HEIGHT or closed.has(neighbor):
				continue
			var target: Vector2 = origin+Vector2(neighbor)*STEP
			var next_cost: float = float(cost[cell])+STEP
			if next_cost>=float(cost.get(neighbor,INF)) or blocked(layout,p,target,radius):
				continue
			cost[neighbor]=next_cost
			parent[neighbor]=cell
			if not frontier.has(neighbor):
				frontier.append(neighbor)
	return {}

static func local_cover(layout: Dictionary,p: Vector2,bed_cover: float) -> float:
	var uncovered: float = 1.0-clampf(bed_cover,0.0,1.0)
	for row in layout.features:
		if row.kind not in ["weed","coral","anemone"]:
			continue
		var center: Vector2 = row.center
		var fraction: float = clampf(1.0-center.distance_to(p)/maxf(1.0,float(row.footprint)),0.0,1.0)
		uncovered *= 1.0-fraction*0.6
	return 1.0-uncovered

# Choose a genuinely open core point instead of the solid coral centre.
static func shelter_point(layout:Dictionary,row:Dictionary,p:Vector2,body_radius:float,reach:float) -> Dictionary:
	if not bool(row.shelter) or body_radius>float(row.entrance):
		return {}
	var center:Vector2=row.center
	var core:float=float(row.radius)*0.5
	var candidates:Array[Vector2]=[center]
	for dx in [-0.4,-0.2,0.0,0.2,0.4]:
		for dy in [-0.4,-0.2,0.0,0.2,0.4]:
			candidates.append(center+Vector2(dx,dy)*float(row.radius))
	var best:Dictionary={}
	var distance:float=INF
	for point in candidates:
		var d:float=p.distance_to(point)
		if point.distance_to(center)>core or d>reach or d>=distance or blocked(layout,p,point,body_radius):
			continue
		distance=d
		best={"position":point,"distance":d}
	return best

static func shelter_candidates(layout: Dictionary, p: Vector2, body_radius: float, reach: float) -> Array[String]:
	var result: Array[String] = []
	if layout.is_empty() or not in_world(p) or not is_finite(body_radius) or body_radius < 0.0 or not is_finite(reach) or reach < 0.0:
		return result
	for row in layout.features:
		var center:Vector2=row.center
		if p.distance_to(center)<=reach+float(row.radius)*0.5 and not shelter_point(layout,row,p,body_radius,reach).is_empty():
			result.append(str(row.id))
	return result

static func sample(sim, layout: Dictionary, p: Vector2, bed_cells: Variant=null) -> Dictionary:
	if sim == null or layout.is_empty() or not in_world(p):
		return {}
	var eco = sim.ecology
	var habitat = eco.habitat
	var depth: float = habitat.depth(p.y)
	var light: float = habitat.light_at(p.y,float(eco.light))
	var oxygen: float = habitat.oxygen_at(p.y,float(eco.oxygen))
	var temperature: float = habitat.temperature_at(p.y,float(eco.temperature))
	var salinity: float = habitat.salinity_at(p.y,float(eco.salinity))
	var nutrients: float = habitat.column.concentration_at_position(depth,p.x,float(eco.nutrients))
	var bed_cover: float = habitat.bed.cover(p)
	var flow: Vector2 = sim.current
	var clock: float = habitat.clock
	if not flow.is_finite() or not is_finite(clock):
		return {}
	for v in [depth,light,oxygen,temperature,salinity,nutrients,bed_cover]:
		if not number(v):
			return {}
	var cover: float = local_cover(layout,p,bed_cover)
	var cell_key: String = str(habitat.bed.index_at(p))
	var cells: Dictionary = habitat.bed.cells if bed_cells==null else bed_cells
	var bed_row: Dictionary = cells.get(cell_key,{}) if p.y>=500.0 else {}
	var substrate: String = "water"
	if p.y>=habitat.BOTTOM_Y-40.0:
		substrate = str(layout.get("substrates",{}).get(Regions.cell(p),"seabed_unspecified"))
		if float(bed_row.get("sediment",0.0))>0.0:
			substrate = "sediment"
		if float(bed_row.get("reef",0.0))>float(bed_row.get("sediment",0.0)):
			substrate = "reef"
	# Bounded local flow proxy; canonical movement current remains authoritative.
	var local_flow: Vector2 = flow
	for row in layout.features:
		if not bool(row.opaque):
			continue
		var center: Vector2 = row.center
		var offset: Vector2 = p-center
		var influence: float = clampf(1.0-offset.length()/maxf(1.0,float(row.footprint)*2.0),0.0,1.0)
		if influence>0.0 and offset.length_squared()>0.000001:
			var normal: Vector2 = offset.normalized()
			local_flow -= normal*local_flow.dot(normal)*influence
	var turbidity: float = clampf(1.0+maxf(0.0,nutrients-12.0)*0.005+float(bed_row.get("sediment",0.0))*0.02,1.0,2.0)
	# Canonical regional light already includes daylight/event effects.
	# This sample never applies another ecology multiplier or transfers mass.
	return {"version":1,"evidence":MODEL,"region":Regions.cell(p),"depthMeters":depth,"layer":habitat.layer_at(p.y),"temperatureC":temperature,"salinityPSU":salinity,"oxygenIndex":oxygen,"lightIndex":light,"nutrientIndex":nutrients,"turbidityProxy":turbidity,"current":local_flow,"canonicalCurrent":flow,"coverIndex":cover,"clock":clock,"event":str(habitat.event),"substrate":substrate,"sedimentIndex":float(bed_row.get("sediment",0.0)),"resourceOwner":"existing_world"}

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
