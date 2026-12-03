extends RefCounted
## Two independently reconciled pools, not a complete biological mass balance.
## All values are simulation units. Opening stocks are rebased on legacy restore.
const KEYS=["stockOpening","stockAdded","stockRemoved","detritusOpening","detritusAdded","detritusScavenged","detritusMineralized","detritusOverflow","gutOverflow","foodConsumed","foodExpired"]
var values:Dictionary={}
func reset(stock:float,detritus:float=0.0) -> void:
	values={}
	for k in KEYS:
		values[k]=0.0
	values.stockOpening=stock
	values.detritusOpening=detritus
func add(key:String,n:float) -> void:
	if values.has(key) and is_finite(n) and n>=0.0:
		values[key]=float(values[key])+n
func snapshot() -> Dictionary:
	return values.duplicate(true)
func restore(data:Variant,stock:float,detritus:float) -> bool:
	if not is_finite(stock) or not is_finite(detritus) or stock<0.0 or detritus<0.0:
		return false
	if data==null:
		reset(stock,detritus)
		return true
	if not data is Dictionary or data.size()!=KEYS.size()+(1 if data.has("detritusExported") else 0):
		return false
	for k in KEYS:
		var n:Variant=data.get(k)
		if not (n is int or n is float) or not is_finite(float(n)) or float(n)<0.0:
			return false
	var exported:Variant=data.get("detritusExported",0.0)
	if not (exported is int or exported is float) or not is_finite(float(exported)) or float(exported)<0.0:
		return false
	var s:float=float(data.stockOpening)+float(data.stockAdded)-float(data.stockRemoved)
	var w:float=float(data.detritusOpening)+float(data.detritusAdded)-float(data.detritusScavenged)-float(data.detritusMineralized)-float(data.detritusOverflow)-float(exported)
	if absf(s-stock)>maxf(0.001,absf(float(data.stockAdded))*0.00000001) or absf(w-detritus)>maxf(0.001,absf(float(data.detritusAdded))*0.00000001):
		return false
	values=data.duplicate(true)
	return true
func totals(stock:float,detritus:float) -> Dictionary:
	var out:=snapshot()
	out.stockCurrent=stock
	out.detritusCurrent=detritus
	out.stockResidual=stock-(float(values.stockOpening)+float(values.stockAdded)-float(values.stockRemoved))
	out.detritusResidual=detritus-(float(values.detritusOpening)+float(values.detritusAdded)-float(values.detritusScavenged)-float(values.detritusMineralized)-float(values.detritusOverflow)-float(values.get("detritusExported",0.0)))
	return out
