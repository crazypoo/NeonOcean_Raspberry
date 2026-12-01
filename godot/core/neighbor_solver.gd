extends RefCounted
## Read-only tick snapshot. Parallel workers write disjoint slots of a fixed-size Array.
## No node, RNG, lifecycle, ecology, persistence or BLE access on worker threads.
var positions: Array[Vector2]
var velocities: Array[Vector2]
var shapes: Array[String]
var species_ids: Array[String]
var diets: Array
var species_diets:bool=false
var threat_rows:Array=[]
var predators: Array[bool]
var hungry: Array[bool]
var schooling: Array[bool]
var escape: Array[bool]
var eligible: Array[bool]
var grid
var results: Array[Vector3]=[]
var candidates: Array=[]
var worker_us:=0
var parallel:=false
var selected: Array[bool]=[]
# Optional per-resident cached-steering cadence, shared by all backends.
var cadence:Array[int]=[]
var selection_override:Array[bool]=[]

func chooses(tick:int,index:int,interval:int,force:bool) -> bool:
	if selection_override.size()==positions.size():
		return force or selection_override[index]
	var stride:int=cadence[index] if cadence.size()==positions.size() else interval
	return force or (tick+index)%maxi(1,stride)==0
var evaluated:=0
var native_flags:=PackedInt32Array()
var exact_offsets:=PackedInt32Array()
var exact_entries:=PackedInt32Array()

func solve(tick: int=0,interval: int=1,force: bool=true) -> void:
	force=force or results.size()!=positions.size()
	results.resize(positions.size())
	selected.resize(positions.size())
	evaluated=0
	var started:=Time.get_ticks_usec()
	candidates.resize(positions.size())
	for index in range(positions.size()):
		selected[index]=chooses(tick,index,interval,force)
		if selected[index]:
			evaluated+=1
			candidates[index]=grid.cached_nearby(positions[index],165.0) if eligible[index] else []
	if parallel and positions.size()>=32:
		var task:=WorkerThreadPool.add_group_task(solve_one,positions.size(),4,false,"NeonOcean neighbor steering")
		WorkerThreadPool.wait_for_group_task_completion(task)
	else:
		for index in range(positions.size()):
			solve_one(index)
	worker_us=Time.get_ticks_usec()-started

func solve_one(index: int) -> void:
	if not selected[index]:
		return
	if not eligible[index]:
		results[index]=Vector3.ZERO
		return
	var p: Vector2=positions[index]
	var v: Vector2=velocities[index]
	var shape: String=shapes[index]
	var species: String=species_ids[index]
	var school: bool=schooling[index]
	var can_escape: bool=escape[index]
	var desired:=Vector2.ZERO
	var fleeing:=false
	var near_count:=0
	var center:=Vector2.ZERO
	var alignment:=Vector2.ZERO
	var repel:=Vector2.ZERO
	for j in candidates[index]:
		if j==index:
			continue
		var offset: Vector2=positions[j]-p
		var distance_sq: float=offset.length_squared()
		if distance_sq>=27225.0:
			continue
		var same_species: bool=species_ids[j]==species
		if can_escape and not same_species and predators[j] and hungry[j] and (threat_rows[j].has(index) if species_diets else diets[j].has(shape)) and distance_sq>0.0001:
			var distance: float=sqrt(distance_sq)
			desired-=offset*((165.0-distance)*1.8/distance)
			fleeing=true
		if not school or not same_species or distance_sq>=13225.0:
			continue
		near_count+=1
		center+=positions[j]
		alignment+=velocities[j]
		if distance_sq<1444.0 and distance_sq>0.0001:
			var distance: float=sqrt(distance_sq)
			repel-=offset*((38.0-distance)/distance)
	if near_count>0:
		desired+=(center/near_count-p)*0.6+(alignment/near_count-v)*0.7+repel*2.0
	results[index]=Vector3(desired.x,desired.y,1.0 if fleeing else 0.0)

# Native scan uses the same predicates as the grid path, in stable index order.
# It returns old steering for unselected cohorts and does not touch world state.
func solve_native(kernel,p: PackedVector2Array,v: PackedVector2Array,codes: PackedInt32Array,species: PackedInt32Array,masks: PackedInt32Array,tick: int,interval: int,force: bool) -> bool:
	var started:=Time.get_ticks_usec()
	force=force or results.size()!=p.size()
	results.resize(p.size())
	native_flags.resize(p.size())
	evaluated=0
	for i in range(p.size()):
		var choose: bool=chooses(tick,i,interval,force)
		if choose:
			evaluated+=1
		native_flags[i]=int(predators[i])|int(hungry[i])<<1|int(schooling[i])<<2|int(escape[i])<<3|int(eligible[i])<<4|int(choose)<<5
	var result: PackedVector3Array=kernel.neighbor_batch(p,v,codes,species,masks,native_flags,PackedVector3Array(results))
	if result.size()!=p.size():
		grid.rebuild(positions)
		solve(tick,interval,force)
		return false
	for i in range(result.size()):
		results[i]=result[i]
	worker_us=Time.get_ticks_usec()-started
	return true


# Preserve script grid candidate order and the exact directed encounter mask.
# All biology/permissions are decided before crossing the native boundary.
func solve_native_exact(kernel,p: PackedVector2Array,v: PackedVector2Array,codes: PackedInt32Array,species: PackedInt32Array,tick: int,interval: int,force: bool) -> bool:
	var started:=Time.get_ticks_usec()
	force=force or results.size()!=p.size()
	results.resize(p.size())
	native_flags.resize(p.size())
	exact_offsets.resize(p.size()+1)
	exact_entries.clear()
	evaluated=0
	for i in range(p.size()):
		var choose: bool=chooses(tick,i,interval,force)
		native_flags[i]=int(predators[i])|int(hungry[i])<<1|int(schooling[i])<<2|int(escape[i])<<3|int(eligible[i])<<4|int(choose)<<5
		exact_offsets[i]=exact_entries.size()
		if choose:
			evaluated+=1
			if eligible[i]:
				for j in grid.cached_nearby(positions[i],165.0):
					exact_entries.append((j<<1)|int(threat_rows[j].has(i)))
	exact_offsets[p.size()]=exact_entries.size()
	var result: PackedVector3Array=kernel.neighbor_exact_batch(p,v,codes,species,native_flags,PackedVector3Array(results),exact_offsets,exact_entries)
	if result.size()!=p.size():
		solve(tick,interval,force)
		return false
	for i in range(result.size()):
		if not result[i].is_finite():
			solve(tick,interval,true)
			return false
	for i in range(result.size()):
		results[i]=result[i]
	worker_us=Time.get_ticks_usec()-started
	return true
