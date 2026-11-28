extends RefCounted
## Fixed-step state, independent of rendering. All coordinates are logical pixels.
signal ocean_event(event: Dictionary)
const Life = preload("res://core/life_engine.gd")
var life = Life.new()
const Ecology = preload("res://core/ecosystem_engine.gd")
var ecology = Ecology.new()
const Grid = preload("res://core/spatial_grid.gd")
const Behavior = preload("res://core/ocean_behavior.gd")
var grid = Grid.new()
var food_grid=Grid.new()
var tick_us: int=0
var movement_us: int=0
var ecology_us: int=0
var life_us: int=0
var positions: Array[Vector2]=[]
var velocities: Array[Vector2]=[]
var food_positions: Array[Vector2]=[]
var live: Dictionary={}
var shape_diets: Array=[]
var shapes: Array[String]=[]
var species_ids: Array[String]=[]
var predators: Array[bool]=[]
var hungry: Array[bool]=[]
const SIZE := Vector2(1280, 720)
const STEP := 1.0 / 30.0
const MAX_FOOD := 180
const FOOD_TYPES := ["flake", "meat", "krill", "shrimp", "plankton"]
var creatures: Array[Dictionary] = []
var foods: Array[Dictionary] = []
var rng := RandomNumberGenerator.new()
var elapsed: float = 0.0
var consumed: int = 0
var next_id: int = 1
var current := Vector2.ZERO

func setup(seed_value: int = 42) -> bool:
	rng.seed = seed_value
	life.reset(seed_value)
	ecology.reset()
	creatures.clear()
	installed_specs.clear()
	foods.clear()
	elapsed = 0.0
	consumed = 0
	next_id = 1
	current=Vector2.ZERO
	var raw = JSON.parse_string(FileAccess.get_file_as_string("res://data/species.json"))
	if not raw is Array:
		return false
	for spec in raw:
		_spawn_species(spec)
	return true

const MAX_VISIBLE_CREATURES := 100
var installed_specs: Dictionary = {}

func _spawn_species(spec: Dictionary) -> void:
	var count: int = mini(int(spec.count), life.available(self))
	for i in range(count):
		var pos := Vector2(rng.randf_range(100, SIZE.x - 100), rng.randf_range(float(spec.min_y), float(spec.max_y)))
		var dir := -1.0 if rng.randf() < 0.5 else 1.0
		_spawn_individual(spec,pos,dir)

func _spawn_individual(spec: Dictionary, pos: Vector2, dir: float, parents: Array = [], genome: Dictionary = {}, generation: int = 0) -> Dictionary:
	var c := {"id": next_id, "spec": spec, "pos": pos, "vel": Vector2.ZERO if Behavior.ANCHORED.has(spec.shape) else Vector2(dir * float(spec.speed), 0), "dir": dir, "phase": rng.randf_range(0, TAU), "satiety": 65.0, "last_expression": -10.0, "offscreen_dt": 0.0, "last_action": -100.0, "action": "cruise"}
	next_id += 1
	life.register(c,parents,genome,generation)
	creatures.append(c)
	return c

func spawn_child(spec: Dictionary, origin: Vector2, parents: Array, genome: Dictionary, generation: int) -> Dictionary:
	# Brood slot is reserved before conception; still enforce absolute limits.
	if creatures.size()>=MAX_VISIBLE_CREATURES or life.lineage.size()>=Life.MAX_LINEAGE:
		return {}
	var current: Dictionary = installed_specs.get(spec.id,spec)
	var bounds: Vector2 = Behavior.bounds(current.shape)
	var pos := Vector2(clampf(origin.x+rng.randf_range(-18,18),bounds.x,bounds.y),clampf(origin.y+rng.randf_range(-8,8),float(current.min_y),float(current.max_y)))
	return _spawn_individual(current,pos,1.0,parents,genome,generation)


func apply_installed_species(specs: Dictionary) -> void:
	# Existing individuals retain IDs and state on version change or deactivation.
	# Deactivation removes the catalog entry, not the already living individuals.
	for sid in specs:
		var spec: Dictionary = specs[sid]
		var found := false
		for c in creatures:
			if c.spec.id == sid:
				c.spec = spec
				found = true
		if not found and not installed_specs.has(sid):
			_spawn_species(spec)
	installed_specs = specs.duplicate(true)

func visible_count() -> int:
	var result := 0
	for c in creatures:
		if Behavior.visible(c.pos):
			result += 1
	return result

func drop_food(x: float, count: int = 8, kind: String = "flake") -> int:
	if not FOOD_TYPES.has(kind) or not is_finite(x):
		return 0
	var accepted := clampi(count, 0, MAX_FOOD - foods.size())
	for i in range(accepted):
		foods.append({"pos": Vector2(clampf(x + rng.randf_range(-25, 25), 8, SIZE.x - 8), 12), "kind": kind, "age": 0.0, "speed": rng.randf_range(25, 44), "used": false})
	return accepted

func tick(dt: float = STEP) -> void:
	var started:=Time.get_ticks_usec()
	elapsed += dt
	for food in foods:
		food.age += dt
		var fp: Vector2 = food.pos
		fp.y = minf(SIZE.y - 26, fp.y + maxf(5.0,float(food.speed)+current.y) * dt)
		fp.x = clampf(fp.x + (sin(elapsed + fp.y * 0.012) * 5.0 + current.x) * dt, 8, SIZE.x - 8)
		food.pos = fp
	food_positions.clear()
	for food in foods:
		food_positions.append(food.pos)
	food_grid.rebuild(food_positions)
	# Snapshot positions before decisions to avoid update-order bias in schooling.
	positions.clear()
	velocities.clear()
	live.clear()
	shapes.clear()
	species_ids.clear()
	shape_diets.clear()
	predators.clear()
	hungry.clear()
	var hunting: bool=life.mode!="view" and ecology.predation_enabled
	for c in creatures:
		positions.append(c.pos)
		velocities.append(c.vel)
		live[c.uuid] = c
		var shape: String=c.spec.shape
		shapes.append(shape)
		species_ids.append(c.spec.id)
		var diet: Array=Ecology.DIET.get(shape,[])
		shape_diets.append(diet)
		predators.append(not diet.is_empty() and not Ecology.FILTER_FEEDERS.has(shape) and not Behavior.ANCHORED.has(shape))
		hungry.append(float(c.satiety)<80.0)
	grid.rebuild(positions)
	for index in range(creatures.size()):
		var c: Dictionary = creatures[index]
		var p: Vector2 = positions[index]
		var v: Vector2 = velocities[index]
		var spec: Dictionary = c.spec
		var speed: float = float(spec.speed)
		var shape: String = shapes[index]
		var school: bool=bool(spec.get("school",false))
		var can_escape: bool=hunting and not Ecology.PRODUCERS.has(shape)
		var anchored: bool = Behavior.ANCHORED.has(shape)
		var migratory: bool = Behavior.MIGRATORY.has(shape)
		var local_dt: float = dt
		var offscreen: bool = not Behavior.visible(p, 250.0)
		if offscreen:
			c.offscreen_dt += dt
			if float(c.offscreen_dt) < 0.19:
				continue
			local_dt = float(c.offscreen_dt)
			c.offscreen_dt = 0.0
		else:
			local_dt += float(c.offscreen_dt)
			c.offscreen_dt = 0.0
		var desired: Vector2 = Behavior.desired(c, elapsed)
		c.action = "cruise"
		if anchored:
			c.action = "anchored"
		var fleeing := false
		if not offscreen and not anchored and (school or can_escape):
			var near_count := 0
			var center := Vector2.ZERO
			var alignment := Vector2.ZERO
			var repel := Vector2.ZERO
			for j in grid.nearby(p, 165.0):
				if j == index:
					continue
				var offset: Vector2 = positions[j] - p
				var distance_sq: float=offset.length_squared()
				if distance_sq>=27225.0:
					continue
				var same_species: bool=species_ids[j]==species_ids[index]
				if can_escape and not same_species and predators[j] and hungry[j] and shape_diets[j].has(shape) and distance_sq>0.0001:
					var distance: float=sqrt(distance_sq)
					desired -= offset * ((165.0-distance)*1.8/distance)
					fleeing=true
				if not school or not same_species or distance_sq>=13225.0:
					continue
				near_count+=1
				center+=positions[j]
				alignment+=velocities[j]
				if distance_sq<1444.0 and distance_sq>0.0001:
					var distance: float=sqrt(distance_sq)
					repel-=offset*((38.0-distance)/distance)
			if near_count > 0:
				desired += (center / near_count - p) * 0.6 + (alignment / near_count - v) * 0.7 + repel * 2.0
		if fleeing:
			c.action = "escape"
			if shape == "squid" and elapsed - float(c.last_action) > 6.0:
				c.last_action = elapsed
				ocean_event.emit({"type":"creature.escape.ink", "id":c.id, "position":p, "text":"*ink*"})
		# Food-web pursuit: use cooperative target if planned, otherwise local snapshot.
		# Feeding, surface visits and escape retain priority.
		if hunting and not shape_diets[index].is_empty() and not offscreen and not anchored and not fleeing and float(c.satiety)<80.0 and float(c.energy)>=20.0 and c.stage!="juvenile" and not ecology.hunt_cooldown.has(c.uuid):
			var goal: Dictionary = ecology.steering(c,live)
			if goal.get("action","")=="pursuit":
				desired=(Vector2(goal.pos)-p).normalized()*speed*1.3
				c.action="pursuit"
			else:
				var closest := 180.0*180.0
				for j in grid.nearby(p,180.0):
					if j==index or species_ids[j]==species_ids[index] or not shape_diets[index].has(shapes[j]):
						continue
					var dist: float = p.distance_squared_to(positions[j])
					if dist<closest:
						closest=dist
						desired=(positions[j]-p).normalized()*speed*1.3
						c.action="pursuit"
		# Periodic surface visit (visual, not respiratory physiology).
		if Behavior.BREATHERS.has(shape) and fposmod(elapsed + float(c.phase) * 4.0, 28.0) < 6.0:
			desired.y = -speed
			c.action = "surface"
			if not offscreen and p.y <= float(spec.min_y) + 12.0 and elapsed - float(c.last_action) > 20.0:
				c.last_action = elapsed
				ocean_event.emit({"type":"creature.surface", "id":c.id, "position":p, "text":"puff"})
		# Retreat has priority over foraging/courtship, but not immediate escape or surfacing.
		if life.mode!="view" and not anchored and not offscreen and not fleeing and c.action!="surface" and ecology.territory_enabled and ecology.territory.retreats.has(c.uuid):
			var retreat_goal: Dictionary = ecology.territory.goal(c)
			desired=(Vector2(retreat_goal.pos)-p).limit_length(speed*1.2)
			c.action="retreat"
		var target: Dictionary = {}
		var best := 260.0 * 260.0
		if not foods.is_empty() and not spec.food.is_empty() and not offscreen and not fleeing and c.action not in ["surface","retreat"] and float(c.satiety) < 95.0:
			var candidates: Array[int]=food_grid.nearby(p,260.0)
			candidates.sort() # Preserve original tie-breaking and consumption order.
			for food_index in candidates:
				var food: Dictionary=foods[food_index]
				if food.used or not spec.food.has(food.kind):
					continue
				var distance_sq: float = p.distance_squared_to(food.pos)
				if distance_sq < best:
					best = distance_sq
					target = food
		if not target.is_empty():
			var fp: Vector2 = target.pos
			if not anchored:
				desired = (fp - p).normalized() * speed * 1.25
				c.action = "feed"
			if p.distance_to(fp) < 24.0 * maxf(0.6, float(spec.scale)):
				target.used = true
				consumed += 1
				if life.mode!="view":
					ecology.add_waste(p,0.12)
				c.satiety = minf(100.0, float(c.satiety) + 7.0)
				if elapsed - float(c.last_expression) > 1.5:
					c.last_expression = elapsed
					ocean_event.emit({"type":"creature.feeding.success", "id":c.id, "position":p, "text":"gulp" if rng.randf() < 0.5 else "*chomp*"})
		if life.mode != "view" and life.breeding_enabled and not anchored and not offscreen and c.action == "cruise" and not str(c.partner_uuid).is_empty():
			var mate: Dictionary=live.get(c.partner_uuid,{})
			if not mate.is_empty():
				desired = (Vector2(mate.pos)-p).normalized()*speed*0.7
				c.action = "courtship"
		if life.mode!="view" and not anchored and not offscreen and c.action=="cruise":
			var local_goal: Dictionary = ecology.steering(c,live)
			if local_goal.get("action","") in ["territory","retreat","scavenge","guard"]:
				var offset: Vector2 = Vector2(local_goal.pos)-p
				desired=offset.limit_length(speed)
				c.action=local_goal.action
		if c.action in ["cruise","anchored","courtship","territory","scavenge","guard"]:
			desired *= Life.motion_factor(c)
		# Habitat bands are logical world coordinates. Migrants wrap only beyond both hidden margins.
		var low: float = float(spec.min_y)
		var high: float = float(spec.max_y)
		if not migratory and not anchored:
			if p.x < 95.0:
				desired.x = maxf(desired.x, speed)
			elif p.x > SIZE.x - 95.0:
				desired.x = minf(desired.x, -speed)
		if p.y < low:
			desired.y += (low - p.y) * 2.0
		elif p.y > high:
			desired.y -= (p.y - high) * 2.0
		if not anchored:
			desired += current
		if anchored:
			desired = Vector2.ZERO
			v = Vector2.ZERO
		v = v.lerp(desired.limit_length(speed * (1.8 if fleeing else 1.3)), minf(1.0, local_dt * 2.5))
		p += v * local_dt
		var bounds: Vector2 = Behavior.bounds(shape)
		if migratory:
			p.x = wrapf(p.x, bounds.x, bounds.y)
		else:
			p.x = clampf(p.x, bounds.x, bounds.y)
		p.y = clampf(p.y, low, high)
		c.pos = p
		c.vel = v
		if absf(v.x) > 3.0:
			c.dir = signf(v.x)
	if life.mode!="view":
		for food in foods:
			if not food.used and float(food.age)>=35.0:
				ecology.add_waste(food.pos,1.0)
	foods = foods.filter(func(f: Dictionary) -> bool: return not f.used and float(f.age) < 35.0)
	var moved:=Time.get_ticks_usec()
	ecology.tick(self,dt)
	var ecological:=Time.get_ticks_usec()
	life.tick(self,dt)
	var finished:=Time.get_ticks_usec()
	movement_us=moved-started
	ecology_us=ecological-moved
	life_us=finished-ecological
	tick_us=finished-started
