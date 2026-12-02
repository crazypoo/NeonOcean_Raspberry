extends RefCounted
## Development default-on microhabitat decisions; native transactions remain authoritative.
const Micro = preload("res://core/microhabitat_v1.gd")
const Objects=preload("res://core/cognition_objects.gd")
var objects=Objects.new()
const Sense = preload("res://core/micro_perception.gd")
const Decisions = preload("res://core/micro_decisions.gd")
const Regions = preload("res://core/region_index.gd")
const Behavior = preload("res://core/ocean_behavior.gd")
const Life = preload("res://core/life_engine.gd")
const MAX_FIELD_SAMPLES: int = 96
const PAIR_BUDGET: int = 6400
var enabled: bool = false
var layout: Dictionary = {}
var _scene_key: String = ""
var _epoch: int = 0
var _field: Dictionary = {}
var _bed_cells: Dictionary = {}
var _sense = Sense.new()
var _pair_remaining: int = PAIR_BUDGET
var _tick: int = 0
var _occupancy: Dictionary = {}
var _occupants: Dictionary = {}
var _reservations: Dictionary = {}
var _reservation_deadline: Dictionary = {}
var _routes: Dictionary = {}
var _route_count: int = 0
var _valid_frame: bool = false
var _background: Color = Color("#02070c")
var _seed: int = 0
var _goal_count: int = 0
var _detour_count: int = 0
var collision_backend: String = "inactive"
var _field_spacing: float = 80.0
var transport_receipt: Dictionary = {}

func clear() -> void:
	enabled=false
	layout={}
	objects.clear()
	_scene_key=""
	_epoch+=1
	_field.clear()
	_bed_cells.clear()
	_occupancy.clear()
	_occupants.clear()
	_reservations.clear()
	_reservation_deadline.clear()
	_routes.clear()
	_valid_frame=false
	transport_receipt.clear()
	_sense=Sense.new()

func configure(scenes) -> void:
	# Scene refresh runs at the existing simulation ownership boundary.
	# Default on for development; explicit 0 remains a diagnostic control.
	if OS.get_environment("NEONOCEAN_MICRO")=="0" or OS.get_environment("NEONOCEAN_MICRO_REFERENCE")=="0":
		if enabled:
			clear()
		return
	var key: String = JSON.stringify(scenes.active)
	if key==_scene_key and enabled:
		return
	var next_layout: Dictionary = Micro.geometry(scenes.active)
	clear()
	if next_layout.is_empty():
		return
	layout=next_layout
	objects.configure(layout)
	_scene_key=key
	_background=Color(str(scenes.active.get("visual",{}).get("background","#02070c")))
	enabled=true

static func radius(c: Dictionary) -> float:
	return clampf(float(c.spec.get("scale",1.0))*8.0,1.0,48.0)

func begin_tick(sim) -> void:
	_valid_frame=false
	if not enabled:
		return
	_tick=int(sim.decision_tick)
	objects.begin_tick(sim.creatures,_tick,sim.life.mode!="view" and sim.ecology.environment_enabled and sim.cognition.enabled())
	_seed=int(sim.rng.seed)
	_pair_remaining=PAIR_BUDGET
	_goal_count=0
	_detour_count=0
	_route_count=0
	# Previous fixed-step CPU cost determines read resolution only.
	_field_spacing=160.0 if int(sim.tick_us)>28000 else 80.0
	collision_backend="native" if sim.native_motion.active() else "reference"
	_field.clear()
	_bed_cells=sim.ecology.habitat.bed.cells
	_occupancy.clear()
	_occupants.clear()
	var living:Dictionary={}
	var rows: Array[Dictionary] = []
	for c in sim.creatures:
		var p: Vector2 = c.pos
		if not Micro.in_world(p) or float(c.health)<=0.0:
			continue
		var color: Color = Life.color_for(c)
		rows.append({"uuid":str(c.uuid),"pos":p,"vel":c.vel,"color":color})
		living[str(c.uuid)]=true
		var site: String = shelter_at(p)
		if not site.is_empty():
			_occupants[str(c.uuid)]=site
			_occupancy[site]=int(_occupancy.get(site,0))+1
	for uid in _reservations.keys():
		if not living.has(uid) or int(_reservation_deadline.get(uid,-1))<_tick or _occupants.get(uid,"")==_reservations[uid]:
			release_reservation(str(uid))
	for uid in _routes.keys():
		if not living.has(uid) or int(_routes[uid].expires)<_tick:
			_routes.erase(uid)
	var clock: float = sim.elapsed
	_valid_frame=_sense.begin(_epoch,clock,rows,layout)
	if not _valid_frame:
		return
	# Deterministic bounded signal production on the existing fixed-step clock.
	# Movement disturbance is observed separately; chemical/acoustic are proxies.
	if _tick%30==0 and not rows.is_empty():
		for i in range(mini(16,rows.size())):
			var row: Dictionary = rows[(floori(float(_tick)/30.0)+i)%rows.size()]
			var velocity: Vector2 = row.vel
			if velocity.length()>4.0:
				_sense.emit_perception_signal(str(row.uuid),"acoustic",clampf(velocity.length()/40.0,0.1,1.0))
				_sense.emit_perception_signal(str(row.uuid),"chemical",0.25)

func field(sim,p: Vector2) -> Dictionary:
	if not Micro.in_world(p):
		return {}
	# Spatial LOD affects read sampling only. Never steps or redistributes mass.
	# Fine samples near the visible aquarium, coarse samples in hidden margins.
	var spacing: float = _field_spacing if p.x>=0.0 and p.x<=1280.0 else 160.0
	var key: Vector3i = Vector3i(floori(p.x/spacing),floori(p.y/spacing),int(spacing))
	if _field.has(key):
		return _field[key]
	if _field.size()>=MAX_FIELD_SAMPLES:
		return {}
	var center: Vector2 = Vector2((float(key.x)+0.5)*spacing,(float(key.y)+0.5)*spacing)
	center.x=clampf(center.x,-639.0,1919.0)
	center.y=clampf(center.y,1.0,719.0)
	var value: Dictionary = Micro.sample(sim,layout,center,_bed_cells)
	if not value.is_empty():
		value["sampleSpacing"]=spacing
		_field[key]=value
	return value

func scene_epoch() -> int:
	return _epoch

func frame_current(sim) -> bool:
	return enabled and _valid_frame and _tick==int(sim.decision_tick)

# Negative confidence means unavailable, not a positive observation.
# Preserve the existing pair budget and legacy opt-out semantics.
func visual_confidence(sim,observer:Dictionary,target:Dictionary) -> float:
	if not enabled:
		return 1.0
	if not frame_current(sim) or _pair_remaining<=0:
		return -1.0
	_pair_remaining-=1
	var p: Vector2 = observer.pos
	var sample: Dictionary = field(sim,p)
	if sample.is_empty():
		return -1.0
	var heading: Vector2 = observer.vel
	if heading.length_squared()<0.01:
		heading=Vector2(float(observer.get("dir",1.0)),0.0)
	if heading.length_squared()<0.01:
		heading=Vector2.RIGHT
	var result: Dictionary = _sense.query(str(observer.uuid),observer.spec,heading,float(sample.lightIndex),float(sample.turbidityProxy),_background,sample.current,_seed)
	for observation in result.get("observations",[]):
		if observation.uuid==target.uuid and observation.kind=="visual":
			# Recheck current geometry, not stale cached visibility.
			if Micro.blocked(layout,p,target.pos) or p.distance_to(target.pos)>float(Sense.profile(observer.spec).visualRange):
				return -1.0
			var confidence:float=float(observation.get("confidence",-1.0))
			return confidence if is_finite(confidence) and confidence>=0.0 and confidence<=1.0 else -1.0
	return -1.0

func can_detect(sim,observer:Dictionary,target:Dictionary) -> bool:
	return visual_confidence(sim,observer,target)>=0.0

func allow_pursuit(sim,c: Dictionary,live: Dictionary) -> bool:
	if not enabled:
		return true
	var target: Dictionary = live.get(sim.ecology.hunt_targets.get(c.uuid,""),{})
	return not target.is_empty() and can_detect(sim,c,target)

# The runtime is the single writer of transient shelter admission. Rebuild
# actual membership from canonical positions each tick, including old saves.
func shelter_at(p: Vector2) -> String:
	for feature in layout.get("features",[]):
		var center: Vector2 = feature.center
		if bool(feature.shelter) and p.distance_to(center)<=float(feature.radius)*0.5:
			return str(feature.id)
	return ""

func shelter_available(site: String,uid: String,body: float) -> bool:
	if site.is_empty() or str(_occupants.get(uid,""))==site:
		return true
	for feature in layout.get("features",[]):
		if str(feature.id)!=site:
			continue
		var used: int = int(_occupancy.get(site,0))
		for other in _reservations:
			if other!=uid and _reservations[other]==site and _occupants.get(other,"")!=site:
				used+=1
		return body<=float(feature.entrance) and used<int(feature.slots)
	return false

func reserve_shelter(site:String,uid:String,body:float) -> bool:
	if uid.is_empty() or site.is_empty() or not is_finite(body) or body<0.0 or not shelter_available(site,uid,body):
		return false
	if _occupants.get(uid,"")==site:
		release_reservation(uid)
		return true
	_reservations[uid]=site
	_reservation_deadline[uid]=_tick+180
	return true

func release_reservation(uid:String) -> void:
	_reservations.erase(uid)
	_reservation_deadline.erase(uid)

func publish_motion(c: Dictionary,p: Vector2) -> void:
	if not _valid_frame:
		return
	var uid: String = str(c.uuid)
	var old_site: String = str(_occupants.get(uid,""))
	var new_site: String = shelter_at(p)
	if old_site!=new_site:
		if not old_site.is_empty():
			_occupancy[old_site]=maxi(0,int(_occupancy.get(old_site,0))-1)
		_occupants.erase(uid)
		if not new_site.is_empty():
			_occupants[uid]=new_site
			_occupancy[new_site]=int(_occupancy.get(new_site,0))+1
	if new_site==str(_reservations.get(uid,"")):
		release_reservation(uid)

func allow_motion(a: Vector2,b: Vector2,c: Dictionary) -> bool:
	if not enabled:
		return true
	var size: float = radius(c)
	if not shelter_available(shelter_at(b),str(c.uuid),size):
		return false
	if not Micro.blocked(layout,a,b,size):
		return true
	# Legacy creatures may start inside decorative geometry; permit exit only.
	return Micro.blocked(layout,a,a,size) and not Micro.blocked(layout,b,b,size)

func allow_contact(predator: Dictionary,prey: Dictionary,reach: float) -> bool:
	return not enabled or Decisions.contact_possible(layout,predator.pos,prey.pos,reach,0.0)

func goal(sim,c: Dictionary,index: int,tick: int) -> Dictionary:
	if not _valid_frame:
		return {}
	var p: Vector2 = c.pos
	var size: float = radius(c)
	var uid_key:String=str(c.uuid)
	if _routes.has(uid_key):
		var record:Dictionary=_routes[uid_key]
		var waypoints:Array=record.waypoints
		while not waypoints.is_empty() and p.distance_to(Vector2(waypoints[0]))<=6.0:
			waypoints.pop_front()
		if not waypoints.is_empty() and not Micro.blocked(layout,p,waypoints[0],size):
			return {"position":waypoints[0],"kind":"route"}
		_routes.erase(uid_key)
	if (index+tick)%15!=0 or _goal_count>=16:
		return {}
	_goal_count+=1
	var shape: String = str(c.spec.shape)
	if float(c.get("stress",0.0))>70.0 and Behavior.BENTHIC.has(shape):
		var available_counts: Dictionary = _occupancy.duplicate()
		for uid in _reservations:
			var reserved_site: String = str(_reservations[uid])
			if uid!=str(c.uuid) and _occupants.get(uid,"")!=reserved_site:
				available_counts[reserved_site]=int(available_counts.get(reserved_site,0))+1
		var id: String = Decisions.shelter(layout,p,size,120.0,available_counts)
		for feature in layout.features:
			if feature.id==id:
				var entry:Dictionary=Micro.shelter_point(layout,feature,p,size,120.0)
				if not entry.is_empty() and reserve_shelter(id,uid_key,size):
					return {"position":entry.position,"kind":"shelter"}
	if not Behavior.BENTHIC.has(shape) and not Behavior.MIGRATORY.has(shape):
		return {}
	var options: Array[Dictionary] = []
	for offset in [Vector2(-50,0),Vector2(50,0),Vector2(0,40),Vector2(0,-40)]:
		var target: Vector2 = p+offset
		var sample: Dictionary = field(sim,target)
		if sample.is_empty():
			continue
		var quality: float = clampf(float(sample.oxygenIndex)/100.0,0.0,1.0)
		options.append({"position":target,"quality":quality,"resource":0.0,"substrate":sample.substrate})
	# Compatible uneaten pellets only; no nutrient/mineral indices as food.
	if float(c.get("satiety",100.0))<55.0 and not sim.foods.is_empty():
		var diet: Array = c.spec.get("food",[])
		var food_options: Array[Dictionary] = []
		for i in range(mini(32,sim.foods.size())):
			var food: Dictionary = sim.foods[(i+tick)%sim.foods.size()]
			if bool(food.get("used",false)) or not diet.has(food.kind):
				continue
			var fp: Vector2 = food.pos
			if p.distance_to(fp)>120.0 or Micro.blocked(layout,p,fp,size):
				continue
			food_options.append({"position":fp,"quality":0.5,"resource":1.0})
		var selected: Dictionary = Decisions.choose(layout,p,size,food_options,"forage")
		if not selected.is_empty():
			selected["kind"]="forage"
			return selected
	var selected_goal: Dictionary = Decisions.choose(layout,p,size,options,"benthic" if Behavior.BENTHIC.has(shape) else "migration","sediment")
	if not selected_goal.is_empty():
		selected_goal["kind"]="local_benthic" if Behavior.BENTHIC.has(shape) else "local_migration"
		return selected_goal
	if _detour_count>=4:
		return {}
	_detour_count+=1
	for option in options:
		var route: Dictionary = Micro.detour(layout,p,option.position,size)
		if not route.is_empty():
			route["kind"]="detour"
			return route
	# One full-grid search per fixed tick, after cheaper direct/local choices.
	if _route_count<1 and not options.is_empty():
		_route_count+=1
		var full_route:Dictionary=Micro.route(layout,p,options[0].position,size)
		if not full_route.is_empty() and _routes.size()<16:
			var path:Array=full_route.waypoints.duplicate()
			# Start at the first verified shortcut, then retain the remaining path.
			var first_index:int=path.find(full_route.position)
			if first_index>0:
				path=path.slice(first_index)
			_routes[uid_key]={"waypoints":path,"expires":tick+180}
			full_route["kind"]="route"
			return full_route
	return {}

func movement_current(sim,p: Vector2,canonical: Vector2) -> Vector2:
	if not enabled:
		return canonical
	var sample: Dictionary = field(sim,p)
	return sample.current if not sample.is_empty() else canonical

func stats() -> Dictionary:
	return {"transport":transport_receipt.duplicate(true),"collisionBackend":collision_backend,"fieldSpacing":_field_spacing,"enabled":enabled,"frameValid":_valid_frame,"fields":_field.size(),"fieldLimit":MAX_FIELD_SAMPLES,"pairChecks":PAIR_BUDGET-_pair_remaining,"goals":_goal_count,"routeSearches":_route_count,"shelterOccupancy":_occupancy.duplicate(),"reservations":_reservations.size(),"routes":_routes.size(),"perception":_sense.stats()}
