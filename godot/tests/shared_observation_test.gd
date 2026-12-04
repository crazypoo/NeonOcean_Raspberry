extends SceneTree
const Adapter=preload("res://render/shared_observation.gd")
var failures:=0
func check(ok:bool,label:String) -> void:
	if not ok:
		failures+=1
		push_error(label)

func packet(stamp:float,sequence:int,revision:int,x:float) -> Dictionary:
	return {"version":1,"scope":{"worldId":"legacy","worldEpoch":2},"publishedAt":stamp,
		"status":{"epoch":"a".repeat(64),"members":1,"ecologyWrites":false,
			"projections":[{"peer":"b".repeat(64),"session":"c".repeat(64),"sequence":sequence,
				"revision":revision,"remainingMs":5000,"rows":[{"uuid":"12345678-1234-4234-8234-123456789abc","species":"orca","position":[x,200]}]}]}}

func _initialize() -> void:
	var adapter=Adapter.new()
	var scope:Dictionary={"worldId":"legacy","worldEpoch":2}
	var first:Variant=JSON.parse_string(JSON.stringify(packet(100,1,4,100)))
	check(adapter.ingest(first,scope,100.0,1000),"accept JSON world epoch and scoped frame")
	check(adapter.projections(1000).size()==1,"render pool contains exactly one visitor")
	check(adapter.ingest(packet(101,2,5,200),scope,101.0,2000),"new committed revision")
	var halfway:Array[Dictionary]=adapter.projections(2375)
	check(halfway.size()==1 and is_equal_approx(float(halfway[0].position.x),150.0),"bounded interpolation")
	check(adapter.projections(2750).size()==1 and adapter.projections(2750)[0].position.x==200.0,"no extrapolation")
	check(adapter.ingest(packet(101,2,5,200),scope,104.0,5000),"duplicate publication does not renew")
	check(adapter.projections(7000).is_empty(),"absolute projection lease expiry")
	check(not adapter.ingest(packet(102,1,4,100),scope,104.0,7000),"reject stale revision and sequence")
	check(not adapter.ingest(packet(103,3,6,220),{"worldId":"other","worldEpoch":2},104.0,7000),"reject foreign world")
	check(adapter.projections(7000).is_empty(),"clear on world switch")
	check(adapter.ingest(packet(104,4,7,220),scope,105.0,8000),"new valid scope")
	adapter.hide()
	check(adapter.ingest(packet(104,4,7,220),scope,105.0,8000),"duplicate after modal does not revive")
	check(adapter.projections(8000).is_empty(),"hidden visitor remains hidden")
	check(not adapter.ingest(packet(104,4,7,220),scope,111.0,14000),"stale mailbox")
	# Old visual data must not drive a new owner generation or an expired
	# visitor, even if its UUID and session string happen to be reused.
	var boundary=Adapter.new()
	check(boundary.ingest(packet(200,1,1,100),scope,200.0,1000),"boundary initial")
	check(boundary.ingest(packet(201,2,2,200),scope,201.0,2000),"boundary interpolation")
	check(boundary.projections(2375)[0].position.x==150.0,"ordinary interpolation preserved")
	check(boundary.ingest(packet(207,3,3,250),scope,207.0,8000),"new sample after old expiry")
	check(boundary.projections(8000)[0].position.x==250.0,"expired visitor never interpolates")
	var restarted:Dictionary=packet(208,1,1,300)
	restarted.status.epoch="d".repeat(64)
	check(boundary.ingest(restarted,scope,208.0,9000),"new manager generation")
	check(boundary.projections(9000)[0].position.x==300.0,"manager generation never interpolates old projection")
	var jump:Dictionary=packet(209,2,2,1000)
	jump.status.epoch=restarted.status.epoch
	check(boundary.ingest(jump,scope,209.0,10000),"large movement")
	check(boundary.projections(10000)[0].position.x==1000.0,"large displacement snaps")
	var absent:Dictionary=packet(210,3,3,1000)
	absent.status.members=0
	absent.status.projections=[]
	check(boundary.ingest(absent,scope,210.0,11000),"departed peer")
	check(boundary.projections(11000).is_empty(),"departure removes visual immediately")
	var calibrated=Adapter.new()
	var sample:Dictionary=packet(120,1,4,100)
	var local_peer:String="d".repeat(64)
	var remote_peer:String="b".repeat(64)
	sample.status.displayLayout={"revision":"e".repeat(64),"extent":[1.0,0.5],"localPeer":local_peer,"ecologyWrites":false,
		"screens":[{"peer":local_peer,"rect":[0.02,0.02,0.44,0.46]},{"peer":remote_peer,"rect":[0.54,0.02,0.44,0.46]}]}
	check(calibrated.ingest(JSON.parse_string(JSON.stringify(sample)),scope,120.0,20000),"accept calibrated IPC")
	var mapped:Dictionary=calibrated.current_layout(20000)
	check(not mapped.is_empty() and mapped.rects.size()==2 and mapped.localPeer==local_peer,"calibrated peer set")
	var wide:Dictionary=calibrated.atlas(20000,Rect2(0,0,1000,500))
	var tall:Dictionary=calibrated.atlas(20000,Rect2(0,0,500,1000))
	check(not wide.is_empty() and not tall.is_empty(),"calibrated atlas adapts to aspect ratio")
	if not wide.is_empty() and not tall.is_empty():
		var left:Rect2=wide.regions[local_peer]
		var right:Rect2=wide.regions[remote_peer]
		var narrow:Rect2=tall.regions[local_peer]
		check(is_equal_approx(left.size.x,440.0) and is_equal_approx(left.size.y,460.0),"uniform physical overview scale")
		check(is_equal_approx(right.position.x-left.end.x,80.0),"physical bezel gap preserved")
		check(is_equal_approx(narrow.size.x,left.size.x*0.5) and is_equal_approx(narrow.size.y,left.size.y*0.5),"portrait preserves proportions")
		check(Adapter.atlas_point(left,Vector2(640,360)).is_equal_approx(left.get_center()),"local logical center maps to region center")
		check(Adapter.atlas_point(right,Vector2(1280,720)).is_equal_approx(right.end),"remote edge stays in source region")
	check(calibrated.atlas(20000,Rect2()).is_empty(),"zero canvas falls back")
	check(calibrated.atlas(25000,Rect2(0,0,1000,500)).is_empty(),"expired peer clears fullscreen atlas")
	check(calibrated.current_layout(25000).is_empty(),"expired member clears layout")
	var bad:Dictionary=sample.duplicate(true)
	bad.publishedAt=121
	bad.status.displayLayout.screens[1].rect=[0.10,0.02,0.44,0.46]
	check(calibrated.ingest(bad,scope,121.0,21000),"invalid layout does not discard ordinary observation")
	check(calibrated.current_layout(21000).is_empty() and calibrated.projections(21000).size()==1,"overlap falls back to normal observation")
	# Actual local tile mode is gated by a shorter authenticated layout
	# lease and refuses letterboxed or incompatible local geometry.
	var tile_packet:Dictionary=sample.duplicate(true)
	tile_packet.status.displayTile={"version":1,"revision":sample.status.displayLayout.revision,"ecologyWrites":false,"remainingMs":2000}
	var tiled=Adapter.new()
	check(tiled.ingest(tile_packet,scope,120.0,20000),"tile marker accepted")
	var camera:Dictionary=tiled.tile(20000,Rect2(0,0,440,460))
	check(not camera.is_empty(),"matching active tile geometry")
	if not camera.is_empty():
		check(Adapter.tile_point(camera,Vector2(640,360)).is_equal_approx(Vector2(220,230)),"real resident center maps to tile center")
		var scene_matrix:Transform2D=Adapter.tile_scene_matrix(camera)
		check((scene_matrix*Vector2(1280,720)).is_equal_approx(camera.canvas.end),"full scene maps to calibrated active edge")
		check((scene_matrix*Vector2(640,360)).is_equal_approx(Adapter.tile_point(camera,Vector2(640,360))),"scene and creature centers coincide")
		check(not is_equal_approx(scene_matrix.x.length(),scene_matrix.y.length()),"mixed aspect scene mapping separate from uniform sprite scale")
		check(tiled.current_layout(20000).revision==tile_packet.status.displayTile.revision,"exact calibration revision retained for frame evidence")
		check(is_equal_approx(float(camera.scale),1000.0/1280.0),"common global world scale")
		check(Adapter.tile_water_color(camera.physical.position.y/float(camera.extent.y))==Adapter.tile_water_color(0.02/0.5),"continuous global depth field")
	check(tiled.tile(20000,Rect2(0,0,1280,720)).is_empty(),"aspect mismatch rejects tile")
	check(tiled.tile(22000,Rect2(0,0,440,460)).is_empty(),"tile lease expires independently")
	check(not tiled.current_layout(22000).is_empty(),"expired tile retains atlas observation")
	tile_packet.publishedAt=121
	tile_packet.status.displayTile.revision="f".repeat(64)
	check(tiled.ingest(tile_packet,scope,121.0,23000) and tiled.tile(23000,Rect2(0,0,440,460)).is_empty(),"mismatched calibration denies tile")
	var missing:Dictionary=sample.duplicate(true)
	missing.publishedAt=122
	missing.status.displayLayout.screens[1].peer="f".repeat(64)
	check(calibrated.ingest(missing,scope,122.0,22000),"unknown layout peer fallback")
	check(calibrated.current_layout(22000).is_empty(),"reject foreign layout peer")
	var entrance=Adapter.new()
	check(entrance.ingest(packet(300,1,1,12),scope,300.0,30000),"edge arrival")
	check(entrance.projections(30000)[0].alpha==0.0,"edge starts transparent")
	check(is_equal_approx(entrance.projections(30175)[0].alpha,0.5),"edge bounded fade")
	check(entrance.ingest(packet(300.2,2,2,24),scope,300.2,30200),"edge new revision")
	check(entrance.projections(30350)[0].alpha==1.0,"new frame does not restart fade")
	var revoked:Dictionary=packet(301,3,3,24)
	revoked.status.members=0
	revoked.status.projections=[]
	check(entrance.ingest(revoked,scope,301.0,31000),"edge peer leaves")
	check(entrance.projections(31000).is_empty(),"departure clears without ghost")
	check(entrance.ingest(packet(302,4,4,100),scope,302.0,32000),"interior sample")
	check(entrance.projections(32000)[0].alpha==1.0,"interior never invents edge entrance")
	var seam_regions:Dictionary={"local":Rect2(0,0,400,400),"remote":Rect2(420,0,400,400)}
	var local_samples:Array=[{"species":"atlantic_herring","school":true,"position":Vector2(1250,360)}]
	var remote_samples:Array=[{"peer":"remote","species":"atlantic_herring","position":Vector2(20,370),"alpha":0.5}]
	var links:Array[Dictionary]=Adapter.boundary_school_links(seam_regions,"local",local_samples,remote_samples)
	check(links.size()==1 and links[0].ecologyWrites==false and links[0].alpha==0.5,"bounded same-species seam cue")
	remote_samples[0].position=Vector2(20,700)
	check(Adapter.boundary_school_links(seam_regions,"local",local_samples,remote_samples).is_empty(),"no distant edge link")
	remote_samples[0].position=Vector2(20,370)
	local_samples[0].school=false
	check(Adapter.boundary_school_links(seam_regions,"local",local_samples,remote_samples).is_empty(),"non-schooling sample excluded")
	local_samples[0].school=true
	seam_regions.remote=Rect2(700,0,400,400)
	check(Adapter.boundary_school_links(seam_regions,"local",local_samples,remote_samples).is_empty(),"no remote gap bridge")
	# Actual calibrated chassis may have a wide bezel. Only explicit
	# seam evidence permits that link; invalid evidence fails closed.
	var exact:Dictionary=sample.duplicate(true)
	exact.status.displaySeams={"version":1,"revision":exact.status.displayLayout.revision,
		"edges":[{"first":local_peer,"second":remote_peer,"axis":"horizontal","span":[0.02,0.48]}]}
	var exact_adapter=Adapter.new()
	check(exact_adapter.ingest(exact,scope,120.0,20000),"exact calibrated seam mailbox")
	var exact_atlas:Dictionary=exact_adapter.atlas(20000,Rect2(0,0,1000,500))
	check(exact_atlas.get("seams",[]).size()==1,"validated horizontal seam")
	seam_regions.remote=Rect2(700,0,400,400)
	check(Adapter.boundary_school_links(seam_regions,"local",local_samples,remote_samples,[{"first":"local","second":"remote","axis":"horizontal"}]).size()==1,"explicit chassis seam supports wide bezel")
	check(Adapter.boundary_school_links(seam_regions,"local",local_samples,remote_samples,[]).is_empty(),"no guessed link with empty calibrated seam list")
	exact.publishedAt=121
	exact.status.displaySeams.revision="f".repeat(64)
	check(exact_adapter.ingest(exact,scope,121.0,21000),"invalid seam does not remove observations")
	check(exact_adapter.atlas(21000,Rect2(0,0,1000,500)).get("seams",[]).is_empty(),"wrong seam revision rejected")
	seam_regions.remote=Rect2(0,420,400,400)
	local_samples[0].position=Vector2(640,700)
	remote_samples[0].position=Vector2(650,20)
	var vertical_seams:Array=[{"first":"local","second":"remote","axis":"vertical"}]
	check(Adapter.boundary_school_links(seam_regions,"local",local_samples,remote_samples,vertical_seams).size()==1,"vertical facing school observation cue")
	remote_samples[0].position=Vector2(1050,20)
	check(Adapter.boundary_school_links(seam_regions,"local",local_samples,remote_samples,vertical_seams).is_empty(),"vertical cue preserves cross-axis proximity")
	var controlled=Adapter.new()
	var before_pause:Dictionary=packet(400,1,1,100)
	before_pause.status.controlRevision=0
	check(controlled.ingest(before_pause,scope,400.0,40000,0),"current owner revision")
	check(controlled.projections(40000).size()==1,"current revision visible")
	check(not controlled.ingest(before_pause,scope,400.1,40100,-2),"paused or invalid latch rejects frame")
	check(controlled.projections(40100).is_empty(),"pause hides projection")
	check(not controlled.ingest(before_pause,scope,400.2,40200,2),"fast resume rejects prior revision")
	check(not controlled.ingest(packet(400.3,2,2,150),scope,400.3,40300,2),"missing revision fails closed")
	var after_resume:Dictionary=packet(400.4,1,1,250)
	after_resume.status.controlRevision=2
	check(controlled.ingest(after_resume,scope,400.4,40400,2),"new owner revision accepted")
	check(controlled.projections(40400).size()==1 and controlled.projections(40400)[0].position.x==250.0,"no interpolation from revoked projection")
	check(not controlled.ingest(before_pause,scope,400.5,40500,2),"old mailbox cannot return")
	check(controlled.projections(40500).is_empty(),"old mailbox leaves no ghost")
	print("SHARED render-only observation: ", "PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
