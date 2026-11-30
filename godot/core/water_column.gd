extends RefCounted
## Partition the existing dissolved nutrient index; no additional mass pool.
var rows:Array[Dictionary]=[]
func clear() -> void:
	rows.clear()
func configure(bands:Array,nutrients:float) -> void:
	rows.clear()
	var span:=0.0
	for band in bands:
		span+=float(band.maxDepth)-float(band.minDepth)
	for band in bands:
		var fraction:float=(float(band.maxDepth)-float(band.minDepth))/maxf(1.0,span)
		rows.append({"id":band.id,"minDepth":band.minDepth,"maxDepth":band.maxDepth,"fraction":fraction,"nutrients":nutrients*fraction})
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
	for i in range(rows.size()-1):
		var a:Dictionary=rows[i]
		var b:Dictionary=rows[i+1]
		var flux:float=(float(a.nutrients)/float(a.fraction)-float(b.nutrients)/float(b.fraction))*minf(float(a.fraction),float(b.fraction))*clampf(rate,0.0,0.1)
		flux=clampf(flux,-float(b.nutrients),float(a.nutrients))
		a.nutrients=float(a.nutrients)-flux
		b.nutrients=float(b.nutrients)+flux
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
