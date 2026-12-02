extends SceneTree
const Contract=preload("res://render/display_contract.gd")
const Observation=preload("res://render/observation_window.gd")
var failures:=0
func check(condition:bool,label:String) -> void:
	if not condition:
		failures+=1
		push_error(label)
func _initialize() -> void:
	var ocean=Observation.new()
	check(ocean.configure(Vector2(800,400),2.0),"camera configuration")
	var before:Rect2=ocean.bounds()
	for size in [Vector2(480,320),Vector2(800,480),Vector2(1024,600),Vector2(1280,720),Vector2(1920,1080),Vector2(2560,1080),Vector2(1080,1920),Vector2(3840,2160)]:
		var fit:Rect2=Contract.fit_rect(size)
		check(is_equal_approx(fit.size.x/fit.size.y,1280.0/720.0),"aspect "+str(size))
		check(Rect2(Vector2.ZERO,size).encloses(fit),"bounds "+str(size))
		for p in [Vector2(0,0),Vector2(640,360),Vector2(1279,719)]:
			var roundtrip:Vector2=Contract.output_to_canvas(Contract.canvas_to_output(p,size),size)
			check(roundtrip.distance_to(p)<0.01,"roundtrip "+str(size))
		check(Contract.output_to_canvas(Vector2(-1,-1),size)==Vector2(-1,-1),"outside rejection")
		for orientation in [0,1,2]:
			var safe:Rect2=Contract.safe_canvas(size,orientation)
			var hud:Dictionary=Contract.hud_rects(size,orientation)
			check(Rect2(Vector2.ZERO,Vector2(1280,720)).encloses(safe),"safe canvas")
			for key in ["pair","reset","modal","confirm","debug"]:
				check(safe.encloses(hud[key]),"safe HUD "+key+" "+str(size)+" "+str(orientation))
			check(hud.modal.encloses(hud.confirm),"confirm within modal")
			check(not hud.debug.intersects(hud.pair),"debug and pairing must not overlap")
			var controls:Dictionary=Contract.observe_controls(size,orientation)
			var oriented:Vector2=size if orientation==0 else Vector2(size.y,size.x)
			var ratio:float=Contract.fit_rect(oriented).size.x/1280.0
			if size==Vector2(480,320) and orientation==0:
				check(controls.size()==7 and controls.has("child") and controls.has("album"),"480x320 observation touch controls")
			var map_rect:Rect2=Contract.observe_map(size,orientation)
			if size==Vector2(480,320) and orientation==0:
				check(map_rect.has_area(),"480x320 map available")
			if map_rect.has_area():
				check(safe.encloses(map_rect) and not map_rect.intersects(hud.pair) and not map_rect.intersects(hud.reset),"safe map")
			for key in controls:
				var rect:Rect2=controls[key]
				check(not map_rect.has_area() or not rect.intersects(map_rect),"map avoids controls")
				check(safe.encloses(rect) and rect.size.x*ratio>=43.99 and rect.size.y*ratio>=43.99,"touch safe size "+key)
				check(not rect.intersects(hud.pair) and not rect.intersects(hud.reset),"touch avoids pairing "+key)
				for other in controls:
					if key!=other:
						check(not rect.intersects(controls[other]),"touch no overlap")
		for orientation in [0,1,2]:
			var angle:=0.0 if orientation==0 else PI*0.5 if orientation==1 else -PI*0.5
			var transform:=Transform2D(angle,Vector2.ONE*0.5,0.0,size*0.5)
			var local:Rect2=Contract.local_visible_rect(Rect2(Vector2.ZERO,size),transform)
			check(local.has_area(),"rotated extent")
			check((transform.affine_inverse()*(transform*Vector2(640,360))).distance_to(Vector2(640,360))<0.01,"rotated touch roundtrip")
		check(ocean.bounds()==before,"observation unchanged")
	check(not Contract.fit_rect(Vector2.ZERO).has_area(),"invalid size")
	var camera=Observation.new()
	var residents:Array=[{"uuid":"a","pos":Vector2(500,300),"name":"same"},{"uuid":"b","pos":Vector2(800,400),"name":"same"}]
	var original:Array=residents.duplicate(true)
	check(camera.nearest(residents,Vector2(810,400))=="b","nearest uses UUID")
	check(camera.follow("b"),"follow begins")
	camera.sample(residents,0.1)
	check(camera.mode=="follow" and camera.target_uuid=="b" and camera.zoom==2.0,"UUID follow")
	check(camera.bounds().position.x>=0 and camera.bounds().end.x<=1280,"follow clamped")
	var expected_visible:int=0
	for row in residents:
		if camera.visible(row.pos):
			expected_visible+=1
	check(camera.overview().visibleCount==expected_visible,"readback counts match published camera")
	camera.offer_event({"type":"creature.life.death","uuid":"b"})
	check(camera.mode=="manual" and camera.status=="dead","explicit death stops following")
	camera.follow("missing")
	camera.sample(residents,0.1)
	check(camera.mode=="manual" and camera.status=="unavailable","absence not fabricated death")
	camera.automatic()
	camera.offer_event({"type":"creature.eco.strike","uuid":"a","position":Vector2(500,300)})
	camera.sample(residents,0.1)
	check(camera.target_uuid.is_empty(),"director whitelist")
	camera.offer_event({"type":"creature.life.birth","uuid":"b","position":Vector2(800,400)})
	camera.offer_event({"type":"creature.life.courtship","uuid":"a","position":Vector2(500,300)})
	camera.sample(residents,0.1)
	check(camera.target_uuid=="b" and camera.status=="tracking","director priority")
	camera.offer_event({"type":"creature.life.birth","uuid":"a","position":Vector2(500,300)})
	camera.sample(residents,0.1)
	check(camera.target_uuid=="b","director cooldown")
	camera.manual()
	camera.sample(residents,0.1)
	check(camera.mode=="manual" and camera.pending.is_empty(),"manual priority")
	var kid=Observation.new()
	kid.automatic()
	kid.offer_event({"type":"creature.territory.claim","uuid":"a","position":Vector2(500,300)})
	check(not kid.pending.is_empty(),"unfiltered territory shot queued")
	kid.set_child_filter(true)
	check(kid.pending.is_empty() and not kid.allows_decoration("creature.eco.strike"),"child filter removes hidden pending shot")
	check(not kid.allows_decoration("creature.life.death") and kid.allows_decoration("creature.life.birth"),"child decoration allowlist")
	kid.offer_event({"type":"creature.life.courtship","uuid":"a","position":Vector2(500,300)})
	kid.sample(residents,0.1)
	check(kid.target_uuid.is_empty(),"child filter blocks courtship shot")
	kid.offer_event({"type":"creature.life.birth","uuid":"b","position":Vector2(800,400)})
	kid.sample(residents,0.1)
	check(kid.target_uuid=="b","child filter preserves birth shot")
	kid.offer_event({"type":"creature.life.death","uuid":"b"})
	check(kid.target_uuid.is_empty() and kid.status=="dead","child filter retains factual death exit")
	kid.set_child_filter(false)
	kid.automatic()
	kid.offer_event({"type":"creature.territory.claim","uuid":"a","position":Vector2(500,300)})
	kid.sample(residents,0.1)
	check(kid.target_uuid=="a","normal shot restored")
	kid.set_child_filter(true)
	check(kid.target_uuid.is_empty() and kid.status=="waiting","active hidden shot ends")
	kid.follow("a")
	kid.set_child_filter(false)
	check(kid.mode=="follow" and kid.target_uuid=="a","manual follow unaffected")
	check(residents==original,"observation never mutates input roster")
	check(camera.overview().totalCount==2 and not camera.overview().has("uuid"),"bounded public readback")
	var scope={"worldId":"legacy","worldEpoch":9}
	var remote={"version":1,"worldId":"legacy","worldEpoch":9,"enginePid":7,"issuedAt":100.0,"mode":"auto"}
	check(camera.remote_command(remote,scope,7,101.0,99.0,residents) and camera.mode=="auto","scoped remote presentation command")
	check(not camera.remote_command(remote,scope,7,104.0,99.0,residents),"expired camera")
	check(not camera.remote_command(remote,scope,8,101.0,99.0,residents),"wrong renderer")
	check(not camera.remote_command(remote,scope,7,101.0,100.5,residents),"local input supersedes queued camera")
	check(not camera.remote_command(remote,{"worldId":"legacy","worldEpoch":10},7,101.0,99.0,residents),"old world epoch")
	var policy={"enabled":true,"startMinute":1320,"endMinute":420,"percent":35}
	check(is_equal_approx(Observation.night_dim(policy,0),0.65) and is_equal_approx(Observation.night_dim(policy,1320),0.65),"midnight dim window")
	check(Observation.night_dim(policy,420)==0.0 and Observation.night_dim(policy,720)==0.0,"daylight display clear")
	policy.percent=0
	check(Observation.night_dim(policy,0)==0.0,"invalid brightness fail open")
	check(residents==original,"remote presentation never mutates roster")
	var map_rows:Array=residents.duplicate(true)
	map_rows.append({"uuid":"outside","pos":Vector2(-5,200)})
	var grid:Dictionary=camera.distribution(map_rows)
	var sum:int=0
	for count in grid.cells:
		sum+=count
	check(sum==2 and grid.outside==1 and grid.total==3,"map preserves all count and outside margin")
	var map_rect:Rect2=Contract.observe_map(Vector2(480,320))
	var before_jump:Array=map_rows.duplicate(true)
	check(camera.map_jump(map_rect.position+map_rect.size*Vector2(0.75,0.5),map_rect),"map jump accepted")
	check(camera.mode=="manual" and camera.zoom>=2.0 and is_equal_approx(camera.center.x,960.0),"map jump changes camera only")
	check(not camera.map_jump(Vector2(-1,-1),map_rect) and map_rows==before_jump,"map outside rejection and no mutation")
	camera.follow("a")
	map_rows[0].pos=Vector2(100,300)
	camera.sample(map_rows,0.1)
	map_rows[0].pos=Vector2(1180,300)
	camera.sample(map_rows,0.1)
	check(camera.target_uuid=="a" and camera.mode=="follow","same UUID across display regions")
	# Exercise the real regional membership index, not the observation heatmap.
	var region=preload("res://core/region_index.gd").new()
	var region_rows:Array=[{"uuid":"crossing","pos":Vector2(319,239)}]
	check(region.sync(region_rows),"initial spatial membership")
	var baseline:Dictionary=region.migration_batch()
	var crossing=Observation.new()
	crossing.follow("crossing")
	crossing.sample(region_rows,0.1)
	region_rows[0].pos=Vector2(321,241)
	check(region.sync(region_rows),"committed spatial crossing")
	var batch:Dictionary=region.migration_batch(baseline.revision,baseline.epoch)
	crossing.sample(region_rows,0.1)
	check(not batch.reset and batch.items.size()==1 and batch.items[0].uuid=="crossing" and batch.items[0]["from"]!=batch.items[0]["to"],"real regional index crossing")
	check(crossing.mode=="follow" and crossing.target_uuid=="crossing","same UUID survives spatial partition change")
	crossing.suspend_presentation()
	check(crossing.mode=="follow" and crossing.target_uuid=="crossing","follow survives display sleep")
	crossing.offer_event({"type":"creature.life.death","uuid":"crossing"})
	check(crossing.status=="dead" and crossing.target_uuid.is_empty(),"factual death while suspended")
	crossing.automatic()
	crossing.offer_event({"type":"creature.life.birth","uuid":"crossing","position":Vector2(321,241)})
	crossing.suspend_presentation()
	check(crossing.pending.is_empty() and crossing.status=="waiting","sleep discards stale director shot")
	print("DISPLAY geometry failures: ",failures)
	if failures==0:
		print("DISPLAY geometry: PASS")
	quit(0 if failures==0 else 1)
