extends Node2D
## Static strip meshes; shader bends all stalks without per-frame GDScript paths.
var background: ColorRect
var weeds: MeshInstance2D
var material_shader: ShaderMaterial
var previous_count: int=-1
var previous_tier: int=-1
func _ready() -> void:
	background=ColorRect.new()
	background.size=Vector2(1280,720)
	background.mouse_filter=Control.MOUSE_FILTER_IGNORE
	background.z_index=-2
	background.hide() # Shared WaterBackground owns the complete presentation area.
	add_child(background)
	weeds=MeshInstance2D.new()
	weeds.z_index=-1
	material_shader=ShaderMaterial.new()
	material_shader.shader=preload("res://render/weed.gdshader")
	weeds.material=material_shader
	add_child(weeds)
func update_scene(color: Color,count: int,tier: int,t: float) -> void:
	background.color=color
	material_shader.set_shader_parameter("animation_time",t)
	if count==previous_count and tier==previous_tier:
		return
	previous_count=count
	previous_tier=tier
	var vertices:=PackedVector2Array()
	var uvs:=PackedVector2Array()
	var colors:=PackedColorArray()
	var indices:=PackedInt32Array()
	var widths: Array=[2.1] if tier==0 else ([4.2,2.1] if tier==1 else [8.0,4.2,2.1])
	for width in widths:
		var tint:=Color("#36E7A2")
		tint.a=1.0 if width==2.1 else (0.24 if width==4.2 else 0.10)
		for i in range(count):
			var x:=25.0+float(i)*1230.0/maxf(1.0,float(count))
			var h:=float(45+(i*29)%95)
			var base:=vertices.size()
			for j in range(21):
				var f:=float(j)/20.0
				var y:=715.0-h*f
				vertices.append(Vector2(x-float(width)*0.5,y))
				vertices.append(Vector2(x+float(width)*0.5,y))
				uvs.append(Vector2(float(i),f))
				uvs.append(Vector2(float(i),f))
				colors.append(tint)
				colors.append(tint)
				if j<20:
					var k:=base+j*2
					indices.append_array(PackedInt32Array([k,k+1,k+2,k+1,k+3,k+2]))
	var mesh:=ArrayMesh.new()
	if not vertices.is_empty():
		var arrays: Array=[]
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX]=vertices
		arrays[Mesh.ARRAY_TEX_UV]=uvs
		arrays[Mesh.ARRAY_COLOR]=colors
		arrays[Mesh.ARRAY_INDEX]=indices
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,arrays,[],{},Mesh.ARRAY_FLAG_USE_2D_VERTICES)
	weeds.mesh=mesh
