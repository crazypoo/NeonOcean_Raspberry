extends SceneTree
const Cache=preload("res://render/creature_cache.gd")
const Geometry=preload("res://render/creature_geometry.gd")
func _initialize() -> void:
	var g=Geometry.new()
	for shape in Cache.SHAPES+Geometry.REGIONAL_SHAPES:
		for frame in range(12):
			if g.shared_strokes(shape,frame,Color.WHITE).is_empty():
				push_error("missing shared pose "+shape)
				quit(1)
				return
	var catalog:Dictionary=JSON.parse_string(FileAccess.get_file_as_string("res://data/species_visual_v2.json"))
	var definitions:Array=JSON.parse_string(FileAccess.get_file_as_string("res://data/species.json"))
	if catalog.species.size()!=definitions.size():
		push_error("visual catalog coverage")
		quit(1)
		return
	for spec in definitions:
		var item:Dictionary=catalog.species.get(spec.id,{})
		if item.get("shape")!=Geometry.visual_key(spec) or item.get("color")!=spec.color or item.get("scale")!=spec.scale:
			push_error("visual catalog mismatch "+spec.id)
			quit(1)
			return
	var cache=Cache.new()
	for shape in Cache.SHAPES+Geometry.REGIONAL_SHAPES:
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
	cache.frame_stride=2
	for frame in range(Cache.FRAMES):
		if cache.quantize_frame(frame)!=frame-frame%2:
			push_error("low-memory pose quantization")
			quit(1)
			return
	for stride in [3,4]:
		cache.frame_stride=stride
		for frame in range(Cache.FRAMES):
			if cache.quantize_frame(frame)!=frame-frame%stride:
				push_error("pressure pose quantization")
				quit(1)
				return
	cache.frame_stride=1
	for frame in range(Cache.FRAMES):
		if cache.quantize_frame(frame)!=frame:
			push_error("standard pose quantization")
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
	print("base and regional cached creature geometries: PASS")
	quit()
