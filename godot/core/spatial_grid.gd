extends RefCounted
## Frame snapshot grid; never indexes mutable positions during decisions.
const CELL := 192.0
var buckets: Dictionary = {}
var query_cache: Dictionary={}
func cell(p: Vector2) -> Vector2i:
	return Vector2i(floori(p.x / CELL), floori(p.y / CELL))
func rebuild(positions: Array[Vector2]) -> void:
	buckets.clear()
	query_cache.clear()
	for i in range(positions.size()):
		var key := cell(positions[i])
		if not buckets.has(key):
			buckets[key] = []
		buckets[key].append(i)
func nearby(p: Vector2, radius: float) -> Array[int]:
	return region(cell(p-Vector2.ONE*radius),cell(p+Vector2.ONE*radius))

# Main thread only; returned arrays are immutable until rebuild.
func cached_nearby(p: Vector2,radius: float) -> Array[int]:
	var low:=cell(p-Vector2.ONE*radius)
	var high:=cell(p+Vector2.ONE*radius)
	var key:=Vector4i(low.x,low.y,high.x,high.y)
	if not query_cache.has(key):
		query_cache[key]=region(low,high)
	return query_cache[key]

func region(low: Vector2i,high: Vector2i) -> Array[int]:
	var result: Array[int]=[]
	for y in range(low.y, high.y + 1):
		for x in range(low.x, high.x + 1):
			var key:=Vector2i(x,y)
			if buckets.has(key):
				result.append_array(buckets[key])
	return result
