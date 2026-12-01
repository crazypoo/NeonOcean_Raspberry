extends RefCounted
const Capacity=preload("res://core/capacity_contract.gd")
## Group sprites within four depth bands. Keep GPU buffers reusable and bounded.
var groups: Dictionary={}
var buffers: Dictionary={}
var quad:=QuadMesh.new()
var serial:=0
var batches:=0
var instances:=0
func _init() -> void:
	quad.size=Vector2(208,208)
func begin() -> void:
	groups.clear()
	serial+=1
	batches=0
	instances=0
	if serial%120==0:
		for key in buffers.keys():
			if serial-int(buffers[key].seen)>120:
				buffers.erase(key)
func add(texture: Texture2D,transform: Transform2D,tint: Color,band: int,stripe: bool=false) -> void:
	var key: String="%d:%d:%d" % [band,int(stripe),texture.get_instance_id()]
	if not groups.has(key):
		groups[key]={"texture":texture,"transforms":[],"colors":[],"band":band,"stripe":stripe}
	groups[key].transforms.append(transform)
	groups[key].colors.append(tint)
	instances+=1
func flush(canvas: CanvasItem,band: int) -> void:
	for stripe in [false,true]:
		for key in groups:
			var group: Dictionary=groups[key]
			if int(group.band)!=band or bool(group.stripe)!=stripe:
				continue
			var n: int=group.transforms.size()
			# Never write past a bounded GPU buffer or silently drop sprites.
			# Oversized groups use the reference draw path until render admission is certified.
			if n>Capacity.NATIVE_EXPLORATION_MAX:
				for i in range(n):
					canvas.draw_set_transform_matrix(group.transforms[i])
					canvas.draw_texture(group.texture,Vector2(-104,-104),group.colors[i])
				continue
			if n==1:
				canvas.draw_set_transform_matrix(group.transforms[0])
				canvas.draw_texture(group.texture,Vector2(-104,-104),group.colors[0])
				continue
			var mesh: MultiMesh
			if not buffers.has(key):
				mesh=MultiMesh.new()
				mesh.transform_format=MultiMesh.TRANSFORM_2D
				mesh.use_colors=true
				mesh.mesh=quad
				buffers[key]={"mesh":mesh,"seen":serial,"data":PackedFloat32Array()}
			else:
				mesh=buffers[key].mesh
			buffers[key].seen=serial
			if mesh.instance_count<n:
				mesh.instance_count=mini(Capacity.NATIVE_EXPLORATION_MAX,maxi(n,mesh.instance_count*2))
			mesh.visible_instance_count=n
			var data: PackedFloat32Array=buffers[key].data
			data.resize(mesh.instance_count*12)
			for i in range(n):
				write_instance(data,i,group.transforms[i],group.colors[i])
			mesh.buffer=data
			buffers[key].data=data
			canvas.draw_set_transform_matrix(Transform2D.IDENTITY)
			canvas.draw_multimesh(mesh,group.texture)
			batches+=1
	canvas.draw_set_transform_matrix(Transform2D.IDENTITY)

# RenderingServer MultiMesh 2D transform = 2 rows of four floats, then RGBA.
static func write_instance(data: PackedFloat32Array,i: int,t: Transform2D,c: Color) -> void:
	var k:=i*12
	data[k]=t.x.x
	data[k+1]=t.y.x
	data[k+2]=0.0
	data[k+3]=t.origin.x
	data[k+4]=t.x.y
	data[k+5]=t.y.y
	data[k+6]=0.0
	data[k+7]=t.origin.y
	data[k+8]=c.r
	data[k+9]=c.g
	data[k+10]=c.b
	data[k+11]=c.a
