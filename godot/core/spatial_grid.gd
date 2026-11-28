extends RefCounted
## Frame snapshot grid; never indexes mutable positions during decisions.
const CELL := 192.0
var buckets: Dictionary = {}
func cell(p: Vector2) -> Vector2i:
	return Vector2i(floori(p.x / CELL), floori(p.y / CELL))
func rebuild(positions: Array[Vector2]) -> void:
	buckets.clear()
	for i in range(positions.size()):
		var key := cell(positions[i])
		if not buckets.has(key):
			buckets[key] = []
		buckets[key].append(i)
func nearby(p: Vector2, radius: float) -> Array[int]:
	var result: Array[int] = []
	var low := cell(p - Vector2.ONE * radius)
	var high := cell(p + Vector2.ONE * radius)
	for y in range(low.y, high.y + 1):
		for x in range(low.x, high.x + 1):
			var key:=Vector2i(x,y)
			if buckets.has(key):
				result.append_array(buckets[key])
	return result
