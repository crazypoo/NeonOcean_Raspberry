extends RefCounted
## Partition the existing dissolved nutrient index; no additional mass pool.
const HORIZONTAL_COLUMNS: int = 8
var rows:Array[Dictionary]=[]
var native_kernel=null
var native_total:float=0.0
# Bounded owner-local transport opportunity, not a second mineral pool.
# Detached restore staging only; after binding, the native checkpoint
# supplies the live read projection. There is no script accumulator.
var _boundary_restore:Dictionary={}
var shared_boundary_budget:Dictionary:
	get:
		if native_kernel!=null and native_kernel.has_method("water_boundary_checkpoint"):
			return boundary_projection(native_kernel.water_boundary_checkpoint())
		return _boundary_restore.duplicate(true)

func boundary_projection(packed:PackedFloat64Array) -> Dictionary:
	if packed.is_empty(): return {}
	var direction:int=int(packed[0])
	if direction==-1 and packed.size()==1:
		return {"version":1,"direction":-1,"rows":[]}
	if direction not in [0,1] or packed.size()!=rows.size()+1 or rows.is_empty():
		return {"version":1,"direction":-1,"rows":[]}
	var bands:Array=[]
	for i in range(rows.size()):
		var row:Dictionary=rows[i]
		bands.append({"id":row.id,"minDepth":row.minDepth,"maxDepth":row.maxDepth,"amount":packed[i+1]})
	return {"version":1,"direction":direction,"rows":bands}

func packed_boundary() -> PackedFloat64Array:
	if native_kernel!=null and native_kernel.has_method("water_boundary_checkpoint"):
		return native_kernel.water_boundary_checkpoint()
	return pack_boundary(_boundary_restore)

static func pack_boundary(value:Dictionary) -> PackedFloat64Array:
	var result:=PackedFloat64Array()
	if value.is_empty(): return result
	result.append(float(value.direction))
	for row in value.rows: result.append(float(row.amount))
	return result
static func uniform_weights() -> Array[float]:
	var weights: Array[float] = []
	for x in range(HORIZONTAL_COLUMNS):
		weights.append(1.0/HORIZONTAL_COLUMNS)
	return weights

func packed_spatial() -> PackedFloat64Array:
	var result: PackedFloat64Array = PackedFloat64Array()
	for row in rows:
		for value in row.get("horizontalWeights",uniform_weights()):
			result.append(float(value))
	return result

func valid_weights(values:Variant) -> bool:
	if not values is Array or values.size()!=HORIZONTAL_COLUMNS:
		return false
	var sum:float=0.0
	for value in values:
		if not (value is int or value is float) or not is_finite(float(value)) or float(value)<0.0 or float(value)>1.0:
			return false
		sum+=float(value)
	return absf(sum-1.0)<=0.00000001

func apply_spatial(values:PackedFloat64Array) -> bool:
	if values.size()!=rows.size()*HORIZONTAL_COLUMNS:
		return false
	var staged:Array[Dictionary]=rows.duplicate(true)
	for i in range(staged.size()):
		var weights:Array[float]=[]
		for x in range(HORIZONTAL_COLUMNS):
			weights.append(values[i*HORIZONTAL_COLUMNS+x])
		if not valid_weights(weights):
			return false
		staged[i].horizontalWeights=weights
	for i in range(rows.size()):
		rows[i].horizontalWeights=staged[i].horizontalWeights
	return true

func clear() -> void:
	rows.clear()
	clear_shared_boundary()
	if native_kernel!=null:
		sync_native(native_total)

func bind_native(motion,nutrients:float) -> void:
	native_kernel=null
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")=="0" or not motion.active():
		return
	var kernel=motion.kernel
	for method in ["water_sync","water_mix","water_transfer"]:
		if not kernel.has_method(method):
			return
	native_kernel=kernel
	sync_native(nutrients,true)

func sync_native(nutrients:float,restore_boundary:bool=false) -> void:
	native_total=nutrients
	if native_kernel==null:
		return
	var packed:=PackedFloat64Array()
	for row in rows:
		packed.append(float(row.nutrients))
		packed.append(float(row.fraction))
	var accepted:bool = native_kernel.water_sync_spatial(nutrients,packed,packed_spatial()) if native_kernel.has_method("water_sync_spatial") else native_kernel.water_sync(nutrients,packed)
	if not accepted:
		native_kernel=null
		_boundary_restore={"version":1,"direction":-1,"rows":[]}
		return
	if native_kernel.has_method("water_boundary_restore"):
		if restore_boundary and not native_kernel.water_boundary_restore(pack_boundary(_boundary_restore)):
			native_kernel.water_boundary_restore(PackedFloat64Array([-1.0]))
		_boundary_restore.clear()
	else:
		# Old ABI cannot own accumulated permits.
		_boundary_restore={"version":1,"direction":-1,"rows":[]} if not rows.is_empty() else {}

func apply_native_transfer(receipt:PackedFloat64Array) -> void:
	native_total=receipt[1]
	for i in range(rows.size()):
		rows[i].nutrients=receipt[i+2]
func configure(bands:Array,nutrients:float) -> void:
	rows.clear()
	clear_shared_boundary()
	var span:=0.0
	for band in bands:
		span+=float(band.maxDepth)-float(band.minDepth)
	for band in bands:
		var fraction:float=(float(band.maxDepth)-float(band.minDepth))/maxf(1.0,span)
		rows.append({"id":band.id,"minDepth":band.minDepth,"maxDepth":band.maxDepth,"fraction":fraction,"nutrients":nutrients*fraction,"horizontalWeights":uniform_weights()})
	sync_native(nutrients)
func total() -> float:
	var n:=0.0
	for row in rows:
		n+=float(row.nutrients)
	return n
func index_at(depth:float) -> int:
	for i in range(rows.size()):
		if depth<float(rows[i].maxDepth) or i==rows.size()-1:
			return i
	return -1
func reconcile(nutrients:float) -> void:
	var old:=total()
	if absf(old-nutrients)>0.0000001:
		for row in rows:
			row.nutrients=nutrients*float(row.nutrients)/old if old>0.0 else nutrients*float(row.fraction)
		sync_native(nutrients)
func deposit(depth:float,amount:float) -> void:
	var i:=index_at(depth)
	if i>=0:
		rows[i].nutrients=float(rows[i].nutrients)+maxf(0.0,amount)
func withdraw(depth:float,amount:float) -> float:
	var i:=index_at(depth)
	if i<0:
		return 0.0
	var accepted:=minf(float(rows[i].nutrients),maxf(0.0,amount))
	rows[i].nutrients=float(rows[i].nutrients)-accepted
	return accepted
func concentration_at(depth:float,fallback:float) -> float:
	var i:=index_at(depth)
	if i<0:
		return fallback
	return clampf(float(rows[i].nutrients)/maxf(0.000001,float(rows[i].fraction)),0.0,100.0)
func concentration_at_position(depth:float,x:float,fallback:float) -> float:
	var layer:int=index_at(depth)
	if layer<0 or not is_finite(x):
		return fallback
	var row:Dictionary=rows[layer]
	var weights:Array=row.get("horizontalWeights",uniform_weights())
	var cell:int=clampi(floori((x+640.0)/320.0),0,HORIZONTAL_COLUMNS-1)
	return clampf(float(row.nutrients)/maxf(0.000001,float(row.fraction))*float(weights[cell])*HORIZONTAL_COLUMNS,0.0,100.0)

func mix(rate:float=0.025) -> void:
	if native_kernel!=null:
		var result:PackedFloat64Array=native_kernel.water_mix(rate)
		if result.size()==rows.size():
			for i in range(rows.size()):
				rows[i].nutrients=result[i]
			if native_kernel.has_method("water_spatial") and not apply_spatial(native_kernel.water_spatial()):
				push_error("native water spatial projection rejected")
			return
		native_kernel=null
	for i in range(rows.size()-1):
		var a:Dictionary=rows[i]
		var b:Dictionary=rows[i+1]
		var flux:float=(float(a.nutrients)/float(a.fraction)-float(b.nutrients)/float(b.fraction))*minf(float(a.fraction),float(b.fraction))*clampf(rate,0.0,0.1)
		flux=clampf(flux,-float(b.nutrients),float(a.nutrients))
		var donor:Dictionary=a if flux>=0.0 else b
		var receiver:Dictionary=b if flux>=0.0 else a
		var moved:float=absf(flux)
		if moved>0.0:
			var weights:Array[float]=[]
			for x in range(HORIZONTAL_COLUMNS):
				weights.append((float(receiver.horizontalWeights[x])*float(receiver.nutrients)+float(donor.horizontalWeights[x])*moved)/(float(receiver.nutrients)+moved))
			receiver.horizontalWeights=weights
		a.nutrients=float(a.nutrients)-flux
		b.nutrients=float(b.nutrients)+flux
# Experimental vertical advection of the existing canonical dissolved index.
# Simultaneous adjacent fluxes; no new pool, no open-boundary import/export.
# Native-owned columns must use their existing kernel; never mutate the mirror.
func advect(vertical_flow:float,dt:float) -> Dictionary:
	return advect_2d(Vector2(0.0,vertical_flow),dt)

func advect_2d(flow:Vector2,dt:float) -> Dictionary:
	if native_kernel==null:
		return reference_advect_2d(flow,dt)
	if not native_kernel.has_method("water_advect_2d") or not native_kernel.has_method("water_spatial"):
		return {"ok":false,"reason":"native_upgrade_required"}
	if not flow.is_finite() or not is_finite(dt) or dt<0.0:
		return {"ok":false,"reason":"invalid_input"}
	var before:float=total()
	var result:PackedFloat64Array=native_kernel.water_advect_2d(flow.x,flow.y,dt)
	if result.size()!=rows.size() or not apply_spatial(native_kernel.water_spatial()):
		return {"ok":false,"reason":"native_rejected"}
	for i in range(rows.size()):
		rows[i].nutrients=result[i]
	return {"ok":true,"backend":"native","before":before,"after":total(),"closedBoundary":true,"axes":"logical_x_depth","columns":HORIZONTAL_COLUMNS}

func clear_shared_boundary() -> void:
	_boundary_restore.clear()
	if native_kernel!=null and native_kernel.has_method("water_boundary_restore"):
		native_kernel.water_boundary_restore(PackedFloat64Array())

func reset_shared_boundary() -> void:
	if native_kernel!=null and native_kernel.has_method("water_boundary_restore"):
		var prior:PackedFloat64Array=native_kernel.water_boundary_checkpoint()
		if prior!=PackedFloat64Array([-1.0]):
			native_kernel.water_boundary_restore(PackedFloat64Array([-1.0]))
		_boundary_restore.clear()
	else:
		_boundary_restore={"version":1,"direction":-1,"rows":[]}

func restore_shared_boundary(raw:Variant) -> bool:
	if raw==null:
		clear_shared_boundary()
		return true
	if not raw is Dictionary or raw.size()!=3 or not raw.has("version") or not raw.has("direction") or not raw.get("rows") is Array:
		return false
	# JSON restores integral values as floating-point Variants. Validate
	# numbers before converting; Array.has on mixed types must not decide
	# whether a valid committed snapshot is restorable.
	var version:Variant=raw.version
	var value:Variant=raw.direction
	if not (version is int or version is float) or float(version)!=1.0:
		return false
	if not (value is int or value is float) or not is_finite(float(value)) or float(value)<-1.0 or float(value)>1.0 or floorf(float(value))!=float(value):
		return false
	var direction:int=int(value)
	if direction==-1:
		if not raw.rows.is_empty(): return false
	else:
		if rows.is_empty() or raw.rows.size()!=rows.size(): return false
		for i in range(rows.size()):
			var row:Variant=raw.rows[i]
			var band:Dictionary=rows[i]
			if not row is Dictionary or row.size()!=4 or row.get("id")!=band.id or row.get("minDepth")!=band.minDepth or row.get("maxDepth")!=band.maxDepth:
				return false
			var amount:Variant=row.get("amount")
			if not (amount is int or amount is float) or not is_finite(float(amount)) or amount<0.0 or amount>10.0:
				return false
	if native_kernel!=null:
		if not native_kernel.has_method("water_boundary_restore"):
			reset_shared_boundary()
			return true
		return native_kernel.water_boundary_restore(pack_boundary(raw))
	_boundary_restore=raw.duplicate(true)
	return true

func advect_shared_boundary(flow:Vector2,dt:float) -> Dictionary:
	if native_kernel==null or not native_kernel.has_method("water_advect_shared") or not native_kernel.has_method("water_boundary_checkpoint"):
		reset_shared_boundary()
		return advect_2d(flow,dt)
	var before:float=total()
	var result:PackedFloat64Array=native_kernel.water_advect_shared(flow.x,flow.y,dt)
	if rows.is_empty() or result.size()!=rows.size() or not apply_spatial(native_kernel.water_spatial()):
		reset_shared_boundary()
		return {"ok":false,"reason":"native_boundary_rejected"}
	for i in range(rows.size()):
		rows[i].nutrients=result[i]
	return {"ok":true,"backend":"native","before":before,"after":total(),"closedBoundary":true,"axes":"logical_x_depth","columns":HORIZONTAL_COLUMNS}

func reference_advect(vertical_flow:float,dt:float) -> Dictionary:
	return reference_advect_2d(Vector2(0.0,vertical_flow),dt)

func reference_advect_2d(flow:Vector2,dt:float) -> Dictionary:
	if native_kernel!=null or not flow.is_finite() or not is_finite(dt) or dt<0.0 or rows.size()>8:
		return {"ok":false}
	var amounts:Array[float]=[]
	var xweights:Array=[]
	var cell_mass:Array=[]
	var fx:float=clampf(absf(flow.x)*dt/320.0,0.0,0.1)
	var fy:float=clampf(absf(flow.y)*dt/240.0,0.0,0.1)
	for row in rows:
		var amount:float=float(row.nutrients)
		var original:Array=row.horizontalWeights
		if not is_finite(amount) or amount<0.0 or not valid_weights(original):
			return {"ok":false}
		amounts.append(amount)
		var weights:Array=original.duplicate()
		for x in range(HORIZONTAL_COLUMNS-1):
			var source:int=x if flow.x>=0.0 else x+1
			var destination:int=x+1 if flow.x>=0.0 else x
			var flux:float=float(original[source])*fx
			weights[source]-=flux
			weights[destination]+=flux
		xweights.append(weights)
		var cells:Array[float]=[]
		for weight in weights:
			cells.append(float(weight)*amount)
		cell_mass.append(cells)
	var next:Array[float]=amounts.duplicate()
	var fluxes:Array[float]=[]
	var before:float=total()
	for i in range(maxi(0,rows.size()-1)):
		var source:int=i if flow.y>=0.0 else i+1
		var destination:int=i+1 if flow.y>=0.0 else i
		var flux:float=amounts[source]*fy
		next[source]-=flux
		next[destination]+=flux
		for x in range(HORIZONTAL_COLUMNS):
			var portion:float=flux*float(xweights[source][x])
			cell_mass[source][x]-=portion
			cell_mass[destination][x]+=portion
		fluxes.append(flux if flow.y>=0.0 else -flux)
	var after:float=0.0
	var next_weights:Array=[]
	for i in range(next.size()):
		if not is_finite(next[i]) or next[i]<0.0:
			return {"ok":false}
		var sum:float=0.0
		for x in range(HORIZONTAL_COLUMNS):
			var part:float=float(cell_mass[i][x])
			if not is_finite(part) or part < -0.0000000001:
				return {"ok":false}
			cell_mass[i][x]=maxf(0.0,part)
			sum+=float(cell_mass[i][x])
		if absf(sum-next[i])>0.00000001*maxf(1.0,next[i]):
			return {"ok":false}
		var weights:Array[float]=uniform_weights()
		if sum>0.0:
			for x in range(HORIZONTAL_COLUMNS):
				weights[x]=float(cell_mass[i][x])/sum
		next_weights.append(weights)
		after+=next[i]
	if absf(after-before)>0.0000001*maxf(1.0,before):
		return {"ok":false}
	for i in range(rows.size()):
		rows[i].nutrients=next[i]
		rows[i].horizontalWeights=next_weights[i]
	return {"ok":true,"before":before,"after":after,"fluxes":fluxes,"closedBoundary":true,"axes":"logical_x_depth","columns":HORIZONTAL_COLUMNS}

func restore(raw:Variant,bands:Array,nutrients:float) -> bool:
	configure(bands,nutrients)
	if raw==null:
		return true
	if not raw is Array or raw.size()!=rows.size():
		return false
	for i in range(rows.size()):
		var row:Variant=raw[i]
		if not row is Dictionary or row.get("id")!=rows[i].id:
			return false
		var v:Variant=row.get("nutrients")
		if not (v is int or v is float) or not is_finite(float(v)) or v<0.0 or v>100.0:
			return false
		var weights:Variant=row.get("horizontalWeights",uniform_weights())
		if not valid_weights(weights):
			return false
		rows[i].nutrients=float(v)
		rows[i].horizontalWeights=weights.duplicate()
	return absf(total()-nutrients)<0.0001
