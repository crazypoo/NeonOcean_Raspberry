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
const NeighborSolver=preload("res://core/neighbor_solver.gd")
var neighbor_solver=NeighborSolver.new()
var parallel_neighbors:=OS.get_environment("NEONOCEAN_PARALLEL")=="1"
var schooling: Array[bool]=[]
var escape: Array[bool]=[]
var eligible: Array[bool]=[]
# Decision cadence only; motion, contacts and ecology retain fixed 30Hz ticks.
var decision_interval:=clampi(int(OS.get_environment("NEONOCEAN_AI_INTERVAL")) if OS.has_environment("NEONOCEAN_AI_INTERVAL") else 3,1,4)
var decision_tick:=0
var previous_signature: Array=[]
var decision_ids: Array=[]
var food_by_kind: Dictionary={}
var food_kind_grids: Dictionary={}
var pursuit_cache: Dictionary={}
var food_query_us:=0
var pursuit_us:=0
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
	previous_signature.clear()
	decision_ids.clear()
	pursuit_cache.clear()
	decision_tick=0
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
	food_by_kind.clear()
	for i in range(foods.size()):
		var food: Dictionary=foods[i]
		food_positions.append(food.pos)
		var kind: String=food.kind
		if not food_by_kind.has(kind):
			food_by_kind[kind]=[]
		food_by_kind[kind].append(i)
	# Per-food-kind index eliminates wrong-kind scanning under continuous feeding.
	for kind in food_by_kind:
		if not food_kind_grids.has(kind):
			food_kind_grids[kind]=Grid.new()
		var local: Array[Vector2]=[]
		for i in food_by_kind[kind]:
			local.append(food_positions[i])
		food_kind_grids[kind].rebuild(local)
	# Snapshot positions before decisions to avoid update-order bias in schooling.
	positions.clear()
	velocities.clear()
	live.clear()
	shapes.clear()
	species_ids.clear()
	shape_diets.clear()
	predators.clear()
	hungry.clear()
	schooling.clear()
	escape.clear()
	eligible.clear()
	var hunting: bool=life.mode!="view" and ecology.predation_enabled
	var signature: Array=[hunting]
	var ids: Array=[]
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
		var school: bool=bool(c.spec.get("school",false))
		var can_escape: bool=hunting and not Ecology.PRODUCERS.has(shape)
		schooling.append(school)
		escape.append(can_escape)
		eligible.append(Behavior.visible(c.pos,250.0) and not Behavior.ANCHORED.has(shape) and (school or can_escape))
		ids.append(c.uuid)
		signature.append([c.spec.id,shape,school,hungry[-1],eligible[-1]])
	grid.rebuild(positions)
	neighbor_solver.positions=positions
	neighbor_solver.velocities=velocities
	neighbor_solver.shapes=shapes
	neighbor_solver.species_ids=species_ids
	neighbor_solver.diets=shape_diets
	neighbor_solver.predators=predators
	neighbor_solver.hungry=hungry
	neighbor_solver.schooling=schooling
	neighbor_solver.escape=escape
	neighbor_solver.eligible=eligible
	neighbor_solver.grid=grid
	neighbor_solver.parallel=parallel_neighbors
	var invalidated: bool=ids!=decision_ids or signature!=previous_signature
	if invalidated:
		pursuit_cache.clear()
	decision_ids=ids
	previous_signature=signature
	neighbor_solver.solve(decision_tick,decision_interval,invalidated)
	food_query_us=0
	pursuit_us=0
	for index in range(creatures.size()):
		var c: Dictionary = creatures[index]
		var p: Vector2 = positions[index]
		var v: Vector2 = velocities[index]
		var spec: Dictionary = c.spec
		var speed: float = float(spec.speed)
		var shape: String = shapes[index]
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
		var neighbor: Vector3=neighbor_solver.results[index]
		desired+=Vector2(neighbor.x,neighbor.y)
		var fleeing: bool=neighbor.z>0.5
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
				var pursuit_started:=Time.get_ticks_usec()
				var target_index: int=int(pursuit_cache.get(c.uuid,-1))
				if invalidated or (decision_tick+index)%decision_interval==0 or (target_index>=0 and (target_index>=positions.size() or p.distance_squared_to(positions[target_index])>=32400.0)):
					var closest:=32400.0
					target_index=-1
					for j in grid.cached_nearby(p,180.0):
						if j==index or species_ids[j]==species_ids[index] or not shape_diets[index].has(shapes[j]):
							continue
						var dist: float=p.distance_squared_to(positions[j])
						if dist<closest:
							closest=dist
							target_index=j
					pursuit_cache[c.uuid]=target_index
				if target_index>=0:
					desired=(positions[target_index]-p).normalized()*speed*1.3
					c.action="pursuit"
				pursuit_us+=Time.get_ticks_usec()-pursuit_started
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
			var food_started:=Time.get_ticks_usec()
			var best_index:=2147483647
			for kind in spec.food:
				if not food_by_kind.has(kind):
					continue
				var indices: Array=food_by_kind[kind]
				for local_index in food_kind_grids[kind].cached_nearby(p,260.0):
					var food_index: int=indices[local_index]
					var food: Dictionary=foods[food_index]
					if food.used:
						continue
					var distance_sq: float=p.distance_squared_to(food.pos)
					if distance_sq<best or (distance_sq==best and not target.is_empty() and food_index<best_index):
						best=distance_sq
						best_index=food_index
						target=food
			food_query_us+=Time.get_ticks_usec()-food_started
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
	decision_tick+=1
