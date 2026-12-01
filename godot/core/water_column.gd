extends RefCounted
## Partition the existing dissolved nutrient index; no additional mass pool.
var rows:Array[Dictionary]=[]
var native_kernel=null
var native_total:float=0.0
func clear() -> void:
	rows.clear()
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
	sync_native(nutrients)

func sync_native(nutrients:float) -> void:
	native_total=nutrients
	if native_kernel==null:
		return
	var packed:=PackedFloat64Array()
	for row in rows:
		packed.append(float(row.nutrients))
		packed.append(float(row.fraction))
	if not native_kernel.water_sync(nutrients,packed):
		native_kernel=null

func apply_native_transfer(receipt:PackedFloat64Array) -> void:
	native_total=receipt[1]
	for i in range(rows.size()):
		rows[i].nutrients=receipt[i+2]
func configure(bands:Array,nutrients:float) -> void:
	rows.clear()
	var span:=0.0
	for band in bands:
		span+=float(band.maxDepth)-float(band.minDepth)
	for band in bands:
		var fraction:float=(float(band.maxDepth)-float(band.minDepth))/maxf(1.0,span)
		rows.append({"id":band.id,"minDepth":band.minDepth,"maxDepth":band.maxDepth,"fraction":fraction,"nutrients":nutrients*fraction})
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
func mix(rate:float=0.025) -> void:
	if native_kernel!=null:
		var result:PackedFloat64Array=native_kernel.water_mix(rate)
		if result.size()==rows.size():
			for i in range(rows.size()):
				rows[i].nutrients=result[i]
			return
		native_kernel=null
	for i in range(rows.size()-1):
		var a:Dictionary=rows[i]
		var b:Dictionary=rows[i+1]
		var flux:float=(float(a.nutrients)/float(a.fraction)-float(b.nutrients)/float(b.fraction))*minf(float(a.fraction),float(b.fraction))*clampf(rate,0.0,0.1)
		flux=clampf(flux,-float(b.nutrients),float(a.nutrients))
		a.nutrients=float(a.nutrients)-flux
		b.nutrients=float(b.nutrients)+flux
# Experimental vertical advection of the existing canonical dissolved index.
# Simultaneous adjacent fluxes; no new pool, no open-boundary import/export.
# Native-owned columns must use their existing kernel; never mutate the mirror.
func advect(vertical_flow: float, dt: float) -> Dictionary:
	if native_kernel==null:
		return reference_advect(vertical_flow,dt)
	if not native_kernel.has_method("water_advect"):
		return {"ok":false,"reason":"native_upgrade_required"}
	if not is_finite(vertical_flow) or not is_finite(dt) or dt<0.0:
		return {"ok":false,"reason":"invalid_input"}
	var before: float = total()
	var result: PackedFloat64Array = native_kernel.water_advect(vertical_flow,dt)
	if result.size()!=rows.size():
		return {"ok":false,"reason":"native_rejected"}
	for i in range(rows.size()):
		rows[i].nutrients=result[i]
	return {"ok":true,"backend":"native","before":before,"after":total(),"closedBoundary":true}

func reference_advect(vertical_flow: float, dt: float) -> Dictionary:
	if native_kernel!=null or not is_finite(vertical_flow) or not is_finite(dt) or dt<0.0 or rows.size()>3:
		return {"ok":false}
	var amounts: Array[float] = []
	for row in rows:
		var amount: float = float(row.nutrients)
		if not is_finite(amount) or amount<0.0:
			return {"ok":false}
		amounts.append(amount)
	var before: float = total()
	var result: Array[float] = amounts.duplicate()
	var fluxes: Array[float] = []
	var fraction: float = clampf(absf(vertical_flow)*dt/240.0,0.0,0.1)
	for i in range(maxi(0,rows.size()-1)):
		var from_index: int = i if vertical_flow>=0.0 else i+1
		var to_index: int = i+1 if vertical_flow>=0.0 else i
		var flux: float = amounts[from_index]*fraction
		result[from_index]-=flux
		result[to_index]+=flux
		fluxes.append(flux if vertical_flow>=0.0 else -flux)
	var after: float = 0.0
	for amount in result:
		if not is_finite(amount) or amount<0.0:
			return {"ok":false}
		after+=amount
	if absf(after-before)>0.0000001*maxf(1.0,before):
		return {"ok":false}
	for i in range(rows.size()):
		rows[i].nutrients=result[i]
	return {"ok":true,"before":before,"after":after,"fluxes":fluxes,"closedBoundary":true}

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
		rows[i].nutrients=float(v)
	return absf(total()-nutrients)<0.0001
