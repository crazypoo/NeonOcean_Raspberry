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

# Render/observation query over the same immutable position snapshot. Each
# resident belongs to exactly one bucket; a ghost halo never creates a row.
# It returns stable dense indices, not biological admission or update rights.
func observation_indices(positions:Array[Vector2],window:Rect2,halo:float=0.0) -> Array[int]:
	var result:Array[int]=[]
	if not window.position.is_finite() or not window.size.is_finite() or window.size.x<=0.0 or window.size.y<=0.0 or not is_finite(halo) or halo<0.0:
		return result
	var expanded:=window.grow(halo)
	# Avoid iterating billions of empty cells for large observation windows.
	var low:=cell(expanded.position)
	var high:=cell(expanded.end)
	for key in buckets:
		if key.x<low.x or key.x>high.x or key.y<low.y or key.y>high.y:
			continue
		for index in buckets[key]:
			if index>=0 and index<positions.size() and expanded.has_point(positions[index]):
				result.append(index)
	result.sort()
	return result
