extends SceneTree
const Cache=preload("res://render/creature_cache.gd")
const Geometry=preload("res://render/creature_geometry.gd")
func _initialize() -> void:
	var g=Geometry.new()
	var cache=Cache.new()
	for shape in Cache.SHAPES:
		var strokes: Array[Dictionary]=g.generate(shape,0.5,3.0)
		if strokes.is_empty():
			push_error("missing geometry "+shape)
			quit(1)
			return
		for stroke in strokes:
			for p in stroke.points:
				if not p.is_finite() or absf(p.x)>=104 or absf(p.y)>=104:
					push_error("sprite exceeds atlas bounds "+shape)
					quit(1)
					return
		var image:=Image.new()
		if image.load_svg_from_string(cache.svg_for(strokes,2,false))!=OK or image.is_empty():
			push_error("SVG rasterization "+shape)
			quit(1)
			return
		if image.get_used_rect().size==Vector2i.ZERO:
			push_error("empty pixels "+shape)
			quit(1)
			return
	var root:=Node2D.new()
	get_root().add_child(root)
	root.scale=Vector2(0.5,0.5)
	if root.to_local(Vector2(600,25)).distance_to(Vector2(1200,50))>0.01:
		push_error("logical input transform")
		quit(1)
		return
	root.queue_free()
	print("all 23 cached creature geometries: PASS")
	quit()
