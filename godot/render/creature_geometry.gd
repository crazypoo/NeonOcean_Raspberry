extends RefCounted
## Shared original vector outlines. Both cached and reference renderers consume them.
var strokes: Array[Dictionary]=[]
const REGIONAL_SHAPES := ["otter","eel","lobster","dugong","coelacanth","manta","whale_shark","narwhal","walrus","penguin","crabeater","angler","brittle","cucumber","urchin","flatfish","clam","angelfish","tube_worm"]
static func visual_key(spec: Dictionary) -> String:
	var key: String=str(spec.get("visualShape",""))
	return key if REGIONAL_SHAPES.has(key) else str(spec.get("shape","fish"))

# Canonical sampled poses also bundled byte-for-byte in the iOS creator.
static var shared: Dictionary={}
static var shared_loaded:=false
const CREATOR_SHAPES=["fish","shark","whale","dolphin","jelly","turtle","clownfish"]
func shared_pose(shape:String,frame:int) -> Array:
	if not shared_loaded:
		shared_loaded=true
		var parsed=JSON.parse_string(FileAccess.get_file_as_string("res://data/creature_poses_v2.json"))
		if parsed is Dictionary and parsed.get("version")==2 and parsed.get("frames")==12:
			shared=parsed.get("shapes",{})
		else:
			var legacy=JSON.parse_string(FileAccess.get_file_as_string("res://data/creature_poses_v1.json"))
			if legacy is Dictionary and legacy.get("version")==1:
				shared=legacy.get("shapes",{})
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
	if REGIONAL_SHAPES.has(shape):
		regional_geometry(shape,animation_time,wave,color)
		return strokes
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

# Original stylized outlines, bounded within the existing 208px sprite tile.
# All animate with the same normalized pose cycle as the cache.
func regional_geometry(shape:String,t:float,w:float,c:Color) -> void:
	match shape:
		"otter":
			path([[-55,3],[-42,-12],[-15,-22],[9,-18],[20,-28],[37,-30],[48,-17],[49,-5],[38,4],[19,6],[-2,17],[-33,17],[-55,3],[-79,10+w],[-88,3],[-63,-2],[-55,3]],c)
			ring(Vector2(32,-24),5,c)
			ring(Vector2(39,-13),2.5,c)
			path([[9,5],[0,22+w],[-12,19],[-3,6]],c)
			path([[-30,9],[-45,25-w],[-55,19],[-41,8]],c)
		"eel":
			var top:=PackedVector2Array()
			var lower:=PackedVector2Array()
			for i in range(25):
				var f:=float(i)/24.0
				var x:=lerpf(-91.0,48.0,f)
				var y:=sin(t*8.0+f*7.0)*9.0*(1.0-f)
				var radius:=lerpf(2.0,13.0,f)
				top.append(Vector2(x,y-radius))
				lower.append(Vector2(x,y+radius))
			lower.reverse()
			top.append_array(lower)
			top.append(top[0])
			glow(top,c,2.8)
			path([[36,-12],[57,-9],[64,0],[53,12],[40,11]],c)
			ring(Vector2(48,-5),3,c)
		"lobster":
			path([[-38,-7],[-16,-20],[10,-18],[28,-11],[32,5],[13,15],[-17,15],[-38,7],[-55,18],[-62,3],[-54,-15],[-38,-7]],c)
			for i in range(4):
				var x:=float(i)*9-26
				path([[x,-15],[x+3,13]],c,1.5)
				path([[x,10],[x-7,24+w],[x+4,31]],c,1.8)
			for side in [-1,1]:
				var sy:=float(side)
				path([[21,sy*9],[38,sy*19],[57,sy*23],[68,sy*13],[58,sy*6],[51,sy*17],[68,sy*27]],c)
				path([[25,sy*10],[52,sy*37],[75,sy*46+w]],c,1.5)
		"dugong":
			path([[-59,-5],[-37,-17],[-4,-27],[31,-26],[54,-13],[65,-1],[62,12],[48,18],[15,23],[-22,19],[-59,5],[-83,16+w],[-76,0],[-83,-16-w],[-59,-5]],c)
			path([[10,18],[-9,36+w],[-24,27],[0,17]],c)
			path([[53,-3],[52,11],[62,12]],c,1.8)
			ring(Vector2(48,-8),2.5,c)
		"coelacanth":
			path([[-51,0],[-33,-15],[1,-21],[32,-18],[54,-7],[62,1],[48,13],[12,20],[-28,15],[-51,0],[-74,-20+w],[-78,0],[-74,20-w],[-51,0]],c)
			path([[-51,0],[-86,0],[-77,-8],[-77,8]],c)
			path([[-22,-16],[-12,-35],[1,-20]],c)
			path([[5,13],[-7,28],[-19,29+w],[-11,16]],c)
			path([[29,13],[18,33+w],[4,28],[17,17]],c)
			for i in range(5):
				ring(Vector2(-25.0+float(i)*13.0,-4.0+float(i%2)*9.0),2.0,c,1.4)
			ring(Vector2(46,-6),3,c)
		"manta":
			path([[-27,1],[-13,-12],[10,-15],[32,-8],[43,0],[32,8],[10,15],[-13,12],[-27,1]],c)
			path([[0,-14],[-22,-35-w],[-49,-75-w],[-9,-51],[33,-9]],c)
			path([[0,14],[-22,35+w],[-49,75+w],[-9,51],[33,9]],c)
			path([[-27,1],[-59,5+w],[-84,2-w]],c,1.8)
			path([[32,-8],[48,-15],[53,-7],[42,0],[53,7],[48,15],[32,8]],c)
			ring(Vector2(33,-7),2,c)
			ring(Vector2(33,7),2,c)
		"whale_shark":
			path([[-63,0],[-35,-16],[0,-24],[38,-21],[65,-12],[74,-5],[74,6],[57,12],[12,21],[-36,14],[-63,0],[-89,-25+w],[-81,0],[-89,25-w],[-63,0]],c)
			path([[-22,-19],[-8,-43],[3,-22]],c)
			path([[2,19],[-21,39+w],[-35,22]],c)
			path([[58,4],[74,4]],c)
			for i in range(6):
				ring(Vector2(-28.0+i*14.0,-8.0+float(i%2)*11.0),2.5,c,1.6)
		"narwhal":
			path([[-52,0],[-30,-17],[0,-24],[31,-20],[49,-9],[53,3],[43,14],[10,23],[-30,16],[-52,0],[-72,-17+w],[-64,0],[-72,17-w],[-52,0]],c)
			path([[42,-4],[94,-2],[44,2]],c,2)
			for i in range(5):
				path([[51+i*8,-3],[55+i*8,0]],c,1.2)
			path([[8,17],[-12,34+w],[-25,25],[-9,17]],c)
			ring(Vector2(37,-7),2.4,c)
		"walrus":
			path([[-45,6],[-25,-17],[14,-23],[37,-23],[53,-10],[56,9],[44,22],[7,25],[-28,20],[-45,6],[-64,-5+w],[-60,10],[-68,27-w],[-45,6]],c)
			path([[38,9],[43,36],[49,39],[49,10]],c,2.6)
			path([[22,9],[25,33],[31,35],[34,10]],c,2.6)
			path([[4,17],[-13,37+w],[-25,30],[-11,16]],c)
			ring(Vector2(43,-10),3,c)
			for i in range(3):
				path([[40,i*4],[62,-2+i*6]],c,1.3)
		"penguin":
			path([[-43,4],[-33,-16],[-7,-24],[14,-19],[25,-28],[39,-25],[48,-12],[61,-7],[47,0],[34,1],[22,17],[2,25],[-24,23],[-43,4]],c)
			path([[-8,-18],[-28,-43-w],[-44,-38-w],[-24,-12]],c)
			path([[7,16],[-9,45+w],[-26,40+w],[-14,15]],c)
			path([[-38,2],[-57,-7],[-59,8],[-44,13]],c)
			path([[28,2],[13,16],[-12,18],[-27,9]],c,1.8)
			ring(Vector2(40,-13),3,c)
		"crabeater":
			path([[-50,0],[-30,-15],[7,-21],[34,-20],[52,-12],[63,-4],[65,4],[50,13],[15,22],[-27,15],[-50,0],[-74,-14+w],[-66,3],[-74,19-w],[-50,0]],c)
			path([[0,18],[-20,39+w],[-32,31],[-16,15]],c)
			path([[39,5],[51,7],[62,2]],c,1.5)
			ring(Vector2(48,-8),2.6,c)
		"angler":
			path([[-32,0],[-19,-23],[8,-29],[36,-18],[47,-5],[47,14],[28,27],[-6,27],[-30,14],[-32,0],[-52,-14+w],[-48,0],[-52,14-w],[-32,0]],c)
			path([[5,-28],[17,-48],[37,-49],[43,-32]],c,1.8)
			ring(Vector2(43,-31),5,c)
			path([[19,5],[46,9],[31,20],[14,20],[19,5]],c)
			for i in range(4):
				path([[22+i*5,7],[24+i*5,13],[26+i*5,8]],c,1.4)
			ring(Vector2(29,-12),4,c)
		"brittle":
			ring(Vector2.ZERO,12,c,2.3)
			for i in range(5):
				var a:=float(i)*TAU/5.0
				var pts:=PackedVector2Array()
				for j in range(16):
					var f:=float(j)/15.0
					pts.append(Vector2.from_angle(a+sin(f*5.0+t*8.0+i)*0.28*f)*(12.0+f*60.0))
				glow(pts,c,2.0)
		"cucumber":
			path([[-42,4],[-36,-13],[-17,-20],[15,-18],[38,-9],[47,5],[36,17],[0,20],[-30,15],[-42,4]],c)
			for i in range(7):
				path([[-30+i*10,-8],[-27+i*10,-17-w*.25],[-24+i*10,-8]],c,1.6)
				ring(Vector2(-30+i*10,7),2.5,c,1.4)
		"urchin":
			ring(Vector2.ZERO,25,c,2.8)
			for i in range(22):
				var a:=float(i)*TAU/22.0
				var p:=Vector2.from_angle(a)
				glow(PackedVector2Array([p*23,p*(44+sin(t*8+i)*3)]),c,1.6)
			ring(Vector2.ZERO,11,c,1.5)
		"flatfish":
			path([[-43,0],[-24,-22],[9,-29],[40,-18],[54,-2],[41,17],[10,27],[-24,20],[-43,0],[-63,-13+w],[-63,13-w],[-43,0]],c)
			ring(Vector2(28,-7),4,c)
			ring(Vector2(38,-5),3,c)
			path([[-18,-20],[0,-32-w],[28,-25]],c)
		"clam":
			path([[-39,9],[-43,-7],[-29,-30],[-10,-34],[8,-29],[26,-33],[43,-14],[38,8],[0,16],[-39,9]],c)
			path([[-39,9],[-23,23],[0,26+w],[24,22],[38,8]],c)
			for i in range(7):
				path([[0,12],[-32+i*10,-19-absf(float(i-3))*2]],c,1.5)
		"angelfish":
			path([[-28,0],[-18,-27],[3,-44],[23,-21],[34,-6],[49,0],[34,6],[23,21],[3,44],[-18,27],[-28,0],[-51,-17+w],[-51,17-w],[-28,0]],c)
			path([[-6,-34],[2,32]],c,2.0)
			path([[14,-24],[18,20]],c,2.0)
			ring(Vector2(29,-6),3,c)
		"tube_worm":
			for i in range(5):
				var x:=float(i-2)*15.0
				var h:=28.0+float(i%3)*11.0
				path([[x-3,11],[x-3,-h],[x+3,-h],[x+3,11]],c,2.2)
				for j in range(5):
					path([[x,-h],[x+float(j-2)*6+w*.3,-h-14-absf(float(j-2))*2]],c,1.5)
