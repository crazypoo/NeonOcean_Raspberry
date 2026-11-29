extends RefCounted
## Conserved game-unit pools: assimilable reserve, gut waste, dissolved nutrients.
## Living body mass and energy are outside this accounting boundary.
const SCALE:=0.014
const KEYS=["digestOpening","digestIn","digestOut","gutOpening","gutIn","gutOut","mineralOpening","mineralIn","mineralOut","respired","gutExport","mineralExport","removedReserve","bodyInput","totalOpening","externalInput","externalOutput"]
var values:Dictionary={}
func reset(d:float=0.0,g:float=0.0,m:float=12.0/SCALE,stock:float=0.0,waste:float=0.0) -> void:
	values={}
	for k in KEYS:
		values[k]=0.0
	values.digestOpening=d
	values.gutOpening=g
	values.mineralOpening=m
	values.totalOpening=d+g+m+stock+waste
func add(k:String,n:float) -> void:
	if values.has(k) and is_finite(n) and n>=0.0:
		values[k]=float(values[k])+n
static func reserves(creatures:Array) -> Dictionary:
	var d:=0.0
	var g:=0.0
	for c in creatures:
		d+=float(c.get("digest_mass",0.0))
		g+=float(c.get("gut_waste",0.0))
	return {"digest":d,"gut":g}
func restore(raw:Variant,creatures:Array,nutrients:float,stock:float,waste:float) -> bool:
	var r:=reserves(creatures)
	var m:=nutrients/SCALE
	if not is_finite(float(r.digest)) or not is_finite(float(r.gut)) or not is_finite(m) or m<0.0 or m>100.0/SCALE:
		return false
	if raw==null:
		reset(r.digest,r.gut,m,stock,waste)
		return true
	if not raw is Dictionary or raw.size()!=KEYS.size():
		return false
	for k in KEYS:
		var n:Variant=raw.get(k)
		if not (n is int or n is float) or not is_finite(float(n)) or n<0.0:
			return false
	for pair in [["digest",r.digest],["gut",r.gut],["mineral",m]]:
		var key:String=pair[0]
		var actual:float=pair[1]
		var added:float=float(raw[key+"In"])
		var expected:float=float(raw[key+"Opening"])+added-float(raw[key+"Out"])
		if absf(expected-actual)>maxf(0.002,added*0.00000001):
			return false
	var total:float=float(r.digest)+float(r.gut)+m+stock+waste
	var expected_total:float=float(raw.totalOpening)+float(raw.externalInput)-float(raw.externalOutput)
	if not is_finite(total) or absf(total-expected_total)>maxf(0.005,float(raw.externalInput)*0.00000001):
		return false
	values=raw.duplicate(true)
	return true
func snapshot() -> Dictionary:
	return values.duplicate(true)

func summary(creatures:Array,nutrients:float,stock:float,waste:float) -> Dictionary:
	var r:=reserves(creatures)
	var out:=snapshot()
	out.digestCurrent=r.digest
	out.gutCurrent=r.gut
	out.mineralCurrent=nutrients/SCALE
	out.totalCurrent=float(r.digest)+float(r.gut)+float(out.mineralCurrent)+stock+waste
	out.residual=float(out.totalCurrent)-(float(out.totalOpening)+float(out.externalInput)-float(out.externalOutput))
	return out
