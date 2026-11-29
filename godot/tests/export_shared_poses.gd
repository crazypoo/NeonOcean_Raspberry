extends SceneTree
## Export the real renderer's twelve normalized poses, not a second drawing implementation.
const Geometry=preload("res://render/creature_geometry.gd")
const Cache=preload("res://render/creature_cache.gd")
func _initialize() -> void:
	var args:=OS.get_cmdline_user_args()
	if args.size()!=2:
		push_error("usage: -- GROUP OUTPUT")
		quit(1)
		return
	var group:=int(args[0])
	var shapes:Array=Cache.SHAPES+Geometry.REGIONAL_SHAPES
	shapes.sort()
	var g=Geometry.new()
	var legacy: Dictionary=JSON.parse_string(FileAccess.get_file_as_string("res://data/creature_poses_v1.json"))
	var result:Dictionary={}
	for i in range(shapes.size()):
		if i%6!=group:
			continue
		var shape:String=shapes[i]
		var frames:Array=[]
		for frame in range(12):
			var legacy_frames:Array=legacy.shapes.get(shape,[])
			var sample:Array=legacy_frames[frame] if legacy_frames.size()==12 else []
			if not sample.is_empty():
				frames.append(sample)
				continue
			var angle:=float(frame)*TAU/12.0
			var t:=angle/2.0 if shape in ["squid","jelly","anemone"] else (angle/3.0 if shape=="octopus" else (angle/1.2 if shape=="seaweed" else angle/8.0))
			var wave:=sin(angle)*5.0
			var strokes:Array=g.generate(shape,t,wave,Color.WHITE,-1)
			var encoded:Array=[]
			for stroke in strokes:
				var points:Array=[]
				for point in stroke.points:
					points.append([snappedf(point.x,0.001),snappedf(point.y,0.001)])
				encoded.append({"layer":"body" if stroke.color==Color.WHITE else "stripe","width":stroke.width,"points":points})
			if encoded.is_empty():
				push_error("empty geometry "+shape)
				quit(1)
				return
			frames.append(encoded)
		result[shape]=frames
	var file:=FileAccess.open(args[1],FileAccess.WRITE)
	if file==null:
		quit(1)
		return
	file.store_string(JSON.stringify(result))
	file.close()
	print("shared pose export: PASS")
	quit()
