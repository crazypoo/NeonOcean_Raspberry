extends SceneTree
const Batch=preload("res://render/sprite_batch.gd")
const Scale=preload("res://render/dynamic_scale.gd")
const Cache=preload("res://render/creature_cache.gd")
func _initialize() -> void:
	var data:=PackedFloat32Array()
	data.resize(24)
	var t:=Transform2D(0.3,Vector2(-2,3),0.0,Vector2(71,32))
	var color:=Color(0.2,0.4,0.6,0.8)
	Batch.write_instance(data,0,t,color)
	if data[0]!=t.x.x or data[3]!=71 or data[5]!=t.y.y or data[7]!=32 or not is_equal_approx(data[8],color.r):
		push_error("multimesh buffer layout")
		quit(1)
		return
	var scale=Scale.new()
	scale.maximum=0.5
	var value:=0.5
	for i in range(180):
		value=scale.sample(1.0/20.0,value,30,15)
	if value!=0.375:
		push_error("dynamic scale downshift")
		quit(1)
		return
	for i in range(600):
		value=scale.sample(1.0/30.0,value,30,10)
	if value!=0.5:
		push_error("dynamic scale upshift")
		quit(1)
		return
	print("packed render buffer and dynamic scale: PASS")
	quit()
