extends RefCounted
## Shared original vector outlines. Both cached and reference renderers consume them.
var strokes: Array[Dictionary]=[]
# Canonical sampled poses also bundled byte-for-byte in the iOS creator.
var shared: Dictionary={}
func shared_pose(shape:String,frame:int) -> Array:
	if shared.is_empty():
		var parsed=JSON.parse_string(FileAccess.get_file_as_string("res://data/creature_poses_v1.json"))
		if parsed is Dictionary and parsed.get("version")==1:
			shared=parsed.get("shapes",{})
	var frames: Array=shared.get(shape,[])
	return frames[posmod(frame,12)] if frames.size()==12 else []

func shared_strokes(shape:String,frame:int,color:Color,appearance:Dictionary={}) -> Array[Dictionary]:
	var result: Array[Dictionary]=[]
	for item in shared_pose(shape,frame):
		var layer: String=item.layer
		var tint:=color
		if layer=="stripe":
			tint=Color("#F4EDFF")
		elif layer=="fin":
			if appearance.is_empty():
				continue
			tint=Color(str(appearance.get("finColor","#F4EDFF")))
		elif layer in ["stripes","spots"]:
			if appearance.get("pattern")!=layer:
				continue
			tint=Color(str(appearance.get("accent","#F4EDFF")))
		var points:=PackedVector2Array()
		for p in item.points:
			points.append(Vector2(float(p[0]),float(p[1])))
		result.append({"points":points,"color":tint,"width":float(item.width)})
	return result

func path(coords: Array,color: Color,width: float=2.4) -> void:
	var points:=PackedVector2Array()
	for xy in coords:
		points.append(Vector2(float(xy[0]),float(xy[1])))
	glow(points,color,width)
func glow(points: PackedVector2Array,color: Color,width: float=2.4) -> void:
	strokes.append({"points":points,"color":color,"width":width})
func ring(pos: Vector2,radius: float,color: Color,width: float=1.6) -> void:
	var points:=PackedVector2Array()
	for i in range(23):
		points.append(pos+Vector2.from_angle(float(i)*TAU/22.0)*radius)
	glow(points,color,width)
func generate(shape: String,animation_time: float,wave: float,color: Color=Color.WHITE,pose:int=-1) -> Array[Dictionary]:
	if pose>=0:
		var sample:=shared_strokes(shape,pose,color)
		if not sample.is_empty():
			return sample
	strokes=[]
	match shape:
		"fish":
			path([[-34,-12+wave],[-16,0],[-34,12-wave],[-34,-12+wave]],color)
			for i in range(3):
				var x := -6 + i * 12
				path([[x,-14],[x-7,-7],[x-9,0],[x-7,7],[x,14]],color)
			ring(Vector2(27,0),4,color)
			path([[35,-6],[43,0],[35,6]],color)
		"shark":
			path([[-55,0],[-32,-13],[-6,-19],[25,-13],[49,-5],[58,0],[32,10],[-8,18],[-55,5],[-72,22+wave],[-66,0],[-72,-22-wave],[-55,0]],color)
			path([[-18,-17],[-2,-41],[9,-16]],color)
			path([[-4,15],[-24,34],[16,15]],color)
			for i in range(3):
				path([[12+i*5,-7],[12+i*5,6]],color,1.6)
			ring(Vector2(41,-5),2.4,color)
		"humpback":
			path([[-64,-5],[-42,-16],[-16,-28],[22,-23],[55,-16],[72,-5],[77,3],[65,14],[32,23],[-12,23],[-42,13],[-64,6],[-87,19+wave],[-76,0],[-87,-19-wave],[-64,-5]],color)
			path([[-28,-20],[-23,-34],[-12,-25]],color)
			path([[10,18],[-6,43],[-42,67],[-54,60],[-27,27],[-13,17]],color)
			for i in range(4):
				ring(Vector2(44.0+float(i)*7.0,-13.0+float(i%2)*5.0),2.0,color,1.4)
			path([[18,10],[36,14],[65,7]],color,1.5)
			ring(Vector2(58,-5),2.5,color)
		"pilot":
			path([[-50,-3],[-25,-17],[3,-25],[34,-24],[53,-15],[62,0],[53,14],[25,20],[-14,19],[-50,8],[-70,21+wave],[-62,3],[-70,-14-wave],[-50,-3]],color)
			path([[-16,-20],[-9,-36],[12,-27],[18,-23]],color)
			path([[8,17],[-18,43],[-28,35],[-13,18]],color)
			ring(Vector2(45,-6),2.2,color)
		"sperm":
			path([[-67,-5],[-41,-16],[-13,-24],[14,-29],[66,-29],[82,-17],[82,5],[71,15],[25,24],[-20,19],[-44,12],[-67,5],[-90,20+wave],[-79,0],[-90,-20-wave],[-67,-5]],color)
			path([[-43,-16],[-32,-25],[-21,-21]],color)
			path([[-1,18],[-19,37],[-34,29],[-22,17]],color)
			path([[25,17],[60,17],[74,11]],color,1.7)
			ring(Vector2(24,-5),2.5,color)
		"whale", "orca":
			path([[-64,-5],[-40,-19],[-7,-25],[37,-23],[66,-15],[77,0],[65,15],[36,23],[-9,24],[-39,17],[-64,6],[-83,18+wave],[-76,0],[-83,-18-wave],[-64,-5]],color)
			path([[-13,20],[-32,36],[-44,26],[-32,17]],color)
			path([[24,9],[43,15],[65,8]],color,1.7)
			if shape == "orca":
				path([[-12,-24],[-3,-49],[8,-38],[13,-24]],color)
				path([[29,-10],[39,-15],[51,-10],[39,-5],[29,-10]],color)
			ring(Vector2(62,-7),2.5,color)
		"dolphin":
			path([[-48,4],[-28,-13],[-4,-23],[20,-19],[39,-8],[60,-2],[60,5],[34,7],[18,19],[-17,21],[-48,12],[-65,23+wave],[-58,6],[-65,-9-wave],[-48,4]],color)
			path([[-12,-21],[-11,-39],[7,-33],[4,-21]],color)
			path([[4,17],[-18,36],[-21,24],[-12,15]],color)
			ring(Vector2(32,-7),2.5,color)
		"seal":
			path([[-48,9],[-23,-9],[13,-13],[19,-28],[34,-34],[49,-25],[48,-10],[53,-2],[37,9],[31,22],[-8,27],[-48,17],[-62,29+wave],[-57,14],[-62,0],[-48,9]],color)
			path([[3,14],[-18,37],[-25,28],[-11,16]],color)
			path([[45,-10],[59,-14]],color,1.4)
			path([[45,-6],[59,-1]],color,1.4)
			ring(Vector2(36,-21),2.3,color)
		"squid", "jelly":
			if shape == "squid":
				path([[0,-48],[-15,-25],[-23,-8],[-20,8],[0,17],[20,8],[23,-8],[15,-25],[0,-48]],color)
				path([[-15,-25],[-34,-7],[-20,5]],color)
				path([[15,-25],[34,-7],[20,5]],color)
				ring(Vector2(-8,0),3,color)
				ring(Vector2(8,0),3,color)
			else:
				path([[-28,0],[-26,-17],[-17,-29],[0,-35],[17,-29],[26,-17],[28,0],[14,8],[0,0],[-14,8],[-28,0]],color)
			var arms := 10 if shape == "squid" else 6
			for i in range(arms):
				var pts := PackedVector2Array()
				for j in range(16):
					var f := float(j)/15.0
					pts.append(Vector2(-22.0 + i * 44.0 / (arms-1) + sin(animation_time * 2.0 + f*5.0 + i) * 10.0 * f, 7 + f * (55 if i%3 == 0 else 43)))
				glow(pts,color,1.8)
		"shrimp":
			path([[-35,-8],[-18,-21],[4,-18],[21,-6],[22,11],[9,23],[-11,25],[-29,13],[-8,14],[4,5],[-7,-5],[-23,-4],[-35,-8]],color)
			path([[-35,-8],[-60,-24],[-69,-32]],color,1.5)
			path([[-30,-9],[-49,-32],[-55,-43]],color,1.5)
			for i in range(4):
				path([[-24+i*8,1],[-28+i*8,15+wave*0.3],[-22+i*8,23]],color,1.5)
			ring(Vector2(-28,-9),2.5,color)
		"clownfish":
			path([[-38,0],[-20,-19],[8,-22],[28,-12],[39,0],[28,12],[8,22],[-20,19],[-38,0],[-53,-19+wave],[-53,19-wave],[-38,0]],color)
			for x in [-18, 6]:
				path([[x,-18],[x+6,-5],[x+6,5],[x,18]],Color("#F4EDFF"),4.0)
			ring(Vector2(25,-5),3,color)
		"seahorse":
			path([[13,-43],[-3,-48],[-16,-34],[-6,-19],[-18,0],[-12,22],[1,34],[17,34],[23,23],[15,16],[5,21],[10,28]],color)
			path([[13,-43],[31,-32],[31,-25],[12,-25],[7,-12],[12,1],[3,13]],color)
			path([[-13,-5],[-30,-12+wave],[-20,12],[-11,14]],color)
			ring(Vector2(9,-34),3,color)
		"octopus":
			path([[-25,0],[-27,-16],[-17,-32],[0,-38],[17,-32],[27,-16],[25,0],[10,11],[-10,11],[-25,0]],color)
			for i in range(8):
				var pts := PackedVector2Array()
				for j in range(16):
					var t := float(j)/15.0
					pts.append(Vector2(-23.0+i*6.5+(i-3.5)*13.0*t+sin(animation_time*3.0+t*5.0+i)*12.0*t, 5+t*(32.0+float(i%3)*8.0)))
				glow(pts,color,2.1)
			ring(Vector2(-10,-9),3,color)
			ring(Vector2(10,-9),3,color)
		"krill":
			path([[-40,-5],[-25,-16],[-6,-15],[12,-7],[23,7],[11,16],[-3,10],[-17,2],[-40,-5]],color,3.0)
			path([[-38,-5],[-60,-22],[-73,-24]],color,2.3)
			for i in range(5):
				path([[-27+i*9,0],[-30+i*9,15+wave]],color,2.5)
			ring(Vector2(-30,-8),4,color)
		"crab", "hermit":
			if shape == "hermit":
				var spiral := PackedVector2Array()
				for i in range(45):
					var a := float(i)*TAU/18.0
					var radius := float(i)*0.55
					spiral.append(Vector2(-9,-13)+Vector2(cos(a),sin(a))*radius)
				glow(spiral,color,2.5)
			else:
				path([[-25,0],[-21,-18],[0,-25],[21,-18],[25,0],[15,12],[-15,12],[-25,0]],color)
			for sign_x in [-1, 1]:
				for i in range(3):
					var x: float = float(sign_x)*(12+i*6)
					path([[x,7],[x+sign_x*13,17+sin(animation_time*8+i)*4],[x+sign_x*21,26]],color,1.8)
				var sx: float = float(sign_x)
				path([[sx*20,-6],[sx*37,-20],[sx*49,-15+wave],[sx*44,-6],[sx*37,-20],[sx*51,-27+wave]],color)
			ring(Vector2(-9,-9),3,color)
			ring(Vector2(9,-9),3,color)
		"turtle":
			path([[-39,0],[-29,-20],[0,-27],[29,-20],[39,0],[29,20],[0,27],[-29,20],[-39,0]],color)
			path([[30,-9],[43,-15],[58,-9],[60,1],[48,9],[34,8]],color)
			path([[-22,-17],[-6,-34-wave],[8,-27],[-1,-19]],color)
			path([[14,18],[-6,44+wave],[-23,39],[-15,21]],color)
			path([[-38,-2],[-53,0],[-38,6]],color)
			path([[-19,-8],[0,-19],[19,-8],[19,8],[0,19],[-19,8],[-19,-8]],color,1.7)
			ring(Vector2(51,-5),2,color)
		"coral":
			for i in range(5):
				var x := float(i-2)*13.0
				var h := 42.0+float((i*17)%31)
				path([[0,10],[x*0.6,-15],[x,-h],[x-9,-h-12]],color,2.8)
				path([[x*0.8,-h*0.6],[x+15,-h*0.8],[x+19,-h-5]],color,2.0)
		"anemone":
			path([[-24,8],[-22,-10],[0,-16],[22,-10],[24,8],[-24,8]],color)
			for i in range(9):
				var pts := PackedVector2Array()
				for j in range(16):
					var t := float(j)/15.0
					pts.append(Vector2(-18+i*4.5+(i-4)*5.0*t+sin(animation_time*2.0+t*4.0+i)*7*t,-10-t*(30+i%3*7)))
				glow(pts,color,1.9)
		"starfish":
			var pts := PackedVector2Array()
			for i in range(11):
				var a := -PI/2+float(i)*PI/5
				var radius := 35.0+wave*0.3 if i%2==0 else 15.0
				pts.append(Vector2(cos(a),sin(a))*radius)
			glow(pts,color,2.8)
			ring(Vector2.ZERO,6,color)
		"snail":
			path([[-36,12],[-28,3],[17,3],[30,-12],[35,-13],[42,8],[34,15],[-36,15],[-36,12]],color)
			var spiral := PackedVector2Array()
			for i in range(52):
				var a := float(i)*TAU/20
				var radius := float(i)*0.55
				spiral.append(Vector2(-7,-12)+Vector2(cos(a),sin(a))*radius)
			glow(spiral,color,2.6)
			path([[33,-9],[37,-27],[40,-27]],color,1.8)
			path([[29,-9],[27,-25],[30,-27]],color,1.8)
		"seaweed":
			for i in range(5):
				var pts := PackedVector2Array()
				for j in range(20):
					var t := float(j)/19.0
					pts.append(Vector2((i-2)*10.0*t+sin(animation_time*1.2+t*5.0+i)*11.0*t,-t*(55+i%3*14)))
				glow(pts,color,2.4)
		"phyto":
			ring(Vector2.ZERO,14,color,4)
			for i in range(6):
				var a := float(i)*TAU/6
				var p := Vector2(cos(a),sin(a))
				glow(PackedVector2Array([p*15,p*25]),color,3.5)
		"zoo":
			path([[0,-24],[-14,-10],[-12,10],[0,20],[12,10],[14,-10],[0,-24]],color,3.5)
			path([[-7,-14],[-25,-30+wave]],color,3.0)
			path([[7,-14],[25,-30-wave]],color,3.0)
			path([[0,18],[-6,30],[5,38]],color,3.0)
	return strokes
