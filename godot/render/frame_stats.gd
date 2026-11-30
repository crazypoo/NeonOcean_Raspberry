extends RefCounted
## Actual graphical process-frame intervals, not GPU execution time.
## Bounded rolling window; no per-frame allocation or sorting.
const LIMIT:=240
const EDGES: Array[float]=[8.33,16.67,25.0,33.33,50.0,100.0,250.0]
var values:=PackedFloat64Array()
var cursor:=0
func _init() -> void:
	values.resize(LIMIT)
func add(ms: float) -> void:
	if not is_finite(ms) or ms<=0.0:
		return
	values[cursor%LIMIT]=ms
	cursor+=1
func summary() -> Dictionary:
	var n:=mini(cursor,LIMIT)
	if n==0:
		return {"samples":0}
	var sorted:=values.slice(0,n)
	sorted.sort()
	var histogram:=PackedInt32Array()
	histogram.resize(EDGES.size()+1)
	for ms in sorted:
		var i:=0
		while i<EDGES.size() and ms>EDGES[i]:
			i+=1
		histogram[i]+=1
	return {"samples":n,"p50Ms":sorted[ceili(n*0.5)-1],"p95Ms":sorted[ceili(n*0.95)-1],"p99Ms":sorted[ceili(n*0.99)-1],"maxMs":sorted[n-1],"upperEdgesMs":EDGES,"counts":Array(histogram)}
