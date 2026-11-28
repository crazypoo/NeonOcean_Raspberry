extends "res://render/creature_geometry.gd"
func generate_decor(kind: String,animation_time: float,color: Color=Color.WHITE) -> Array[Dictionary]:
	strokes=[]
	match kind:
		"cave":
			path([[-44,29],[-33,-4],[-15,-22],[12,-28],[38,-9],[48,29]],c)
			path([[-20,29],[-16,2],[1,-7],[17,2],[21,29]],c)
		"shell":
			var shell := PackedVector2Array()
			for i in range(42):
				var a := float(i)*TAU/17.0
				shell.append(Vector2(cos(a),sin(a))*float(i)*0.55)
			glow(shell,c)
		"weed","coral","anemone":
			for i in range(5):
				path([[(i-2)*10,12],[(i-2)*13+sin(animation_time+i)*7,-10],[(i-2)*16,-35-float(i%3)*9]],c)
		"rock":
			path([[-42,20],[-30,-8],[-8,-30],[23,-21],[40,20],[-42,20]],c)
		"wreck":
			path([[-60,4],[50,4],[34,28],[-40,28],[-60,4]],c)
			path([[-12,4],[-12,-48],[25,-15],[-12,-15]],c)
		"chest":
			path([[-28,20],[-28,-12],[-20,-24],[20,-24],[28,-12],[28,20],[-28,20]],c)
			path([[-28,-6],[28,-6]],c)
			ring(Vector2(0,2),4,c)
	return strokes
