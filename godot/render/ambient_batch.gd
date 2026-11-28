extends RefCounted
## One reusable MultiMesh for all ambient bubble sprites.
var mesh: MultiMesh
var texture: Texture2D
const LIMIT=64
func prepare() -> bool:
	if mesh!=null:
		return true
	var image:=Image.new()
	if image.load_svg_from_string('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><circle cx="16" cy="16" r="11" stroke="#ffffff" stroke-width="2" fill="none"/></svg>')!=OK:
		return false
	texture=ImageTexture.create_from_image(image)
	var quad:=QuadMesh.new()
	quad.size=Vector2(32,32)
	mesh=MultiMesh.new()
	mesh.transform_format=MultiMesh.TRANSFORM_2D
	mesh.use_colors=true
	mesh.mesh=quad
	mesh.instance_count=LIMIT
	mesh.visible_instance_count=0
	return true
func update(count: int,t: float) -> void:
	count=clampi(count,0,LIMIT)
	mesh.visible_instance_count=count
	for i in range(count):
		var pos:=Vector2(18+i*137%1230+sin(t*0.9+i)*7,720-fposmod(t*(18+i%5*5)+i*83,720))
		var scale: float=float(2+i%6)/11.0
		mesh.set_instance_transform_2d(i,Transform2D(0.0,Vector2.ONE*scale,0.0,pos))
		mesh.set_instance_color(i,Color("#428EAF"))
