extends SceneTree
## Runs the actual aquarium scene in an isolated standalone graphical process.
## The PNG is a viewport readback, never proof of physical panel visibility.
const Contract=preload("res://render/display_contract.gd")
var failed:=false

func fail(reason:String) -> void:
	push_error(reason)
	failed=true

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	if DisplayServer.get_name()=="headless":
		fail("DISPLAY requires graphical renderer")
		quit(1)
		return
	var folder:=OS.get_environment("NEONOCEAN_DISPLAY_EVIDENCE_DIR")
	if folder.is_empty() or not OS.get_environment("NEONOCEAN_WORLD_ROOT").is_empty():
		fail("DISPLAY requires isolated standalone fixture")
		quit(1)
		return
	var width:=OS.get_environment("NEONOCEAN_TEST_WIDTH").to_int()
	var height:=OS.get_environment("NEONOCEAN_TEST_HEIGHT").to_int()
	if width<=0 or height<=0:
		quit(1)
		return
	var ocean=load("res://main.tscn").instantiate()
	root.add_child(ocean)
	root.mode=Window.MODE_WINDOWED
	root.size=Vector2i(width,height)
	ocean.debug_visible=true
	ocean.pairing={"name":"Display fixture","count":1}
	for orientation in [0,1,2]:
		ocean.presentation_orientation=orientation
		ocean.presentation_aspect=0
		ocean.presentation_revision=orientation+1
		ocean.apply_internal_scale(0.5)
		var start_steps:int=ocean.completed_sim_steps
		var samples:Array[float]=[]
		var last:=Time.get_ticks_usec()
		for frame in range(100):
			await process_frame
			await RenderingServer.frame_post_draw
			var now:=Time.get_ticks_usec()
			if frame>=20: samples.append(float(now-last)/1000.0)
			last=now
		var actual:=root.size
		var image:=root.get_texture().get_image()
		var screenshot:="rotation-%d.png" % orientation
		if image==null or image.is_empty() or image.save_png(folder.path_join(screenshot))!=OK:
			fail("DISPLAY viewport capture failed")
			quit(1)
			return
		var hit_ok:=true
		var hud:=Contract.hud_rects(Vector2(actual),orientation)
		var matrix:Transform2D=ocean.get_global_transform_with_canvas()
		for key in ["pair","reset","confirm","debug"]:
			var rect:Rect2=hud[key]
			var point:=rect.get_center()
			var back:=matrix.affine_inverse()*(matrix*point)
			hit_ok=hit_ok and rect.has_point(back) and back.distance_to(point)<0.01
		samples.sort()
		var ticks:int=ocean.completed_sim_steps-start_steps
		var render:Vector2i=root.content_scale_size
		var expected:=Vector2i(640,360) if orientation==0 else Vector2i(360,640)
		var ok: bool = actual==Vector2i(width,height) and render==expected and ocean.presentation_applied and hit_ok and ticks>0 and samples.size()==80
		if not ok: fail("DISPLAY geometry, render ACK or simulation progress mismatch")
		var row:Dictionary={"orientation":orientation,"window":[actual.x,actual.y],"render":[render.x,render.y],"image":[image.get_width(),image.get_height()],"screenshot":screenshot,"backend":DisplayServer.get_name(),"renderer":RenderingServer.get_video_adapter_name(),"samples":samples.size(),"p50Ms":samples[40],"p95Ms":samples[75],"maxMs":samples[79],"steps":ticks,"touchTransform":hit_ok,"frameAcknowledged":ocean.presentation_applied,"passed":ok}
		print("DISPLAY_EVIDENCE "+JSON.stringify(row))
	ocean.queue_free()
	await process_frame
	if not failed: print("DISPLAY graphical matrix: PASS")
	quit(1 if failed else 0)
