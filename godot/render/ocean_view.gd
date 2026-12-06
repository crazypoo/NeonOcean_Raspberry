extends Node2D
const Simulation = preload("res://core/ocean_simulation.gd")
const SIZE := Vector2(1280, 720)
const BG := Color("#02070c")
var sim = Simulation.new()
const Pipeline=preload("res://core/sim_pipeline.gd")
var pipeline=Pipeline.new()
var async_sim:=false
var render_world
var scheduled_steps:=0
var maintenance_debt:=0.0
const FeedingIPC = preload("res://core/feeding_ipc.gd")
var feeding_ipc = FeedingIPC.new()
const ResourceCatalog = preload("res://core/resource_catalog.gd")
var resource_catalog = ResourceCatalog.new()
const SceneEngine = preload("res://core/scene_engine.gd")
var scenes = SceneEngine.new()
const Persistence=preload("res://core/persistence.gd")
var persistence=Persistence.new()
var initialized:=false
var bootstrap_timer:=0.0
const Quality=preload("res://core/quality_controller.gd")
var quality=Quality.new()
const CreatureCache=preload("res://render/creature_cache.gd")
const Geometry=preload("res://render/creature_geometry.gd")
var creature_cache=CreatureCache.new()
var geometry=Geometry.new()
const DecorGeometry=preload("res://render/decoration_geometry.gd")
const DecorTextures=preload("res://render/decoration_textures.gd")
var decor_geometry=DecorGeometry.new()
var decor_textures=DecorTextures.new()
var previous_frame_us:=0
const FrameStats=preload("res://render/frame_stats.gd")
var frame_stats=FrameStats.new()
var cached_renderer:=true
const AmbientBatch=preload("res://render/ambient_batch.gd")
var ambient=AmbientBatch.new()
var ambient_ready:=false
const SpriteBatch=preload("res://render/sprite_batch.gd")
var sprite_batch=SpriteBatch.new()
var batch_creatures:=false
const WeedLayer=preload("res://render/weed_layer.gd")
var weed_layer: Node2D
const WaterBackground=preload("res://render/water_background.gd")
var water_background: Node2D
var internal_scale:=1.0
var publish_us:=0
var omitted_visual_events:=0
const DynamicScale=preload("res://render/dynamic_scale.gd")
var dynamic_scale=DynamicScale.new()
var dynamic_scale_enabled:=false
var graphics_revision: int=0
var ecology_revision: int=0
var combat_revision: int=0
var ecology_poll_timer:=0.0
var group_motion_timer:=0.0
var graphics_timer:=0.0
const BackgroundRuntime=preload("res://core/background_runtime.gd")
var background_runtime=BackgroundRuntime.new()
var live_switch:Dictionary={}
var switch_target
var switch_phase:String=""
var frame_world:Dictionary={}
var draw_world:Dictionary={}
var scope_cache:Dictionary={}
var scope_refresh_at:int=0
var ecology_root_override:String=""
var presentation_revision:=0
var presentation_aspect:=0
var presentation_orientation:=0
var presentation_applied:=false
var presentation_geometry_key:=""
var presentation_draw_key:=""
var presentation_frame_key:=""
var presentation_renderable:=false
var render_suspended:=false
var previous_render_loop:=true
var requested_quality: int=0
var requested_scale:=1.0
var ceiling_width:=0
var ceiling_revision:=0
var requested_dynamic:=false
var requested_atlas:=false
var base_cache_stride:=1
var memory_level:=0
var memory_available_kib: int=-1
var memory_total_kib: int=0
var memory_swap_kib: int=0
var resource_level:=0
var thermal_cache_counter:=0
var thermal_level:=0
var temperature_tenths: int=-32768
var throttled_flags:=0
var graphics_configured:=false
var last_tick_positions: Dictionary={}
var current_tick_positions: Dictionary={}
var visual_positions: Dictionary={}
var interpolate_motion:=true
const Observation=preload("res://render/observation_window.gd")
const SharedObservation=preload("res://render/shared_observation.gd")
var shared_observation=SharedObservation.new()
var shared_panel_enabled:bool=false
var shared_atlas_enabled:bool=false
var shared_tile_enabled:bool=false
var shared_tile_camera:Dictionary={}
var shared_tile_drawn:Dictionary={}
var shared_tile_presented:Dictionary={}
var shared_panel_rect:=Rect2()
const DisplayContract=preload("res://render/display_contract.gd")
const RenderLOD=preload("res://render/scale_render_lod.gd")
var observation=Observation.new()
var observation_timer:=0.0
var observe_last_remote:String=""
var observe_access_request:String=""
var observe_access_result:String=""
var observe_local_at:float=0.0
var observe_night_dim:float=0.0
var observe_map_open:bool=false
var observe_map_data:Dictionary={}
var observe_pending_frame:Dictionary={}
var observe_drawn_request:Dictionary={}
const ObservationAlbum=preload("res://render/observation_album.gd")
var observation_album=ObservationAlbum.new()
var album_draw_meta:Dictionary={}
var album_browser_open:bool=false
var album_browser_scope:Dictionary={}
var album_browser_worker:Thread
var album_browser_page:Dictionary={}
var album_browser_timeline:Dictionary={}
var album_browser_texture:ImageTexture
var album_private_frame:bool=false
var album_draw_private:bool=false
var album_public_drawn:bool=false
var observe_keyboard_mode:bool=false
var observe_focus_key:String=""
var album_focus_index:int=1
var album_browser_started_us:int=0
var album_browser_last_us:int=0
var album_browser_max_us:int=0
var album_browser_reads:int=0
var album_browser_ready:int=0
var render_lod=RenderLOD.new()
var runtime_dir: String=""
const LiveCapture = preload("res://render/liveview_capture.gd")
var live_capture = LiveCapture.new()
var heartbeat_timer:=0.0
var quitting:=false
var pairing: Dictionary={}
var pairing_timer:=0.0
var decoration_cache: Array=[]
var decoration_key: String=""
var accumulator: float = 0.0
var dropped_sim_seconds:=0.0
var dropped_frame_seconds:=0.0
var dropped_worker_seconds:=0.0
var uninitialized_seconds:=0.0
var completed_sim_steps:=0
var sim_frame_us:=0
var draw_us:=0
var steps_per_frame:=2
var sim_budget_us:=10000
var visual_time: float = 0.0
var expressions: Array[Dictionary] = []
var debug_visible: bool = false
var territory_visible: bool = false
var scale_mode: int = 0
const SCALE_NAMES := ["balanced", "emphasized", "compact"]

func _ready() -> void:
	# Managed persistent installations start empty; standalone developer previews
	# retain the old demo behavior and never create a persistent world.
	if not sim.setup(42,OS.get_environment("NEONOCEAN_WORLD_ROOT").is_empty()):
		push_error("Invalid bundled species catalog")
		get_tree().quit(1)
		return
	async_sim=OS.get_environment("NEONOCEAN_ASYNC_SIM")=="1"
	if async_sim:
		pipeline.start(sim)
	else:
		sim.ocean_event.connect(_on_event)
	Engine.max_fps = 60
	feeding_ipc.start(sim)
	feeding_ipc.persistence=persistence
	resource_catalog.start(sim)
	scenes.start(sim)
	if not persistence.start(sim,scenes):
		push_error("World recovery failed; refusing to replace saved world")
		get_tree().quit(1)
		return
	if persistence.restored:
		# Saved installed definitions are not current authorization. Fail closed
		# for new admissions if the live registry is missing or malformed.
		sim.apply_installed_species({})
		resource_catalog.revision=-1
		resource_catalog.refresh()
	poll_ecology()
	initialized=true
	if DisplayServer.get_name()!="headless":
		RenderingServer.frame_post_draw.connect(_presentation_frame_drawn,Object.CONNECT_DEFERRED)
	render_world=pipeline.snapshot() if async_sim else sim
	cached_renderer=OS.get_environment("NEONOCEAN_RENDERER")!="vector" and DisplayServer.get_name()!="headless"
	base_cache_stride=2 if OS.get_environment("NEONOCEAN_LOW_MEMORY")=="1" else 1
	var stride_setting:=OS.get_environment("NEONOCEAN_CACHE_STRIDE")
	if stride_setting.is_valid_int():
		base_cache_stride=clampi(int(stride_setting),1,4)
	creature_cache.frame_stride=base_cache_stride
	requested_atlas=OS.get_environment("NEONOCEAN_ATLAS")!="0"
	if DisplayServer.get_name()!="headless":
		water_background=WaterBackground.new()
		add_child(water_background)
	if cached_renderer:
		ambient_ready=ambient.prepare()
		creature_cache.atlas_enabled=requested_atlas
		batch_creatures=OS.get_environment("NEONOCEAN_BATCH_CREATURES")!="0" and not creature_cache.atlas_enabled
		if OS.get_environment("NEONOCEAN_GPU_WEEDS")!="0":
			weed_layer=WeedLayer.new()
			add_child(weed_layer)
	var pi_profile: bool=OS.get_environment("NEONOCEAN_PI_PROFILE")=="1"
	if pi_profile:
		internal_scale=0.5
		quality.tier=0
	# The resource profile is produced by the supervisor for both the physical
	# Pi and isolated low-memory runners.  It only changes presentation cadence;
	# the fixed ecology timestep remains unchanged.
	var resource_profile:=OS.get_environment("NEONOCEAN_RESOURCE_PROFILE")
	if resource_profile in ["ultra_lite","lite"]:
		quality.automatic=false
		quality.tier=0
	var scale_setting:=OS.get_environment("NEONOCEAN_INTERNAL_SCALE")
	if scale_setting.is_valid_float():
		internal_scale=clampf(float(scale_setting),0.375,1.0)
	dynamic_scale_enabled=OS.get_environment("NEONOCEAN_DYNAMIC_SCALE")!="0" and DisplayServer.get_name()!="headless"
	dynamic_scale.maximum=internal_scale
	apply_internal_scale(internal_scale)
	interpolate_motion=OS.get_environment("NEONOCEAN_INTERPOLATE")!="0"
	render_lod.enabled=OS.get_environment("NEONOCEAN_SCALE_RENDER_LOD")!="0"
	runtime_dir=OS.get_environment("NEONOCEAN_RUNTIME_DIR")
	background_runtime.start(runtime_dir)
	if OS.get_environment("NEONOCEAN_QUALITY") in Quality.NAMES:
		quality.automatic=false
		quality.tier=Quality.NAMES.find(OS.get_environment("NEONOCEAN_QUALITY"))
	requested_quality=0 if quality.automatic else quality.tier+1
	requested_scale=internal_scale
	requested_dynamic=dynamic_scale_enabled
	poll_graphics()
	poll_presentation()
	if OS.get_environment("NEONOCEAN_FULLSCREEN")=="1" and DisplayServer.get_name()!="headless":
		DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_FULLSCREEN)
	scale_mode=int(scenes.visual.scale)
	var renderer_name: String=RenderingServer.get_video_adapter_name()
	print("NeonOcean renderer: ",renderer_name,"; internal scale: ",internal_scale,"; parallel neighbors: ",sim.parallel_neighbors,"; async sim: ",async_sim,"; native: ",sim.native_backend)
	if renderer_name.to_lower().contains("llvmpipe") or renderer_name.to_lower().contains("softpipe"):
		push_warning("Software GL detected; verify Mesa/V3D hardware acceleration")
	var budget:=OS.get_environment("NEONOCEAN_SIM_BUDGET_MS")
	if budget.is_valid_int():
		sim_budget_us=clampi(int(budget),4,30)*1000
	var steps_setting:=OS.get_environment("NEONOCEAN_STEPS_PER_FRAME")
	if steps_setting.is_valid_int():
		steps_per_frame=clampi(int(steps_setting),1,4)
	previous_frame_us=Time.get_ticks_usec()

func _process(delta: float) -> void:
	if not initialized:
		return
	observation_album.reap()
	poll_album_browser()
	var frame_now:=Time.get_ticks_usec()
	var wall_delta:=float(frame_now-previous_frame_us)/1000000.0
	previous_frame_us=frame_now
	if sim.world_ready and DisplayServer.get_name()!="headless" and not render_suspended:
		frame_stats.add(wall_delta*1000.0)
	if not runtime_dir.is_empty() and FileAccess.file_exists(runtime_dir.path_join("stop")):
		feeding_ipc.retire_scope()
		quitting=true
		get_tree().quit()
		return
	if switch_phase.is_empty() and frame_now>=scope_refresh_at:
		scope_refresh_at=frame_now+500000
		scope_cache=foreground_scope()
	if poll_live_switch():
		shared_observation.clear()
		shared_panel_rect=Rect2()
		queue_redraw()
		return
	pairing_timer+=delta
	if pairing_timer>=0.25 and not runtime_dir.is_empty():
		pairing_timer=0.0
		var pair_path:=runtime_dir.path_join("pairing.json")
		if FileAccess.file_exists(pair_path):
			var state=JSON.parse_string(FileAccess.get_file_as_string(pair_path))
			if state is Dictionary:
				pairing=state
	refresh_presentation_transform()
	graphics_timer+=wall_delta
	if graphics_timer>=0.5:
		graphics_timer=0.0
		poll_graphics()
		poll_presentation()
		poll_render_suspend()
		poll_observation_control()
		poll_observe_access()
		poll_shared_observation()
	thermal_cache_counter=(thermal_cache_counter+1)%4
	if not render_suspended and cached_renderer and not creature_cache.failed and (thermal_level<2 or thermal_cache_counter==0):
		creature_cache.build_one()
	quality.sample(wall_delta)
	if thermal_level>0 or memory_level>0:
		quality.tier=0
	if not render_suspended and dynamic_scale_enabled and thermal_level==0 and memory_level==0:
		var adjusted: float=dynamic_scale.sample(wall_delta,internal_scale,quality.target_fps(),float(draw_us+sim_frame_us)/1000.0)
		if not is_equal_approx(adjusted,internal_scale):
			apply_internal_scale(adjusted)
	Engine.max_fps=20 if thermal_level==2 else quality.target_fps()
	visual_time+=delta
	# Uninitialized time is not simulation debt or a performance loss.
	# Bootstrap occurs on this thread; only time after readiness may advance it.
	if not sim.world_ready:
		uninitialized_seconds+=accumulator+wall_delta
		accumulator=0.0
	else:
		# Bounded catch-up independent of the render quality tier.
		var debt: float=accumulator+wall_delta
		accumulator=minf(debt,Simulation.STEP*6.0)
		var lost:float=maxf(0.0,debt-accumulator)
		dropped_frame_seconds+=lost
		dropped_sim_seconds+=lost
	maintenance_debt+=wall_delta
	if async_sim:
		finish_async()
	if not async_sim or not pipeline.busy():
		ecology_poll_timer+=maintenance_debt
		if ecology_poll_timer>=0.5:
			ecology_poll_timer=0.0
			poll_ecology()
		feeding_ipc.poll()
		if persistence.failed:
			push_error("World persistence uncertain; stopping without another save")
			get_tree().quit(1)
			return
		bootstrap_timer+=maintenance_debt
		if not sim.world_ready and persistence.enabled and bootstrap_timer>=0.5:
			bootstrap_timer=0.0
			var request_path:String=persistence.root.path_join("bootstrap-request.json")
			if FileAccess.file_exists(request_path):
				var record:=scenes.read_json(request_path,4096)
				if not persistence.initialize_world(record):
					push_error("Bootstrap failed; refusing to replace or run an uncertain world")
					get_tree().quit(1)
					return
				render_world=pipeline.snapshot() if async_sim else sim
		resource_catalog.poll(maintenance_debt)
		var before: Dictionary=scenes.visual
		scenes.poll(maintenance_debt)
		if before!=scenes.visual:
			scale_mode=int(scenes.visual.scale)
		var shared_revision:int=persistence.shared_v2_revision
		persistence.poll(maintenance_debt)
		if persistence.failed:
			push_error("Shared frame persistence uncertain; stopping without another save")
			get_tree().quit(1)
			return
		if persistence.shared_v2_revision!=shared_revision:
			# Publish the committed roster before dispatching another tick.
			# Never render/interpolate the departed resident from an old frame.
			if async_sim:
				var old_render:Dictionary=render_world
				render_world=pipeline.snapshot()
				pipeline.recycle(old_render)
			else:
				render_world=sim
			last_tick_positions.clear()
			current_tick_positions.clear()
			visual_positions.clear()
			capture_positions(render_world.creatures)
			queue_redraw()
		# Owner thread only, after any committed snapshot adoption and
		# before synchronous ticks or the next async dispatch.
		group_motion_timer+=maintenance_debt
		if group_motion_timer>=0.5 or persistence.shared_v2_revision!=shared_revision:
			group_motion_timer=0.0
			poll_group_motion()
		maintenance_debt=0.0
		if not sim.world_ready:
			uninitialized_seconds+=accumulator
			accumulator=0.0
		elif async_sim:
			if accumulator>=Simulation.STEP:
				scheduled_steps=mini(steps_per_frame,int(floor(accumulator/Simulation.STEP)))
				accumulator-=float(scheduled_steps)*Simulation.STEP
				pipeline.dispatch(scheduled_steps,sim_budget_us)
		else:
			var started:=Time.get_ticks_usec()
			var steps:=0
			while accumulator>=Simulation.STEP and steps<steps_per_frame:
				sim.tick()
				capture_positions(sim.creatures)
				accumulator-=Simulation.STEP
				steps+=1
				completed_sim_steps+=1
				if Time.get_ticks_usec()-started>=sim_budget_us:
					break
			sim_frame_us=Time.get_ticks_usec()-started
	if not async_sim and sim.world_ready:
		background_runtime.tick(frame_now,thermal_level==0 and memory_level==0 and accumulator<Simulation.STEP,maxi(0,mini(12000,sim_budget_us-sim_frame_us)),persistence.worker==null,mini(12000,sim_budget_us))
	if render_suspended:
		live_capture.reap_worker()
		# Simulation, IPC and persistence above remain on the same owner.
		heartbeat_timer+=wall_delta
		if heartbeat_timer>=2.0 and not runtime_dir.is_empty():
			heartbeat_timer=0.0
			write_health()
		return
	if interpolate_motion:
		visual_positions.clear()
		var alpha:=clampf(accumulator/Simulation.STEP,0.0,1.0)
		for c in render_world.creatures:
			var now: Vector2=c.pos
			var prev: Vector2=last_tick_positions.get(c.uuid,now)
			visual_positions[c.uuid]=Observation.interpolated(prev,now,alpha)
	else:
		visual_positions.clear()
	# Bounded render-only sampling, at most ten times per wall second.
	observation_timer+=wall_delta
	if observation_timer>=0.1:
		observation.sample(render_world.creatures,observation_timer)
		if observe_map_open:
			observe_map_data=observation.distribution(render_world.creatures)
		observation_timer=0.0
	if water_background!=null:
		water_background.update_water(DisplayContract.local_visible_rect(get_viewport().get_visible_rect(),get_global_transform()),scenes.background())
	if ambient_ready:
		ambient.update(ceili(float(scenes.visual.get("bubbles",24))*quality.density()),visual_time)
	if weed_layer!=null:
		weed_layer.transform=observation.matrix()
		weed_layer.update_scene(scenes.background(),ceili(float(scenes.visual.get("seaweed",16))*quality.density()),quality.tier,visual_time)
	for event in expressions:
		event.age += delta
	expressions = expressions.filter(func(e: Dictionary) -> bool: return float(e.age) < float(e.get("duration",1.6)))
	var key: String=str(scenes.last_key)+JSON.stringify(scenes.preview)
	if key!=decoration_key:
		decoration_key=key
		decoration_cache=scenes.decorations()
	heartbeat_timer+=wall_delta
	if heartbeat_timer>=2.0 and not runtime_dir.is_empty():
		heartbeat_timer=0.0
		write_health()
	queue_redraw()
	if OS.get_environment("NEONOCEAN_LIVE_CAPTURE") == "1":
		live_capture.poll(runtime_dir, get_viewport(), live_capture_safe(), live_capture_safe)

func switch_manifest() -> Dictionary:
	var master:=OS.get_environment("NEONOCEAN_WORLD_MASTER")
	if master.is_empty():
		return {}
	var file:=FileAccess.open(master.path_join("worlds-v1.json"),FileAccess.READ)
	if file==null or file.get_length()>32768:
		return {}
	var raw:Variant=JSON.parse_string(file.get_as_text())
	file.close()
	return raw if raw is Dictionary else {}

func foreground_scope() -> Dictionary:
	var manifest:=switch_manifest()
	if manifest.get("active")!=feeding_ipc.bound_world or manifest.get("pending")!=null or (manifest.get("last") is Dictionary and manifest.last.get("state")=="activating"):
		return {}
	return {"worldId":feeding_ipc.bound_world,"worldEpoch":int(manifest.get("activationEpoch",manifest.get("revision",0)))}

func switch_ack(cmd:Dictionary,ok:bool,extra:Dictionary={}) -> void:
	var receipt:Dictionary={"version":1,"session":cmd.session,"nonce":cmd.nonce,"requestId":cmd.requestId,"source":cmd.source,"target":cmd.target,"phase":cmd.phase,"ok":ok}
	receipt.merge(extra,true)
	var path:=runtime_dir.path_join("live-switch-ack.tmp")
	var file:=FileAccess.open(path,FileAccess.WRITE)
	if file!=null:
		file.store_string(JSON.stringify(receipt))
		file.close()
		DirAccess.rename_absolute(path,runtime_dir.path_join("live-switch-ack.json"))

func poll_live_switch() -> bool:
	if OS.get_environment("NEONOCEAN_LIVE_WORLD_SWITCH")!="1" or background_runtime.session.is_empty() or async_sim:
		return false
	var file:=FileAccess.open(runtime_dir.path_join("live-switch.json"),FileAccess.READ)
	if file==null or file.get_length()>8192:
		return not switch_phase.is_empty()
	var raw:Variant=JSON.parse_string(file.get_as_text())
	file.close()
	if not raw is Dictionary or raw.get("version")!=1 or raw.get("session")!=background_runtime.session:
		return not switch_phase.is_empty()
	for key in ["nonce","requestId","source","target","phase"]:
		if not raw.get(key) is String or raw[key].is_empty():
			return not switch_phase.is_empty()
	var manifest:=switch_manifest()
	if raw.phase=="prepare" and switch_phase.is_empty():
		var pending:Variant=manifest.get("pending")
		if raw.source!=background_runtime.active or not pending is Dictionary or pending.get("op")!="world_switch" or pending.get("requestId")!=raw.requestId or pending.get("worldId")!=raw.target or manifest.get("revision")!=raw.get("revision") or not background_runtime.contexts.has(raw.target) or render_suspended or pairing.get("open",false) or pairing.get("resetPending",false) or OS.get_environment("NEONOCEAN_LIVE_CAPTURE")=="1":
			switch_ack(raw,false)
			return false
		var target=background_runtime.contexts[raw.target]
		if target.uncertain or target.status=="unavailable" or target.retirement_pending or target.store.root!=str(raw.get("targetRoots",{}).get("world","")) or persistence.root!=str(raw.get("sourceRoots",{}).get("world","")):
			switch_ack(raw,false)
			return false
		live_switch=raw.duplicate(true)
		switch_target=target
		switch_phase="prepare"
		feeding_ipc.retire_scope()
		sim.visitor_capacity.clear()
		frame_world.clear()
		draw_world.clear()
		scope_cache.clear()
		if water_background!=null: water_background.hide()
		if weed_layer!=null: weed_layer.hide()
		var ok:bool=persistence.flush() and target.flush()
		switch_ack(raw,ok,{"targetHead":target.store.fenced_head})
		return true
	if switch_phase.is_empty():
		return false
	for key in ["nonce","requestId","source","target"]:
		if raw[key]!=live_switch[key]:
			return true
	if raw.phase=="bind" and switch_phase=="prepare":
		var last:Variant=manifest.get("last")
		if manifest.get("active")!=raw.target or manifest.get("revision")!=raw.get("revision") or manifest.get("activationEpoch")!=raw.get("epoch") or not last is Dictionary or last.get("state")!="activating" or last.get("command",{}).get("requestId")!=raw.requestId or not raw.get("token") is String or raw.token.length()!=64 or raw.get("targetHead")!=switch_target.store.fenced_head or int(raw.get("sourceHead",0))<=0 or raw.get("sourceRoots")!=live_switch.get("sourceRoots") or raw.get("targetRoots")!=live_switch.get("targetRoots"):
			switch_ack(raw,false)
			return true
		var source=background_runtime.Context.new()
		source.world_id=raw.source
		source.sim=sim
		source.scenes=scenes
		source.store=persistence
		source.catalog=resource_catalog
		source.ecology_root=raw.sourceRoots.ecology
		source.status="ready"
		source.reason=""
		source.durable=true
		source.saved_tick=0
		source.store.strict_head=true
		source.store.fenced_head=int(raw.sourceHead)
		source.store.queued=false
		if not background_runtime.exchange(raw.target,source,raw.sourceRoots):
			switch_ack(raw,false)
			return true
		sim.ocean_event.disconnect(_on_event)
		if OS.get_environment("NEONOCEAN_BACKGROUND_STEERING_EXPERIMENT")=="1":
			source.sim.configure_background_steering(4)
		sim=switch_target.sim
		scenes=switch_target.scenes
		persistence=switch_target.store
		resource_catalog=switch_target.catalog
		persistence.strict_head=false
		persistence.queued=false
		sim.configure_background_steering(0)
		sim.renew_journal_scope()
		sim.ocean_event.connect(_on_event)
		for key in ["world","scene","ecology","ota"]:
			OS.set_environment("NEONOCEAN_"+key.to_upper()+"_ROOT",raw.targetRoots[key])
		OS.set_environment("NEONOCEAN_WORLD_ID",raw.target)
		OS.set_environment("NEONOCEAN_IPC_TOKEN",raw.token)
		ecology_root_override=raw.targetRoots.ecology
		feeding_ipc.start(sim,raw.target,raw.token)
		feeding_ipc.persistence=persistence
		render_world=sim
		expressions.clear()
		last_tick_positions.clear()
		current_tick_positions.clear()
		visual_positions.clear()
		observation=Observation.new()
		observe_map_open=false
		observe_map_data.clear()
		observe_pending_frame.clear()
		observe_drawn_request.clear()
		close_album_browser()
		observation_album.cancel()
		album_draw_meta.clear()
		var lod_enabled:bool=render_lod.enabled
		render_lod=RenderLOD.new()
		render_lod.enabled=lod_enabled
		creature_cache.clear_cache()
		sprite_batch=SpriteBatch.new()
		decoration_key=""
		decoration_cache=scenes.decorations()
		pairing.clear()
		scale_mode=int(scenes.visual.scale)
		ecology_revision=-1
		combat_revision=0
		accumulator=0.0
		maintenance_debt=0.0
		completed_sim_steps=0
		previous_frame_us=Time.get_ticks_usec()
		frame_stats=FrameStats.new()
		switch_phase="bind"
		switch_ack(raw,feeding_ipc.server.is_listening(),{"worldId":raw.target,"worldEpoch":int(raw.epoch)})
		return true
	if raw.phase=="verify" and switch_phase=="bind":
		var last:Variant=manifest.get("last")
		if manifest.get("active")!=raw.target or manifest.get("revision")!=raw.get("revision") or manifest.get("activationEpoch")!=raw.get("epoch") or not last is Dictionary or last.get("state")!="activating" or last.get("command",{}).get("requestId")!=raw.requestId or DisplayServer.get_name()=="headless":
			switch_ack(raw,false)
			return true
		scope_cache={"worldId":raw.target,"worldEpoch":int(raw.epoch)}
		frame_world.clear()
		draw_world.clear()
		update_switch_layers()
		switch_phase="verify_frame"
		return true
	if raw.phase=="verify" and switch_phase=="verify_frame":
		if manifest.get("active")==raw.target and manifest.get("activationEpoch")==raw.get("epoch") and frame_world=={"worldId":raw.target,"worldEpoch":int(raw.epoch)}:
			switch_phase="verified"
			switch_ack(raw,true,{"frameWorldScope":frame_world.duplicate(true)})
		return true
	if raw.phase=="release" and switch_phase in ["bind","verified"]:
		var last:Variant=manifest.get("last")
		if manifest.get("active")!=raw.target or manifest.get("revision")!=raw.get("revision") or manifest.get("activationEpoch")!=raw.get("epoch") or not last is Dictionary or last.get("state")!="completed" or last.get("command",{}).get("requestId")!=raw.requestId:
			switch_ack(raw,false)
			return true
		var plan:Dictionary=background_runtime.plan()
		if not background_runtime.accept_plan(plan):
			switch_ack(raw,false)
			return true
		background_runtime.update_plan(false,false)
		scope_cache=foreground_scope()
		if scope_cache!={"worldId":raw.target,"worldEpoch":int(raw.epoch)}:
			switch_ack(raw,false)
			return true
		frame_world.clear()
		draw_world.clear()
		update_switch_layers()
		if raw.get("requireFrame")==true:
			if DisplayServer.get_name()=="headless" or switch_phase!="verified":
				switch_ack(raw,false)
				return true
			switch_phase="frame"
			return true
		finish_live_release(raw)
		return true
	if raw.phase=="release" and switch_phase=="frame":
		if frame_world=={"worldId":raw.target,"worldEpoch":int(raw.epoch)} and frame_world==foreground_scope():
			finish_live_release(raw)
		return true
	return true

func update_switch_layers() -> void:
	if water_background!=null:
		water_background.update_water(DisplayContract.local_visible_rect(get_viewport().get_visible_rect(),get_global_transform()),scenes.background())
		water_background.show()
	if weed_layer!=null:
		weed_layer.transform=observation.matrix()
		weed_layer.update_scene(scenes.background(),ceili(float(scenes.visual.get("seaweed",16))*quality.density()),quality.tier,visual_time)
		weed_layer.show()

func finish_live_release(raw:Dictionary) -> void:
	switch_phase=""
	switch_target=null
	live_switch={}
	previous_frame_us=Time.get_ticks_usec()
	write_health()
	switch_ack(raw,true,{"worldId":raw.target,"worldEpoch":int(raw.epoch),"frameWorldScope":frame_world.duplicate(true)})

func live_capture_safe() -> bool:
	# Never stream the local pairing/passkey or reset screen.
	return initialized and not album_browser_open and not album_private_frame and switch_phase.is_empty() and sim.world_ready and not quitting and not render_suspended and thermal_level == 0 and memory_level == 0 and not pairing.get("open", false) and not pairing.get("resetPending", false)

func read_small_json(path: String) -> Dictionary:
	if path.is_empty() or not FileAccess.file_exists(path):
		return {}
	var file:=FileAccess.open(path,FileAccess.READ)
	if file==null or file.get_length()>2048:
		return {}
	var data=JSON.parse_string(file.get_as_text())
	file.close()
	return data if data is Dictionary else {}

func shared_panel_safe() -> bool:
	return (shared_panel_enabled or shared_atlas_enabled or shared_tile_enabled) and live_capture_safe() and not observation.child_filter and not observe_map_open and not debug_visible and not observation_album.pending and observation_album.worker==null and live_capture.lease_id.is_empty() and not live_capture.pending and live_capture.worker==null and not scope_cache.is_empty()

func poll_group_motion() -> void:
	if OS.get_environment("NEONOCEAN_SHARED_V2_FRAME")!="1" or runtime_dir.is_empty() or not sim.world_ready or scope_cache.is_empty() or foreground_scope()!=scope_cache:
		sim.shared_group_motion.clear()
		return
	var revision:int=SharedObservation.owner_revision(OS.get_environment("NEONOCEAN_WORLD_MASTER"))
	sim.shared_group_motion=preload("res://core/shared_group_motion.gd").read(runtime_dir.path_join("shared-observation-v1.json"),scope_cache,revision,Time.get_unix_time_from_system(),Time.get_ticks_msec(),sim.shared_group_motion)

func poll_shared_observation() -> void:
	if not shared_panel_safe() or runtime_dir.is_empty():
		shared_observation.hide()
		shared_panel_rect=Rect2()
		return
	if foreground_scope()!=scope_cache:
		shared_observation.clear()
		shared_panel_rect=Rect2()
		return
	var revision:int=-1
	if OS.get_environment("NEONOCEAN_SHARED_OBSERVATION")=="1" and not OS.get_environment("NEONOCEAN_SHARED_POLICY").is_empty():
		revision=SharedObservation.owner_revision(OS.get_environment("NEONOCEAN_WORLD_MASTER"))
	shared_observation.read(runtime_dir.path_join("shared-observation-v1.json"),scope_cache,Time.get_unix_time_from_system(),Time.get_ticks_msec(),revision)

func draw_shared_observation(font:Font) -> void:
	shared_panel_rect=Rect2()
	if not shared_panel_safe() or not ObservationAlbum.scope_matches(shared_observation.scope,scope_cache):
		return
	var now:int=Time.get_ticks_msec()
	var rows:Array[Dictionary]=shared_observation.projections(now)
	if shared_atlas_enabled and draw_shared_atlas(font,now,rows):
		return
	if not shared_panel_enabled or rows.is_empty():
		return
	var peers:Array[String]=[]
	for row in rows:
		if not peers.has(row.peer):
			peers.append(row.peer)
	peers.sort()
	var safe:Rect2=DisplayContract.safe_canvas(Vector2(get_window().size),presentation_orientation)
	var panel:=Rect2(safe.position+Vector2(0,12),Vector2(minf(430.0,safe.size.x*0.43),minf(220.0,safe.size.y*0.34)))
	shared_panel_rect=panel
	draw_rect(panel,Color("#0d2d40ee"))
	hud_text(font,"Remote observation | "+str(rows.size()),Rect2(panel.position,Vector2(panel.size.x,42)),28,Color.WHITE)
	var content:=Rect2(panel.position+Vector2(8,46),panel.size-Vector2(16,54))
	var calibrated:Dictionary=shared_observation.current_layout(Time.get_ticks_msec())
	var regions:Dictionary={}
	if not calibrated.is_empty():
		var extent:Vector2=calibrated.extent
		var scale_mm:float=minf(content.size.x/extent.x,content.size.y/extent.y)
		var origin:Vector2=content.position+(content.size-extent*scale_mm)*0.5
		for peer in calibrated.rects:
			var mm:Rect2=calibrated.rects[peer]
			var screen:=Rect2(origin+mm.position*scale_mm,mm.size*scale_mm)
			regions[peer]=screen
			draw_rect(screen,Color("#30515b") if peer==calibrated.localPeer else Color("#164c64"))
	else:
		var w:float=content.size.x/float(peers.size())
		for i in range(peers.size()):
			var region:=Rect2(content.position+Vector2(w*i,0),Vector2(w,content.size.y))
			regions[peers[i]]=region
			draw_rect(region.grow(-2),Color("#164c64"))
	for i in range(peers.size()):
		if not regions.has(peers[i]):
			continue
		var region:Rect2=regions[peers[i]]
		for row in rows:
			if row.peer!=peers[i]:
				continue
			var inset:float=minf(5.0,minf(region.size.x,region.size.y)*0.2)
			var padding:=Vector2(inset,inset)
			var p:Vector2=region.position+padding+Vector2(row.position.x/1280.0,row.position.y/720.0)*(region.size-padding*2.0)
			# Clearly symbolic remote visitor, never an ecological resident.
			var tint:=Color("#a2e8ff")
			tint.a=clampf(float(row.get("alpha",1.0)),0.0,1.0)
			draw_circle(p,5.0,tint)
			draw_line(p-Vector2(10,4),p-Vector2(4,0),tint,2.0)
			draw_line(p-Vector2(10,-4),p-Vector2(4,0),tint,2.0)

# Local opt-in full-screen symbolic atlas. It is never an ecological
# interaction surface; no input is routed to remote or local residents here.
func draw_shared_atlas(font:Font,now:int,rows:Array[Dictionary]) -> bool:
	var safe:Rect2=DisplayContract.safe_canvas(Vector2(get_window().size),presentation_orientation)
	var content:=Rect2(safe.position+Vector2(12,52),safe.size-Vector2(24,88))
	var atlas:Dictionary=shared_observation.atlas(now,content)
	if atlas.is_empty():
		return false
	shared_panel_rect=Rect2(Vector2.ZERO,SIZE)
	draw_rect(shared_panel_rect,Color("#071f30"))
	hud_text(font,"Shared ocean | calibrated observation",Rect2(safe.position,Vector2(safe.size.x,48)),32,Color.WHITE)
	var regions:Dictionary=atlas.regions
	for owner in regions:
		var region:Rect2=regions[owner]
		draw_rect(region,Color("#30515b") if owner==atlas.localPeer else Color("#164c64"))
		draw_rect(region,Color("#719dad"),false,1.0)
	# Bounded symbolic samples; never export or mutate local render state.
	var local_region:Rect2=regions[atlas.localPeer]
	var count:int=mini(render_world.creatures.size(),32)
	var local_samples:Array=[]
	for i in range(count):
		var resident:Dictionary=render_world.creatures[i]
		var p:Vector2=visual_positions.get(resident.uuid,resident.pos)
		if p.is_finite():
			draw_atlas_sample(local_region,p,Color("#c2edc0"))
			local_samples.append({"position":p,"species":str(resident.spec.id),"school":bool(resident.spec.get("school",false))})
	for row in rows:
		if regions.has(row.peer):
			var tint:=Color("#a2e8ff")
			tint.a=clampf(float(row.get("alpha",1.0)),0.0,1.0)
			draw_atlas_sample(regions[row.peer],row.position,tint)
	# Nearby conspecific samples on facing edges can be visually associated
	# without inventing a shared school or a pursuit trajectory.
	for link in SharedObservation.boundary_school_links(regions,atlas.localPeer,local_samples,rows,atlas.get("seams")):
		var cue:=Color("#a2e8ff")
		cue.a=0.25*float(link.alpha)
		draw_dashed_line(link.from,link.to,cue,1.0,5.0)
	hud_text(font,"Local sample: "+str(count)+" | Remote sample: "+str(rows.size())+" | Shift+F7: exit",Rect2(safe.position+Vector2(0,safe.size.y-34),Vector2(safe.size.x,34)),22,Color("#b5e8f5"))
	return true

# Real local resident geometry on a common calibrated physical water
# field. No remote ghost, invented motion or remote feeding target.
func draw_shared_tile(now:int) -> bool:
	if not shared_tile_enabled or not shared_panel_safe() or not ObservationAlbum.scope_matches(shared_observation.scope,scope_cache) or presentation_orientation!=0 or DisplayServer.get_name()=="headless":
		return false
	var window:=get_window()
	if window.mode not in [Window.MODE_FULLSCREEN,Window.MODE_EXCLUSIVE_FULLSCREEN]:
		return false
	var visible:Rect2=DisplayContract.local_visible_rect(get_viewport().get_visible_rect(),get_global_transform())
	var output:Vector2=Vector2(window.size)
	if output.x<=0.0 or output.y<=0.0 or absf((visible.size.x/visible.size.y)/(output.x/output.y)-1.0)>0.01:
		return false # Letterboxing or portrait breaks physical calibration.
	var camera:Dictionary=shared_observation.tile(now,visible)
	if camera.is_empty():
		return false
	# Hard bound independent of remote sampling. Do not silently truncate
	# the home ecosystem; dense worlds fall back to normal LOD rendering.
	if render_world.creatures.size()>256:
		return false
	var canvas:Rect2=camera.canvas
	var physical:Rect2=camera.physical
	var extent:Vector2=camera.extent
	draw_set_transform_matrix(Transform2D.IDENTITY)
	draw_rect(visible,Color("#020e24"))
	var top:Color=SharedObservation.tile_water_color(physical.position.y/extent.y)
	var bottom:Color=SharedObservation.tile_water_color(physical.end.y/extent.y)
	draw_polygon(PackedVector2Array([canvas.position,Vector2(canvas.end.x,canvas.position.y),canvas.end,Vector2(canvas.position.x,canvas.end.y)]),PackedColorArray([top,top,bottom,bottom]))
	shared_tile_camera=camera
	shared_panel_rect=visible
	return true

func finish_shared_tile() -> void:
	var layout:Dictionary=shared_observation.current_layout(Time.get_ticks_msec())
	if not layout.is_empty() and Time.get_ticks_msec()<int(layout.get("tileDeadline",-1)):
		shared_tile_drawn={"revision":layout.revision,"managerEpoch":shared_observation.manager_epoch,
			"controlRevision":shared_observation.control_revision,"scope":scope_cache.duplicate(true)}
	var canvas:Rect2=shared_tile_camera.canvas
	var visible:Rect2=shared_panel_rect
	shared_tile_camera={}
	draw_set_transform_matrix(Transform2D.IDENTITY)
	# All actual local scene layers have now been drawn. Mask the physical
	# active-area fit margins; the viewport clips the outer screen edge.
	for rect in [Rect2(visible.position,Vector2(visible.size.x,canvas.position.y-visible.position.y)),Rect2(Vector2(visible.position.x,canvas.end.y),Vector2(visible.size.x,visible.end.y-canvas.end.y)),Rect2(Vector2(visible.position.x,canvas.position.y),Vector2(canvas.position.x-visible.position.x,canvas.size.y)),Rect2(Vector2(canvas.end.x,canvas.position.y),Vector2(visible.end.x-canvas.end.x,canvas.size.y))]:
		if rect.has_area(): draw_rect(rect,Color("#020e24"))

func draw_atlas_sample(region:Rect2,p:Vector2,tint:Color) -> void:
	var radius:float=minf(4.0,minf(region.size.x,region.size.y)*0.12)
	if radius<0.5:
		return
	# Keep the symbol fully inside its source region, including edge samples.
	var pos:Vector2=SharedObservation.atlas_point(region.grow(-radius),p)
	draw_circle(pos,radius,tint)

func poll_observation_control() -> void:
	var root:String=OS.get_environment("NEONOCEAN_GRAPHICS_ROOT")
	var wall:Dictionary=Time.get_time_dict_from_system()
	observe_night_dim=Observation.night_dim(read_small_json(root.path_join("observe-display.json")) if not root.is_empty() else {},int(wall.hour)*60+int(wall.minute))
	if runtime_dir.is_empty():
		return
	var cmd:Dictionary=read_small_json(runtime_dir.path_join("observe-camera.json"))
	var token:Variant=cmd.get("request")
	if not token is String or token.length()!=32 or token==observe_last_remote:
		return
	# Consume even rejected commands. Never apply a command after a
	# pairing modal, suspend, stale renderer, or world switch.
	observe_last_remote=token
	if not live_capture_safe() or DisplayServer.get_name()=="headless" or foreground_scope()!=scope_cache or render_world==null:
		return
	if observation.remote_command(cmd,scope_cache,OS.get_process_id(),Time.get_unix_time_from_system(),observe_local_at,render_world.creatures):
		observe_pending_frame=cmd.duplicate(true)
		queue_redraw()

func observe_controls_visible() -> bool:
	return sim.world_ready and not render_suspended and switch_phase.is_empty() and not pairing.get("open",false) and not pairing.get("resetPending",false)

func toggle_observe_child_filter() -> void:
	observe_local_at=Time.get_unix_time_from_system()
	observation.set_child_filter(not observation.child_filter)
	for i in range(expressions.size()-1,-1,-1):
		if not observation.allows_decoration(str(expressions[i].get("type",""))):
			expressions.remove_at(i)
	observation_album.cancel()
	queue_redraw()

func close_album_browser() -> void:
	if not album_browser_open:
		return
	album_browser_open=false
	album_browser_scope.clear()
	album_browser_page.clear()
	album_browser_timeline.clear()
	album_browser_texture=null
	queue_redraw()

func request_album_page(offset:int) -> void:
	if not album_browser_open or album_browser_worker!=null or offset<0 or offset>=ObservationAlbum.MAX_TIMELINE:
		return
	album_browser_texture=null
	album_browser_page={"status":"loading"}
	album_browser_started_us=Time.get_ticks_usec()
	album_browser_worker=Thread.new()
	var err:Error=album_browser_worker.start(ObservationAlbum.read_timeline_page.bind(ProjectSettings.globalize_path(ObservationAlbum.ROOT),album_browser_scope.duplicate(true),offset,album_browser_timeline.duplicate(true),persistence.python,persistence.repo,persistence.root))
	if err!=OK:
		album_browser_worker=null
		album_browser_page={"status":"unavailable"}
	queue_redraw()

func toggle_album_browser() -> void:
	if album_browser_open:
		close_album_browser()
		return
	if album_browser_worker!=null or not album_safe() or observation_album.worker!=null or observation_album.pending or observation.child_filter:
		return
	album_browser_scope=scope_cache.duplicate(true)
	album_browser_open=true
	album_focus_index=1
	album_private_frame=true
	album_public_drawn=false
	observe_map_open=false
	observe_map_data.clear()
	request_album_page(0)

func poll_album_browser() -> void:
	if album_browser_open and (not observe_controls_visible() or observation.child_filter or scope_cache!=album_browser_scope or thermal_level!=0 or memory_level!=0 or not live_capture.lease_id.is_empty()):
		close_album_browser()
	if album_browser_worker==null or album_browser_worker.is_alive():
		return
	var result:Variant=album_browser_worker.wait_to_finish()
	album_browser_last_us=Time.get_ticks_usec()-album_browser_started_us
	album_browser_max_us=maxi(album_browser_max_us,album_browser_last_us)
	album_browser_reads+=1
	album_browser_worker=null
	if not album_browser_open or not result is Dictionary:
		return
	if foreground_scope()!=album_browser_scope or not observe_controls_visible():
		close_album_browser()
		return
	album_browser_timeline=result.get("timeline",{})
	result.erase("timeline")
	var image:Variant=result.get("image")
	result.erase("image")
	album_browser_page=result
	if result.get("status") in ["ready","event_only"]:
		album_browser_ready+=1
	if image is Image and not image.is_empty():
		album_browser_texture=ImageTexture.create_from_image(image)
	queue_redraw()

func album_panel() -> Rect2:
	return DisplayContract.observe_map(Vector2(get_window().size),presentation_orientation)

func album_step(direction:int) -> void:
	var offset:int=int(album_browser_page.get("offset",0))+direction
	if offset>=0 and offset<int(album_browser_page.get("total",0)):
		request_album_page(offset)

func draw_album_browser(font:Font) -> void:
	var rect:Rect2=album_panel()
	if not rect.has_area():
		return
	draw_rect(rect,Color("#081d2b"))
	var h:float=rect.size.y/6.0
	var title:=Rect2(rect.position,Vector2(rect.size.x,h))
	hud_text(font,"Local timeline | "+str(album_browser_page.get("status","loading")),title,32,Color.WHITE)
	var photo:=Rect2(rect.position+Vector2(0,h),Vector2(rect.size.x,rect.size.y-h*3.0))
	if album_browser_texture!=null:
		var ratio:float=minf(photo.size.x/float(album_browser_texture.get_width()),photo.size.y/float(album_browser_texture.get_height()))
		var extent:=Vector2(album_browser_texture.get_size())*ratio
		draw_texture_rect(album_browser_texture,Rect2(photo.get_center()-extent*0.5,extent),false)
	var item:Dictionary=album_browser_page.get("item",{})
	if not item.is_empty():

		var is_event:bool=item.get("source")=="committed_event"
		var stamp:Variant=item.get("occurredAt") if is_event else item.get("capturedAt")
		var basis:String="Created" if is_event and stamp!=null else ("Recorded" if is_event else "Captured")
		if is_event and stamp==null:
			stamp=item.get("recordedAt")
		var date:String=Time.get_datetime_string_from_unix_time(int(stamp)).replace("T"," ")+" UTC" if stamp!=null else "Date unknown"
		var info:String=basis+": "+date+" | sim "+str(int(item.lifeClock))+"s"
		var event:String=str(item.eventKind).trim_prefix("creature.")
		var context:String=("Committed event (no photo): "+event) if is_event else ("Still | camera context: "+(event if not event.is_empty() else "none"))
		if is_event:
			hud_text(font,event,photo,40,Color.WHITE)
		hud_text(font,info,Rect2(rect.position+Vector2(0,rect.size.y-h*2.0),Vector2(rect.size.x,h*0.5)),24,Color.WHITE)
		hud_text(font,context,Rect2(rect.position+Vector2(0,rect.size.y-h*1.5),Vector2(rect.size.x,h*0.5)),24,Color.WHITE)
	var footer:=Rect2(rect.position+Vector2(0,rect.size.y-h),Vector2(rect.size.x,h))
	var width:float=footer.size.x/3.0
	var titles:Array[String]=["Previous",str(int(album_browser_page.get("offset",0))+1 if int(album_browser_page.get("total",0))>0 else 0)+"/"+str(album_browser_page.get("total",0))+" Close","Next"]
	for i in range(3):
		var cell:=Rect2(footer.position+Vector2(i*width,0),Vector2(width,h))
		draw_rect(cell.grow(-1.0),Color("#18465a"))
		hud_text(font,titles[i],cell,30,Color.WHITE)
		if observe_keyboard_mode and i==album_focus_index:
			draw_rect(cell.grow(-3.0),Color("#fff3a3"),false,6.0)

func observe_touch(point:Vector2) -> bool:
	if not observe_controls_visible():
		return false
	var controls:Dictionary=DisplayContract.observe_controls(Vector2(get_window().size),presentation_orientation)
	if album_browser_open:
		var hud:Dictionary=DisplayContract.hud_rects(Vector2(get_window().size),presentation_orientation)
		if hud.pair.has_point(point) or hud.reset.has_point(point):
			close_album_browser()
			return false
		if controls.has("album") and controls.album.has_point(point):
			close_album_browser()
			return true
		var rect:Rect2=album_panel()
		if rect.has_point(point) and point.y>=rect.end.y-rect.size.y/6.0:
			var col:int=clampi(floori((point.x-rect.position.x)/rect.size.x*3.0),0,2)
			if col==1:
				close_album_browser()
			else:
				album_step(-1 if col==0 else 1)
		return true
	for key in controls:
		if not controls[key].has_point(point):
			continue
		observe_action(str(key))
		return true
	if observe_map_open:
		# Pair/reset must retain priority; all other map-mode taps are
		# presentation only, including taps outside the map.
		var hud:Dictionary=DisplayContract.hud_rects(Vector2(get_window().size),presentation_orientation)
		if hud.pair.has_point(point) or hud.reset.has_point(point):
			return false
		observe_local_at=Time.get_unix_time_from_system()
		var rect:Rect2=DisplayContract.observe_map(Vector2(get_window().size),presentation_orientation)
		if observation.map_jump(point,rect):
			observe_map_data=observation.distribution(render_world.creatures)
			if weed_layer!=null:
				weed_layer.transform=observation.matrix()
			queue_redraw()
		return true
	return false

# Shared presentation-only action entry; no coordinate emulation or feeding.
func observe_action(key:String) -> bool:
	if not observe_controls_visible() or render_world==null:
		return false
	if album_browser_open and key not in ["album","previous","next","close"]:
		return false
	observe_local_at=Time.get_unix_time_from_system()
	match key:
		"manual": observation.manual()
		"auto": observation.automatic()
		"follow":
			var uid:String=observation.nearest(render_world.creatures,observation.center)
			if uid.is_empty():
				return false
			observation.follow(uid)
		"zoom": set_observation(observation.center,1.0 if observation.zoom>=4.0 else observation.zoom*2.0)
		"child": toggle_observe_child_filter()
		"map":
			observe_map_open=not observe_map_open
			observe_map_data=observation.distribution(render_world.creatures) if observe_map_open else {}
		"album":
			var prior:bool=album_browser_open
			toggle_album_browser()
			if prior==album_browser_open:
				return false
		"capture":
			if not album_safe() or not observation_album.request(scope_cache):
				return false
			album_draw_meta.clear()
		"previous","next":
			if not album_browser_open or album_browser_worker!=null:
				return false
			var offset:int=int(album_browser_page.get("offset",0))+(-1 if key=="previous" else 1)
			if offset<0 or offset>=int(album_browser_page.get("total",0)):
				return false
			request_album_page(offset)
		"close":
			if not album_browser_open:
				return false
			close_album_browser()
		_: return false
	queue_redraw()
	return true

func poll_observe_access() -> void:
	# Dedicated same-user runtime mailbox; never an HTTP/BLE command.
	if runtime_dir.is_empty():
		return
	var path:String=runtime_dir.path_join("observe-access.json")
	if not FileAccess.file_exists(path):
		return
	var cmd:Dictionary=read_small_json(path)
	var token:Variant=cmd.get("request")
	if not token is String or token.length()!=32 or token==observe_access_request:
		return
	for ch in token:
		if not "0123456789abcdef".contains(ch):
			return
	observe_access_request=token
	observe_access_result="rejected"
	var now:float=Time.get_unix_time_from_system()
	var issued:Variant=cmd.get("issuedAt")
	if cmd.get("version")!=1 or not (issued is int or issued is float) or not is_finite(float(issued)):
		return
	if float(issued)>now or now-float(issued)>3.0 or float(issued)<=observe_local_at or cmd.get("enginePid")!=OS.get_process_id():
		return
	if DisplayServer.get_name()=="headless" or not observe_controls_visible() or scope_cache.is_empty() or not ObservationAlbum.scope_matches(cmd.get("scope"),scope_cache) or foreground_scope()!=scope_cache or not cmd.get("action") is String:
		return
	if observe_action(cmd.action):
		observe_access_result="applied"

func observation_keyboard(event:InputEventKey) -> bool:
	if not observe_controls_visible() or render_world==null:
		observe_keyboard_mode=false
		observe_focus_key=""
		return false
	if event.shift_pressed and event.keycode==KEY_F7:
		observe_keyboard_mode=not observe_keyboard_mode
		observe_focus_key=""
		queue_redraw()
		return true
	if not observe_keyboard_mode:
		return false
	var controls:Dictionary=DisplayContract.observe_controls(Vector2(get_window().size),presentation_orientation)
	var keys:Array=controls.keys()
	if keys.is_empty():
		return event.keycode in [KEY_TAB,KEY_ENTER,KEY_KP_ENTER,KEY_SPACE]
	if not keys.has(observe_focus_key):
		observe_focus_key=str(keys[0])
	if event.keycode==KEY_ESCAPE:
		observe_keyboard_mode=false
		observe_focus_key=""
	elif event.keycode==KEY_TAB:
		var index:int=keys.find(observe_focus_key)
		observe_focus_key=str(keys[posmod(index+(-1 if event.shift_pressed else 1),keys.size())])
	elif event.keycode in [KEY_ENTER,KEY_KP_ENTER,KEY_SPACE]:
		observe_action(observe_focus_key)
	else:
		return false
	queue_redraw()
	return true

func draw_observe_controls(font:Font) -> void:
	if not observe_controls_visible():
		return
	var controls:Dictionary=DisplayContract.observe_controls(Vector2(get_window().size),presentation_orientation)
	var labels:Dictionary={"manual":"Manual","auto":"Auto","follow":"Follow","zoom":"Zoom","map":"Map","child":"Kids: ON" if observation.child_filter else "Kids: OFF","album":"Album"}
	if album_browser_open:
		draw_album_browser(font)
		album_draw_private=true
	elif observe_map_open:
		draw_observe_map(font)
	for key in controls:
		var rect:Rect2=controls[key]
		draw_rect(rect,Color("#18465aee") if observation.mode==key or (key=="map" and observe_map_open) or (key=="child" and observation.child_filter) or (key=="album" and album_browser_open) else Color("#102331e8"))
		hud_text(font,str(labels[key]),rect,40,Color.WHITE)
		if observe_keyboard_mode and (key==observe_focus_key or (observe_focus_key.is_empty() and key==controls.keys()[0])):
			draw_rect(rect.grow(-2.0),Color("#fff3a3"),false,6.0)

func draw_observe_map(font:Font) -> void:
	var rect:Rect2=DisplayContract.observe_map(Vector2(get_window().size),presentation_orientation)
	if not rect.has_area():
		return
	draw_rect(rect,Color("#081d2bf5"))
	var cells:PackedInt32Array=observe_map_data.get("cells",PackedInt32Array())
	var unit:Vector2=rect.size/Vector2(Observation.MAP_COLUMNS,Observation.MAP_ROWS)
	for i in range(cells.size()):
		if cells[i]<=0:
			continue
		var p:=Vector2(i%Observation.MAP_COLUMNS,floori(float(i)/Observation.MAP_COLUMNS))
		var cell:=Rect2(rect.position+p*unit,unit).grow(-1.0)
		draw_rect(cell,Color(0.17,0.74,0.82,minf(0.9,0.12+float(cells[i])*0.08)))
	var b:Rect2=observation.bounds()
	var projected:=Rect2(rect.position+b.position/SIZE*rect.size,b.size/SIZE*rect.size)
	draw_rect(projected,Color("#ffe8a2"),false,3.0)
	draw_rect(rect,Color("#b5e8f5"),false,2.0)
	var note:String="%d / %d visible | %d outside" % [int(observe_map_data.get("visible",0)),int(observe_map_data.get("total",0)),int(observe_map_data.get("outside",0))]
	var footer:=Rect2(rect.position,Vector2(rect.size.x,minf(42.0,rect.size.y*0.2)))
	draw_rect(footer,Color("#102331e8"))
	hud_text(font,note,footer,28,Color.WHITE)

func confirm_observe_frame() -> void:
	if observe_drawn_request.is_empty():
		return
	var cmd:Dictionary=observe_drawn_request.duplicate(true)
	observe_drawn_request.clear()
	var now:float=Time.get_unix_time_from_system()
	if runtime_dir.is_empty() or not live_capture_safe() or draw_world!=scope_cache or foreground_scope()!=scope_cache or cmd.get("request")!=observe_last_remote or float(cmd.issuedAt)<=observe_local_at or now-float(cmd.issuedAt)>3.0:
		return
	var receipt:Dictionary={"version":1,"request":cmd.request,"worldId":scope_cache.worldId,"worldEpoch":scope_cache.worldEpoch,"enginePid":OS.get_process_id(),"mode":cmd.mode,"drawnAt":now}
	var path:String=runtime_dir.path_join("observe-camera-rendered.json")
	var file:=FileAccess.open(path+".tmp",FileAccess.WRITE)
	if file!=null:
		file.store_string(JSON.stringify(receipt))
		file.close()
		DirAccess.rename_absolute(path+".tmp",path)

func poll_ecology() -> void:
	# Only called while the simulation worker is idle.
	var root:=ecology_root_override if not ecology_root_override.is_empty() else OS.get_environment("NEONOCEAN_ECOLOGY_ROOT")
	if root.is_empty():
		return
	var combat:=read_small_json(root.path_join("combat.json"))
	if combat.has("revision") and combat.has("intensity") and int(combat.revision)>=0 and int(combat.revision)<=4294967295 and int(combat.intensity) in [0,1,2,3]:
		sim.ecology.combat.intensity=int(combat.intensity)
		combat_revision=int(combat.revision)
	var d:=read_small_json(root.path_join("ecology.json"))
	if not d.has("revision") or not d.has("activity") or not d.has("breeding") or not d.has("competition"):
		return
	var rev:=int(d.revision)
	if rev<0 or rev>4294967295 or rev==ecology_revision:
		return
	if int(d.activity) not in [0,1,2] or int(d.breeding) not in [0,1,2] or int(d.competition) not in [0,1,2]:
		return
	sim.life.apply_policy(int(d.activity),int(d.breeding),int(d.competition))
	ecology_revision=rev

func poll_graphics() -> void:
	var root:=OS.get_environment("NEONOCEAN_GRAPHICS_ROOT")
	var changed:=false
	if not root.is_empty():
		var d:=read_small_json(root.path_join("graphics.json"))
		if d.has("revision") and d.has("quality") and d.has("atlas") and d.has("dynamic") and d.has("resolution"):
			var rev:=int(d.revision)
			var q:=int(d.quality)
			var res:=int(d.resolution)
			if rev>=0 and q in [0,1,2,3] and res in [0,1,2,3] and d.atlas is bool and d.dynamic is bool and (not graphics_configured or rev!=graphics_revision):
				graphics_configured=true
				graphics_revision=rev
				requested_quality=q
				requested_scale=[0.375,0.5,0.75,1.0][res]
				requested_dynamic=d.dynamic
				requested_atlas=d.atlas
				changed=true
		var cap:=read_small_json(root.path_join("render-ceiling.json"))
		var width:=int(cap.get("width",0))
		var revision:=int(cap.get("revision",0))
		if revision>=0 and revision<=4294967295 and (width==0 or (width>=480 and width<=1280 and width%32==0)) and (width!=ceiling_width or revision!=ceiling_revision):
			ceiling_width=width
			ceiling_revision=revision
			changed=true
	var old_level:=thermal_level
	var old_memory_level:=memory_level
	var old_resource_level:=resource_level
	if not runtime_dir.is_empty():
		var heat:=read_small_json(runtime_dir.path_join("thermal.json"))
		if not heat.is_empty():
			thermal_level=clampi(int(heat.get("level",0)),0,2)
			temperature_tenths=int(heat.get("temperatureTenths",-32768))
			throttled_flags=int(heat.get("throttled",0))
		var memory:=read_small_json(runtime_dir.path_join("memory.json"))
		if not memory.is_empty():
			memory_level=clampi(int(memory.get("level",0)),0,2)
			memory_available_kib=int(memory.get("availableKiB",-1))
			memory_total_kib=int(memory.get("totalKiB",0))
			memory_swap_kib=int(memory.get("swapUsedKiB",0))
		var resource:=read_small_json(runtime_dir.path_join("resource-v1.json"))
		if not resource.is_empty():
			var stamp:=float(resource.get("timestamp",-1.0))
			var age:=Time.get_unix_time_from_system()-stamp
			resource_level=clampi(int(resource.get("stateLevel",2)),0,2) if is_finite(stamp) and is_finite(age) and age>=0.0 and age<=10.0 else 2
		else:
			resource_level=2
	if changed or old_level!=thermal_level or old_memory_level!=memory_level or old_resource_level!=resource_level:
		var pressure:=maxi(maxi(thermal_level,memory_level),resource_level)
		quality.automatic=requested_quality==0 and pressure==0
		quality.tier=0 if pressure>0 else (0 if requested_quality==0 else requested_quality-1)
		var stride:=maxi(base_cache_stride,4 if memory_level==2 else 3 if memory_level==1 else 1)
		var atlas:=requested_atlas and memory_level==0
		if creature_cache.frame_stride!=stride or creature_cache.atlas_enabled!=atlas:
			creature_cache.clear_cache()
			decor_textures.textures.clear()
			creature_cache.frame_stride=stride
			creature_cache.atlas_enabled=atlas
			batch_creatures=cached_renderer and OS.get_environment("NEONOCEAN_BATCH_CREATURES")!="0" and not atlas
		dynamic_scale.reset()
		var limited_scale:=minf(requested_scale,float(ceiling_width)/1280.0) if ceiling_width>0 else requested_scale
		dynamic_scale.maximum=limited_scale
		dynamic_scale_enabled=requested_dynamic and pressure==0 and DisplayServer.get_name()!="headless"
		apply_internal_scale(minf(limited_scale,0.375) if pressure==2 else minf(limited_scale,0.5) if pressure==1 else limited_scale)

func apply_internal_scale(value: float) -> void:
	internal_scale=value
	get_window().content_scale_mode=Window.CONTENT_SCALE_MODE_VIEWPORT
	refresh_presentation_transform()

func poll_presentation() -> void:
	var root:=OS.get_environment("NEONOCEAN_GRAPHICS_ROOT")
	if root.is_empty():
		return
	var d:=read_small_json(root.path_join("presentation.json"))
	if not d.has("revision") or not d.has("aspect") or not d.has("orientation"):
		return
	var rev:=int(d.revision)
	var aspect:=int(d.aspect)
	var orientation:=int(d.orientation)
	if rev<0 or rev>4294967295 or aspect not in [0,1] or orientation not in [0,1,2]:
		return
	presentation_revision=rev
	presentation_aspect=aspect
	presentation_orientation=orientation
	refresh_presentation_transform()

func poll_render_suspend() -> void:
	if DisplayServer.get_name()=="headless" or runtime_dir.is_empty():
		return
	var path:=runtime_dir.path_join("display.json")
	var age:=Time.get_unix_time_from_system()-float(FileAccess.get_modified_time(path))
	var monitor:=read_small_json(path)
	var next: bool = age>=0.0 and age<10.0 and monitor.get("suspendRender",false)==true and not pairing.get("open",false) and not pairing.get("resetPending",false)
	if next==render_suspended:
		return
	render_suspended=next
	observe_pending_frame.clear()
	observe_drawn_request.clear()
	observation_timer=0.0
	if next:
		observation.suspend_presentation()
		close_album_browser()
		observation_album.cancel()
		album_draw_meta.clear()
		presentation_applied=false
		presentation_frame_key=""
		presentation_draw_key=""
		previous_render_loop=RenderingServer.render_loop_enabled
		RenderingServer.render_loop_enabled=false
		expressions.clear()
		visual_positions.clear()
	else:
		RenderingServer.render_loop_enabled=previous_render_loop
		dynamic_scale.reset()
		last_tick_positions.clear()
		current_tick_positions.clear()
		visual_positions.clear()
		if render_world!=null:
			observation.sample(render_world.creatures,0.0)
		queue_redraw()

func refresh_presentation_transform() -> void:
	var window:=get_window()
	var logical:=SIZE if presentation_orientation==0 else Vector2(SIZE.y,SIZE.x)
	var target:=Vector2i(logical*internal_scale)
	if window.content_scale_size!=target:
		window.content_scale_size=target
	var output:=Vector2(window.size)
	var ratio:=output.x/maxf(1.0,output.y)/(logical.x/logical.y)
	# Bound expanded render area on extreme aspect ratios and tiny devices.
	var expand:=presentation_aspect==1 and ratio>=0.5 and ratio<=2.0
	var aspect_mode:=Window.CONTENT_SCALE_ASPECT_EXPAND if expand else Window.CONTENT_SCALE_ASPECT_KEEP
	if window.content_scale_aspect!=aspect_mode:
		window.content_scale_aspect=aspect_mode
	var angle:=0.0 if presentation_orientation==0 else PI*0.5 if presentation_orientation==1 else -PI*0.5
	var extent:=get_viewport().get_visible_rect().size
	scale=Vector2.ONE*internal_scale
	rotation=angle
	position=extent*0.5-(SIZE*internal_scale*0.5).rotated(angle)
	presentation_geometry_key="%s:%s:%s:%s:%s:%s:%s" % [presentation_revision,presentation_aspect,presentation_orientation,target,output,extent,ceiling_revision]
	presentation_renderable=not render_suspended and DisplayServer.get_name()!="headless" and extent.x>0 and extent.y>0 and (presentation_aspect==0 or expand)
	presentation_applied=presentation_renderable and presentation_frame_key==presentation_geometry_key

func album_safe() -> bool:
	# Require a fresh managed foreground identity, no pairing/debug UI,
	# and no concurrent live capture. No camera capture in headless mode.
	return DisplayServer.get_name()!="headless" and live_capture_safe() and not debug_visible and not territory_visible and not scope_cache.is_empty() and foreground_scope()==scope_cache and live_capture.lease_id.is_empty() and not live_capture.pending and live_capture.worker==null and album_browser_worker==null

func _presentation_frame_drawn() -> void:
	shared_tile_presented={}
	var tile_layout:Dictionary=shared_observation.current_layout(Time.get_ticks_msec())
	if not shared_tile_drawn.is_empty() and shared_panel_safe() and shared_tile_enabled and draw_world==scope_cache and shared_tile_drawn.scope==scope_cache and shared_tile_drawn.revision==tile_layout.get("revision") and shared_tile_drawn.managerEpoch==shared_observation.manager_epoch and shared_tile_drawn.controlRevision==shared_observation.control_revision and Time.get_ticks_msec()<int(tile_layout.get("tileDeadline",-1)):
		shared_tile_presented=shared_tile_drawn.duplicate(true)
		shared_tile_presented["presentedAt"]=Time.get_unix_time_from_system()
	shared_tile_drawn={}
	if not album_browser_open and not album_draw_private and album_public_drawn and not draw_world.is_empty() and draw_world==scope_cache:
		album_private_frame=false
	album_public_drawn=false
	confirm_observe_frame()
	if observation_album.pending:
		observation_album.capture(get_viewport(),album_draw_meta,album_safe() and draw_world==scope_cache)
		album_draw_meta.clear()
	if (switch_phase.is_empty() or switch_phase in ["frame","verify_frame","verified"]) and not draw_world.is_empty() and draw_world==scope_cache:
		frame_world=draw_world.duplicate(true)
	if presentation_renderable and not render_suspended and presentation_draw_key==presentation_geometry_key:
		presentation_frame_key=presentation_draw_key
		presentation_applied=true

func capture_positions(creatures: Array) -> void:
	var old:=last_tick_positions
	last_tick_positions=current_tick_positions
	current_tick_positions=old
	current_tick_positions.clear()
	for c in creatures:
		current_tick_positions[c.uuid]=c.pos

func finish_async(block: bool=false) -> void:
	var result: Dictionary=pipeline.take(block)
	if result.is_empty():
		return
	var old: Dictionary=render_world
	render_world=result.snapshot
	pipeline.recycle(old)
	publish_us=int(result.publish_us)
	omitted_visual_events+=int(result.get("omittedVisualEvents",0))
	capture_positions(render_world.creatures)
	completed_sim_steps+=int(result.steps)
	var debt:float=accumulator+float(scheduled_steps-int(result.steps))*Simulation.STEP
	accumulator=minf(debt,Simulation.STEP*6.0)
	var lost:float=maxf(0.0,debt-accumulator)
	dropped_worker_seconds+=lost
	dropped_sim_seconds+=lost
	sim_frame_us=int(result.elapsed_us)
	for event in result.events:
		_on_event(event)

func _exit_tree() -> void:
	if RenderingServer.frame_post_draw.is_connected(_presentation_frame_drawn):
		RenderingServer.frame_post_draw.disconnect(_presentation_frame_drawn)
	if render_suspended:
		RenderingServer.render_loop_enabled=previous_render_loop
	live_capture.dispose()
	observation_album.dispose()
	shared_observation.clear()
	if album_browser_worker!=null:
		album_browser_worker.wait_to_finish()
		album_browser_worker=null
	if initialized:
		if async_sim:
			finish_async(true)
			pipeline.close()
		sim.visitor_capacity.clear()
		var background_saved:=background_runtime.close()
		var foreground_saved: bool = persistence.flush()
		if not foreground_saved or not background_saved:
			push_warning("Final world save failed")
			get_tree().quit(1)
		elif not runtime_dir.is_empty():
			var marker:=FileAccess.open(runtime_dir.path_join("save-ok"),FileAccess.WRITE)
			if marker!=null:
				marker.close()

func display_snapshot() -> Dictionary:
	var state:=DisplayContract.snapshot(get_window())
	state["renderSuspended"]=render_suspended
	if not shared_tile_presented.is_empty() and shared_tile_enabled and shared_panel_safe() and shared_tile_presented.scope==scope_cache and Time.get_ticks_msec()<int(shared_observation.current_layout(Time.get_ticks_msec()).get("tileDeadline",-1)):
		state["sharedTile"]=shared_tile_presented.duplicate(true)
	var monitor:=read_small_json(runtime_dir.path_join("display.json"))
	if int(monitor.get("version",0))==1:
		for key in ["revision","connected","settled","connectorCount","sessionAvailable","activeModes"]:
			if monitor.has(key):
				state[key]=monitor[key]
	return state

func write_health() -> void:
	var health_scope:=foreground_scope()
	var file:=FileAccess.open(runtime_dir.path_join("health.tmp"),FileAccess.WRITE)
	if file==null:
		return
	file.store_string(JSON.stringify({"worldScope":health_scope,"frameWorldScope":frame_world if frame_world==health_scope else {},"renderCeilingV2":{"revision":ceiling_revision,"width":ceiling_width,"actualWidth":roundi(1280.0*internal_scale),"applied":presentation_applied},"displayV2":{"version":2,"revision":presentation_revision,"aspect":presentation_aspect if presentation_applied else 255,"orientation":presentation_orientation if presentation_applied else 255},"displayV1":display_snapshot(),"enginePid":OS.get_process_id(),"combatRevision":combat_revision,"combatEnabled":render_world.life.mode!="view" and (render_world.ecology.get("predation_enabled",true) if async_sim else sim.ecology.predation_enabled) and render_world.ecology.combat.intensity>0,"combatIntensity":render_world.ecology.combat.intensity,"combatStrikes":render_world.ecology.combat.strikes,"combatDefenses":render_world.ecology.combat.defenses,"combatInterventions":render_world.ecology.combat.interventions,"ecologyRevision":ecology_revision,"lifeMode":render_world.life.mode,"modeRevision":scenes.mode_revision,"lifetimeRevision":scenes.lifetime_revision,"lifeTimeScale":render_world.life.time_scale,"balancePolicyRevision":scenes.balance_revision,"balanceFlags":(render_world.ecology.balance_flags if async_sim else sim.ecology.balance.flags()),"worldInitialized":sim.world_ready,"lifeClock":render_world.life.clock,"breedingEnabled":render_world.life.breeding_enabled,"territoryEnabled":render_world.ecology.territory_enabled,"courtshipPairs":render_world.life.pairs.size(),"broods":render_world.life.broods.size(),"births":render_world.life.births,"clashes":render_world.ecology.territory.clashes,"graphicsRevision":graphics_revision,"atlasEnabled":creature_cache.atlas_enabled,"thermalLevel":thermal_level,"temperatureTenths":temperature_tenths,"throttled":throttled_flags,"nativeExtended":render_world.extended_backend,"nativeBackend":render_world.native_backend,"snapshotMs":float(render_world.snapshot_us)/1000.0,"foodIndexMs":float(render_world.food_index_us)/1000.0,"behaviorMs":float(render_world.behavior_us)/1000.0,"integrationMs":float(render_world.integration_us)/1000.0,"nativeMs":float(render_world.native_us)/1000.0,"nativeBatchCalls":render_world.native_batch_calls,"nativeScalarCalls":render_world.native_scalar_calls,"indexedNeighborsUsed":render_world.indexed_neighbors_used,"exactNeighborsUsed":render_world.exact_neighbors_used,"indexedNeighborsEnabled":(render_world.indexed_neighbors_enabled if async_sim else sim.native_motion.indexed_enabled),"frameStats":frame_stats.summary(),"fps":quality.fps,"asyncSimulation":async_sim,"quality":Quality.NAMES[quality.tier],"autoQuality":quality.automatic,"population":render_world.creatures.size(),"populationCounts":(render_world.get("populationCounts",{}) if async_sim else sim.Capacity.population_counts(sim.creatures,sim.Ecology.Balance.PROXY_STOCKS)),"observation": {"zoom":observation.zoom,"centerX":observation.center.x,"centerY":observation.center.y,"revision":observation.revision,"overview":observation.overview(),"localAlbumStatus":observation_album.last_status,"access":{"available":DisplayServer.get_name()!="headless" and observe_controls_visible() and not health_scope.is_empty() and health_scope==scope_cache,"mode":observation.mode,"status":observation.status,"child":observation.child_filter,"map":observe_map_open,"album":album_browser_open,"page":int(album_browser_page.get("offset",0)),"total":int(album_browser_page.get("total",0)),"busy":album_browser_worker!=null,"request":observe_access_request,"result":observe_access_result},"budget":{"stillPending":observation_album.pending,"stillWorker":observation_album.worker!=null,"readbackUs":observation_album.last_readback_us,"readbackMaxUs":observation_album.readback_max_us,"readbackAttempts":observation_album.readback_attempts,"savedStills":observation_album.saved_count,"readbackRejected":observation_album.readback_rejected,"slowReadbacks":observation_album.slow_readbacks,"browserWorker":album_browser_worker!=null,"browserOpen":album_browser_open,"browserReads":album_browser_reads,"browserReady":album_browser_ready,"browserLastUs":album_browser_last_us,"browserMaxUs":album_browser_max_us,"timelineItems":album_browser_timeline.get("items",[]).size(),"thumbnailPixels":album_browser_texture.get_width()*album_browser_texture.get_height() if album_browser_texture!=null else 0}},"renderLOD":render_lod.summary,"regionStatus":(render_world.get("regionStatus",{}) if async_sim else sim.region_status()),"memoryBytes":Performance.get_monitor(Performance.MEMORY_STATIC),"savedAt":persistence.last_saved,"saveErrors":persistence.save_errors,"saveDurationMs":persistence.last_duration_ms,"saveCaptureMs":persistence.last_capture_ms,"saveJsonWriteMs":persistence.last_json_write_ms,"saveStoreInvokeMs":persistence.last_store_invoke_ms,"omittedVisualEvents":omitted_visual_events,"scene":scenes.active.get("id",""),"simFrameMs":float(sim_frame_us)/1000.0,"drawCpuMs":float(draw_us)/1000.0,"tickMs":float(render_world.tick_us)/1000.0,"movementMs":float(render_world.movement_us)/1000.0,"ecologyMs":float(render_world.ecology_us)/1000.0,"lifeMs":float(render_world.life_us)/1000.0,"droppedSimSeconds":dropped_sim_seconds,"droppedFrameSeconds":dropped_frame_seconds,"droppedWorkerSeconds":dropped_worker_seconds,"uninitializedSeconds":uninitialized_seconds,"completedSimSteps":completed_sim_steps,"simDebtSeconds":accumulator,"parallelNeighbors":render_world.parallel_neighbors,"neighborMs":float(render_world.neighbor_solver.worker_us)/1000.0,"decisionInterval":render_world.decision_interval,"decisionEvaluated":render_world.neighbor_solver.evaluated,"foodQueryMs":float(render_world.food_query_us)/1000.0,"pursuitMs":float(render_world.pursuit_us)/1000.0,"internalScale":internal_scale,"dynamicScale":dynamic_scale_enabled,"memoryLevel":memory_level,"memoryAvailableKiB":memory_available_kib,"memoryTotalKiB":memory_total_kib,"memorySwapUsedKiB":memory_swap_kib,"lowMemory":creature_cache.frame_stride>1,"cacheFrameStride":creature_cache.frame_stride,"atlasPages":creature_cache.atlas_pages.size(),"snapshotPublishMs":float(publish_us)/1000.0,"creatureBatches":sprite_batch.batches,"spriteInstances":sprite_batch.instances,"drawCalls":Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME),"spriteCache":creature_cache.textures.size(),"cacheBuildMs":float(creature_cache.generation_us)/1000.0,"renderer":RenderingServer.get_video_adapter_name(),"timestamp":Time.get_unix_time_from_system()}))
	file.close()
	DirAccess.rename_absolute(runtime_dir.path_join("health.tmp"),runtime_dir.path_join("health.json"))

func _on_event(event: Dictionary) -> void:
	if render_suspended:
		if str(event.type)=="creature.life.death":
			observation.offer_event(event)
		return
	# Death is a factual target exit even when the event decoration is hidden.
	if str(event.type)=="creature.life.death" or scenes.shows_event(str(event.type)):
		observation.offer_event(event)
	if not scenes.shows_event(str(event.type)) or not observation.allows_decoration(str(event.type)):
		return
	# Birth/brood/courtship/death get priority over routine feeding labels.
	var important: bool = str(event.type) in ["creature.territory.claim","creature.territory.warning","creature.territory.retreat","creature.life.arrival","creature.life.birth","creature.life.brood","creature.life.courtship","creature.life.mutation","creature.life.death","creature.territory.clash","creature.territory.takeover","creature.eco.capture","creature.eco.defense","creature.eco.strike","creature.eco.combat_retreat"]
	if expressions.size() >= 6:
		var replace_index := -1
		for i in range(expressions.size()):
			if not expressions[i].get("important",false):
				replace_index = i
				break
		if replace_index < 0 and not important:
			return
		expressions.remove_at(maxi(0,replace_index))
	event = event.duplicate(true)
	event.important = important
	event.age = 0.0
	event.duration=3.8 if important else 1.6
	expressions.append(event)

func pairing_action(name: String) -> void:
	if pairing.is_empty() or runtime_dir.is_empty():
		return
	var file:=FileAccess.open(runtime_dir.path_join(name),FileAccess.WRITE)
	if file!=null:
		file.close()

func set_observation(center:Vector2,zoom:float) -> bool:
	if not observation.configure(center,zoom):
		return false
	observation.manual()
	observe_local_at=Time.get_unix_time_from_system()
	if weed_layer!=null:
		weed_layer.transform=observation.matrix()
	queue_redraw()
	return true

# Compose presentation transforms without touching Node2D/simulation/world coordinates.
func world_draw_transform() -> void:
	if not shared_tile_camera.is_empty():
		draw_set_transform_matrix(SharedObservation.tile_scene_matrix(shared_tile_camera))
		return
	draw_set_transform_matrix(observation.matrix())

func object_draw_transform(pos:Vector2,rotation:float,scale_value:Vector2) -> void:
	if not shared_tile_camera.is_empty():
		draw_set_transform_matrix(Transform2D(rotation,scale_value*float(shared_tile_camera.scale),0.0,SharedObservation.tile_point(shared_tile_camera,pos)))
		return
	draw_set_transform_matrix(observation.matrix()*Transform2D(rotation,scale_value,0.0,pos))

func scene_visible(pos:Vector2,radius:float) -> bool:
	if not shared_tile_camera.is_empty():
		return Rect2(Vector2.ZERO,SIZE).grow(radius).has_point(pos)
	return observation.visible(pos,radius)

func _unhandled_input(event: InputEvent) -> void:
	if render_suspended or not switch_phase.is_empty():
		return
	if album_browser_open and event is InputEventKey and event.pressed and not event.echo:
		if event.keycode==KEY_ESCAPE or (event.shift_pressed and event.keycode==KEY_F8):
			close_album_browser()
		elif event.keycode==KEY_LEFT:
			album_step(-1)
		elif event.keycode==KEY_RIGHT:
			album_step(1)
		elif observe_keyboard_mode and event.keycode==KEY_TAB:
			album_focus_index=posmod(album_focus_index+(-1 if event.shift_pressed else 1),3)
			queue_redraw()
		elif observe_keyboard_mode and event.keycode in [KEY_ENTER,KEY_KP_ENTER,KEY_SPACE]:
			if album_focus_index==1:
				close_album_browser()
			else:
				album_step(-1 if album_focus_index==0 else 1)
		get_viewport().set_input_as_handled()
		return
	if event is InputEventKey and event.pressed and not event.echo and observation_keyboard(event):
		get_viewport().set_input_as_handled()
		return
	# Local inspection keys must not wait for or mutate the simulation.
	if event is InputEventKey and event.pressed and not event.echo and not pairing.get("open",false) and not pairing.get("resetPending",false):
		# Keep existing debug shortcuts: modified keys are presentation only.
		if event.shift_pressed:
			match event.keycode:
				KEY_F5:
					shared_tile_enabled=not shared_tile_enabled
					if shared_tile_enabled: shared_atlas_enabled=false
					if not shared_tile_enabled and not shared_atlas_enabled and not shared_panel_enabled:
						shared_observation.hide()
					shared_panel_rect=Rect2()
					queue_redraw()
					return
				KEY_F6:
					shared_panel_enabled=not shared_panel_enabled
					if not shared_panel_enabled and not shared_atlas_enabled and not shared_tile_enabled:
						shared_observation.hide()
						shared_panel_rect=Rect2()
					queue_redraw()
					return
				KEY_F7:
					shared_atlas_enabled=not shared_atlas_enabled
					if shared_atlas_enabled: shared_tile_enabled=false
					if not shared_atlas_enabled and not shared_panel_enabled and not shared_tile_enabled:
						shared_observation.hide()
					shared_panel_rect=Rect2()
					queue_redraw()
					return
				KEY_F8:
					if observe_controls_visible():
						toggle_album_browser()
					return
				KEY_F9:
					if observe_controls_visible():
						toggle_observe_child_filter()
					return
				KEY_F10:
					if album_safe() and observation_album.request(scope_cache):
						album_draw_meta.clear()
						queue_redraw()
					return
				KEY_F12:
					observe_local_at=Time.get_unix_time_from_system()
					var uid:String=observation.nearest(render_world.creatures,observation.center)
					if not uid.is_empty():
						observation.follow(uid)
					return
				KEY_F11:
					observe_local_at=Time.get_unix_time_from_system()
					observation.automatic()
					return
				KEY_HOME:
					observe_local_at=Time.get_unix_time_from_system()
					observation.manual()
					return
		match event.keycode:
			KEY_F12:
				set_observation(observation.center,1.0 if observation.zoom>=4.0 else observation.zoom*2.0)
				return
			KEY_HOME:
				set_observation(SIZE*0.5,1.0)
				return
			KEY_LEFT,KEY_RIGHT,KEY_UP,KEY_DOWN:
				var direction:=Vector2(float(int(event.keycode==KEY_RIGHT)-int(event.keycode==KEY_LEFT)),float(int(event.keycode==KEY_DOWN)-int(event.keycode==KEY_UP)))
				set_observation(observation.center+direction*80.0/observation.zoom,observation.zoom)
				return
	# The project already emulates mouse from touch. Consume the one
	# left-button event before simulation synchronization or feeding.
	if event is InputEventMouseButton and event.pressed and event.button_index==MOUSE_BUTTON_LEFT:
		if shared_panel_safe() and shared_panel_rect.has_point(get_global_transform_with_canvas().affine_inverse()*event.position):
			get_viewport().set_input_as_handled()
			return
		if observe_touch(get_global_transform_with_canvas().affine_inverse()*event.position):
			get_viewport().set_input_as_handled()
			return
	if async_sim and ((event is InputEventMouseButton and event.pressed) or (event is InputEventKey and event.pressed and not event.echo)):
		finish_async(true)
	if event is InputEventMouseButton and event.pressed and event.button_index==MOUSE_BUTTON_LEFT and not pairing.is_empty():
		var pos: Vector2 = get_global_transform_with_canvas().affine_inverse()*event.position
		var hud:=DisplayContract.hud_rects(Vector2(get_window().size),presentation_orientation)
		if pairing.get("resetPending",false):
			if hud.confirm.has_point(pos):
				pairing_action("pair-reset")
			return
		if pairing.get("open",false):
			return
		if hud.pair.has_point(pos):
			pairing_action("pair-open")
			return
		if hud.reset.has_point(pos) and int(pairing.get("count",0))>0:
			pairing_action("pair-reset")
			return
	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		var local_pos: Vector2 = get_global_transform_with_canvas().affine_inverse()*event.position
		if sim.world_ready and Rect2(Vector2.ZERO,SIZE).has_point(local_pos):
			sim.drop_food(observation.to_world(local_pos).x)
	if event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_F2:
				pairing_action("pair-open")
			KEY_F1:
				pairing_action("pair-reset")
			KEY_SPACE:
				if sim.world_ready and not pairing.get("open",false) and not pairing.get("resetPending",false):
					sim.drop_food(observation.center.x)
			KEY_F11:
				if DisplayServer.get_name()=="headless":
					return
				var full := DisplayServer.window_get_mode() == DisplayServer.WINDOW_MODE_FULLSCREEN
				DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED if full else DisplayServer.WINDOW_MODE_FULLSCREEN)
			KEY_F3:
				debug_visible = not debug_visible
			KEY_F4:
				scale_mode = (scale_mode + 1) % SCALE_NAMES.size()
			KEY_F5:
				if scenes.lifetime_path.is_empty():
					sim.life.time_scale = 10 if sim.life.time_scale == 1 else 1
			KEY_F6:
				# Standalone debug shortcut must not bypass a persisted owner policy.
				if scenes.mode_path.is_empty():
					var index: int = Simulation.Life.MODES.find(sim.life.mode)
					sim.life.set_mode(Simulation.Life.MODES[(index+1)%3])
			KEY_F7:
				territory_visible = not territory_visible
			KEY_F8:
				if sim.world_ready:
					scenes.cycle()
				scale_mode=int(scenes.visual.scale)
			KEY_F9:
				if persistence.enabled:
					persistence.save()
			KEY_F10:
				if not graphics_configured and thermal_level==0 and memory_level==0:
					quality.cycle()
					requested_quality=0 if quality.automatic else quality.tier+1
			KEY_ESCAPE:
				if DisplayServer.window_get_mode() == DisplayServer.WINDOW_MODE_FULLSCREEN:
					DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED)
				else:
					get_tree().quit()

func glow(points: PackedVector2Array, color: Color, width: float = 2.4) -> void:
	var glow_level: float=float(scenes.visual.get("glow",1.0))
	if glow_level>0.0 and quality.tier>0:
		if quality.tier==2:
			draw_polyline(points, Color(color, 0.10*glow_level), width * 3.8, true)
		draw_polyline(points, Color(color, 0.24*glow_level), width * 2.0, true)
	draw_polyline(points, color, width, quality.tier>0)

func path(coords: Array, color: Color, width: float = 2.4) -> void:
	var points := PackedVector2Array()
	for xy in coords:
		points.append(Vector2(float(xy[0]), float(xy[1])))
	glow(points, color, width)

func ring(pos: Vector2, radius: float, color: Color, width: float = 1.6) -> void:
	if quality.tier>0:
		draw_arc(pos, radius, 0, TAU, quality.arc_segments(), Color(color, 0.15), width * 3, true)
	draw_arc(pos, radius, 0, TAU, quality.arc_segments(), color, width, quality.tier>0)

func _draw() -> void:
	shared_tile_drawn={}
	if not switch_phase.is_empty() and switch_phase not in ["frame","verify_frame","verified"]:
		draw_rect(Rect2(Vector2.ZERO,SIZE),BG)
		return
	if not initialized or render_world==null or render_suspended:
		return
	album_draw_private=false
	album_public_drawn=false
	draw_world=scope_cache.duplicate(true)
	observe_drawn_request.clear()
	if not observe_pending_frame.is_empty():
		var cmd:Dictionary=observe_pending_frame.duplicate(true)
		observe_pending_frame.clear()
		if live_capture_safe() and observation.mode==cmd.get("mode") and (observation.mode!="follow" or observation.target_uuid==cmd.get("uuid")) and float(cmd.issuedAt)>observe_local_at:
			observe_drawn_request=cmd
	if observation_album.pending:
		# This is the drawn camera context, not a fabricated sighting or
		# historical event. A target can be outside the visible rectangle.
		album_draw_meta={"scope":draw_world.duplicate(true),"capturedAt":Time.get_unix_time_from_system(),"lifeClock":float(render_world.life.clock),"cameraMode":observation.mode,"cameraTargetUUID":observation.target_uuid,"directorEventKind":observation.last_event,"cameraRevision":observation.revision}
	var draw_started:=Time.get_ticks_usec()
	presentation_draw_key=presentation_geometry_key
	shared_tile_camera={}
	shared_panel_rect=Rect2()
	var tiled:bool=draw_shared_tile(Time.get_ticks_msec())
	world_draw_transform()
	var t := visual_time
	if weed_layer==null or tiled:
		for i in range(ceili(float(scenes.visual.get("seaweed",16))*quality.density())):
			var x := 25.0+float(i)*1230.0/maxf(1.0,float(ceili(float(scenes.visual.get("seaweed",16))*quality.density())))
			var h := float(45 + (i * 29) % 95)
			var pts := PackedVector2Array()
			for j in range(21):
				var f := float(j) / 20.0
				pts.append(Vector2(x + sin(t * 1.1 + f * 4.5 + i) * 16.0 * f, SIZE.y - 5 - h * f))
			glow(pts, Color("#36E7A2"), 2.1)
	var habitat:Dictionary=render_world.ecology.get("regional_environment",{}) if async_sim else sim.ecology.habitat.summary()
	if not str(habitat.get("biomeId","")).is_empty():
		if not bool(habitat.get("surfaceAccess",true)):
			draw_rect(Rect2(Vector2.ZERO,SIZE),Color(0.01,0.025,0.08,0.50))
		else:
			var habitat_dim:float=0.20*(1.0-float(habitat.get("daylight",1.0)))
			draw_rect(Rect2(Vector2.ZERO,SIZE),Color(0,0,0,habitat_dim))
			var ice:float=float(habitat.get("seaIce",0.0))
			if ice>=0.05:
				# Same two openings as the air-seeking simulation, no collision mesh.
				var half:float=float(habitat.get("openingHalfWidth",42.0))
				for bounds in [Vector2(0,320.0-half),Vector2(320.0+half,960.0-half),Vector2(960.0+half,1280)]:
					draw_rect(Rect2(bounds.x,0,bounds.y-bounds.x,24.0+ice*12.0),Color(0.64,0.85,0.94,0.25+ice*0.65))
			if bool(habitat.get("iceNursery",false)):
				draw_rect(Rect2(584,17,112,19),Color(0.76,0.9,0.95,0.92))
			if bool(habitat.get("shoreNursery",false)):
				draw_rect(Rect2(58,17,104,19),Color(0.73,0.62,0.42,0.9))
	if ambient_ready:
		draw_multimesh(ambient.mesh,ambient.texture)
	else:
		for i in range(ceili(float(scenes.visual.get("bubbles",24))*quality.density())):
			var p := Vector2(18 + (i * 137) % 1230 + sin(t * 0.9 + i) * 7, SIZE.y - fposmod(t * (18 + i % 5 * 5) + i * 83, SIZE.y))
			ring(p, float(2 + i % 6), Color("#428EAF"), 1.0)
	for d in decoration_cache:
		if int(d.z)<=0:
			_draw_decoration(d)
	# Loose interaction props are detached from immutable decorations.
	if scenes.preview.is_empty():
		var props:Array=render_world.get("cognitionObjects",[]) if async_sim else sim.micro_runtime.objects.projection()
		for prop in props:
			var pos:Vector2=prop.position
			if scene_visible(pos,8.0):
				draw_circle(pos,4.0,Color("#D9BD99"))
				draw_arc(pos,4.0,0.0,PI,8,Color("#FFF0D0"),1.0,true)
	# Mineral structure is independent of living creature sprites and persists
	# after a coral colony dies. The render mesh is bounded to 48 cells.
	if scenes.preview.is_empty():
		# Reuse the normalized habitat view for both live objects and detached snapshots.
		var regional:Dictionary=habitat
		var bed:Dictionary=regional.get("bed",{})
		for key in bed.get("cells",{}):
			var patch:Dictionary=bed.cells[key]
			var index:int=int(key)
			var p:=Vector2(40.0+float(index%16)*80.0,550.0+float(floori(float(index)/16.0))*60.0)
			var reef_height:=clampf(float(patch.reef)*7.0,0.0,42.0)
			if reef_height>0.5:
				draw_colored_polygon(PackedVector2Array([p+Vector2(-29,8),p+Vector2(-20,-reef_height*0.55),p+Vector2(-5,-reef_height),p+Vector2(12,-reef_height*0.7),p+Vector2(29,8)]),Color("#807C77"))
			if float(patch.sediment)>0.05:
				draw_rect(Rect2(p+Vector2(-32,8),Vector2(64.0,minf(6.0,float(patch.sediment)))),Color("#837961"))
			for j in range(4):
				var blade:=maxf(float(patch.grass)*28.0,float(patch.algae)*45.0)
				if blade>1.0:
					var base:=p+Vector2(-21.0+float(j)*14.0,6.0)
					draw_line(base,base+Vector2(float(j%2)*8.0-4.0,-blade),Color("#527E65"),2.0)
		if bool(regional.get("vent",{}).get("enabled",false)):
			draw_colored_polygon(PackedVector2Array([Vector2(619,620),Vector2(627,576),Vector2(652,576),Vector2(663,620)]),Color("#575A60"))
	if territory_visible and scenes.preview.is_empty():
		for site in render_world.ecology.territory.sites:
			var tint := Color("#64DDBD") if site.owner!="" else Color("#526878")
			if render_world.ecology.territory.contests.has(site.id):
				tint=Color("#FF996B")
			draw_arc(site.pos,float(site.radius),0,TAU,48,Color(tint,0.45),1.6,true)
	for item in render_world.ecology.detritus:
		if item.get("kind","")=="feces":
			var radius:=clampf(sqrt(float(item.amount))*2.4,1.8,6.0)
			draw_circle(item.pos,radius,Color("#A67D49"),true)
			draw_circle(item.pos+Vector2(radius*0.8,-radius*0.7),radius*0.6,Color("#B38B58"),true)
		else:
			draw_circle(item.pos,clampf(float(item.amount)*1.2,1.0,5.0),Color("#9B8660"),true)
	for food in render_world.foods:
		var c := Color("#FFDC72")
		draw_circle(food.pos, 6.0, Color(c, 0.12))
		draw_circle(food.pos, 2.8, c)
	for brood in render_world.life.broods:
		if brood.kind not in ["egg","bud"]:
			continue
		var p: Vector2 = brood.pos
		if not scene_visible(p,30.0):
			continue
		for i in range(int(brood.count)):
			ring(p+Vector2((i-(float(brood.count)-1.0)/2.0)*10.0,8.0+sin(i*2.0)*3.0),3.5,Color("#F4BB75"),1.3)
	var projected_scale:=maxf(0.01,minf(float(get_window().size.x)/SIZE.x,float(get_window().size.y)/SIZE.y))
	# The bounded tile path is not culled using the independent zoom
	# camera. Ordinary rendering keeps its existing LOD and batching.
	var render_plan:Dictionary={"individual":render_world.creatures.duplicate(),"schools":[]} if tiled else render_lod.plan(render_world.creatures,visual_positions,observation,projected_scale)
	var ordered: Array = render_plan.individual
	ordered.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a.pos.y < b.pos.y)
	if batch_creatures and not tiled:
		sprite_batch.begin()
		for band in range(4):
			for creature in ordered:
				if clampi(floori(float(creature.pos.y)/180.0),0,3)!=band:
					continue
				_draw_creature(creature,band)
			sprite_batch.flush(self,band)
			world_draw_transform()
	else:
		for creature in ordered:
			_draw_creature(creature)
	world_draw_transform()
	for group in render_plan.schools:
		var tint:Color=Simulation.Life.color_for(group.sample)
		# Draw a bounded cluster glyph instead of one mark per member.
		var radius:=clampf(3.0+sqrt(float(group.count)),4.0,12.0)
		for i in range(mini(5,int(group.count))):
			var offset:=Vector2.from_angle(float(i)*TAU/5.0)*radius*0.65
			var p:Vector2=group.position+offset
			draw_colored_polygon(PackedVector2Array([p+Vector2(-3,-2),p+Vector2(4,0),p+Vector2(-3,2)]),Color(tint,0.8))
		draw_string(ThemeDB.fallback_font,group.position+Vector2(radius,-radius),str(group.count),HORIZONTAL_ALIGNMENT_LEFT,-1,11,tint)
	for d in decoration_cache:
		if int(d.z)>0:
			_draw_decoration(d)
	var dim: float=1.0-float(scenes.visual.get("brightness",1.0))*scenes.daylight()
	if dim>0.0:
		draw_rect(Rect2(Vector2.ZERO,SIZE),Color(0,0,0,dim))
	var font := ThemeDB.fallback_font
	for c in ordered:
		var pos: Vector2=visual_positions.get(c.uuid,c.pos)
		if c.action not in ["courtship","challenge","defend","intervene","combat_retreat"] and not c.brooding:
			continue
		if not scene_visible(pos,30.0):
			continue
		if scenes.shows_event("creature.life.courtship") and c.action=="courtship":
			var center: Vector2=pos+Vector2(0,-34.0+sin(visual_time*3.0)*3.0)
			ring(center,5.5,Color("#FF90C0"),1.8)
		elif scenes.shows_event("creature.territory.clash") and c.action=="challenge":
			ring(pos,22.0+sin(visual_time*6.0)*4.0,Color("#FF9875"),1.8)
		elif scenes.shows_event("creature.eco.defense") and c.action in ["defend","intervene"]:
			ring(pos,26.0+sin(visual_time*7.0)*5.0,Color("#85CFFF"),2.0)
		elif scenes.shows_event("creature.eco.combat_retreat") and c.action=="combat_retreat":
			ring(pos,18.0,Color("#F7B77D"),1.4)
		if scenes.shows_event("creature.life.brood") and c.brooding:
			ring(pos+Vector2(0,16),8.0,Color("#F4BB75"),1.5)
	for event in expressions:
		var pos: Vector2 = event.position
		var label: String = event.text
		if not scenes.shows_event(str(event.type)):
			continue
		if not scene_visible(pos,50.0):
			continue
		var tint := Color("#FFDA73")
		if str(event.type).begins_with("creature.life."):
			tint = Color("#FF90C0")
			if event.type == "creature.life.courtship":
				for side in [-1,1]:
					var center: Vector2 = pos+Vector2(side*11.0,-46.0-float(event.age)*16.0)
					var points := PackedVector2Array()
					for i in range(33):
						var a := float(i)*TAU/32.0
						points.append(center+Vector2(16.0*pow(sin(a),3.0),-(13.0*cos(a)-5.0*cos(2*a)-2.0*cos(3*a)-cos(4*a)))*0.36)
					glow(points,Color(tint,1.0-float(event.age)/float(event.get("duration",1.6))),1.5)
				label = ""
			elif event.type in ["creature.life.arrival","creature.life.birth"]:
				tint = Color("#83EFB8")
				var progress:=clampf(float(event.age)/float(event.duration),0.0,1.0)
				_draw_hatch_shell(pos,progress,tint)
				for i in range(3):
					ring(pos,10.0+float(i)*12.0+progress*55.0,Color(tint,(1.0-progress)*0.8),1.7)
				for i in range(6):
					var ray:=Vector2.from_angle(float(i)*TAU/6.0+progress)
					draw_circle(pos+ray*(12.0+progress*56.0),2.0,Color(tint,1.0-progress))
			elif event.type == "creature.life.mutation":
				tint = Color("#F6D26E")
			elif event.type == "creature.life.death":
				tint = Color("#A4B1C4")
		elif str(event.type).begins_with("creature.territory."):
			tint=Color("#76DCEB") if event.type in ["creature.territory.claim","creature.territory.takeover"] else Color("#FF9875")
			if event.type=="creature.territory.clash":
				for i in range(8):
					var ray := Vector2.from_angle(float(i)*TAU/8.0)
					var radius := 8.0+float(event.age)*20.0
					glow(PackedVector2Array([pos+ray*radius,pos+ray*(radius+10.0)]),Color(tint,1.0-float(event.age)/1.6),1.4)
		elif str(event.type).begins_with("creature.eco."):
			tint=Color("#8CE6C0") if event.type=="creature.eco.symbiosis" else Color("#FFC074")
			if event.type in ["creature.eco.defense","creature.eco.strike"]:
				for i in range(3):
					ring(pos,12.0+float(i)*9.0+float(event.age)*18.0,Color(tint,maxf(0.0,1.0-float(event.age)/float(event.duration))),1.6)
		elif event.type == "creature.escape.ink":
			tint = Color("#BA86FF")
			for i in range(6):
				var offset := Vector2(cos(i * TAU / 6.0), sin(i * TAU / 6.0)) * (10.0 + float(event.age) * 34.0)
				draw_circle(pos + offset, 6.0 + float(event.age) * 7.0, Color(tint, 0.15 * (1.0 - float(event.age) / float(event.get("duration",1.6)))))
		elif event.type == "creature.surface":
			tint = Color("#8CEBFF")
			for i in range(3):
				ring(pos + Vector2((i - 1) * 14.0, -16.0 - float(event.age) * 22.0 - i * 7.0), 3.0 + i, Color(tint, 0.6))
		var screen_scale:=maxf(0.2,minf(float(get_window().size.x)/1280.0,float(get_window().size.y)/720.0))
		var size:=clampi(ceili(11.0/screen_scale),16,34)
		pos += Vector2(-font.get_string_size(label, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x * 0.5, -35.0 - float(event.age) * 16.0)
		draw_string(font, pos, label, HORIZONTAL_ALIGNMENT_LEFT, -1, size, Color(tint, maxf(0.0,1.0 - float(event.age) / float(event.duration))))
	if tiled:
		finish_shared_tile()
		draw_us=Time.get_ticks_usec()-draw_started
		return
	# HUD and pairing always use unzoomed coordinates. Night dimming
	# changes pixels only and leaves pairing controls readable.
	draw_set_transform(Vector2.ZERO)
	if observe_night_dim>0.0 and sim.world_ready:
		draw_rect(Rect2(Vector2.ZERO,SIZE),Color(0,0,0,observe_night_dim))
	if debug_visible and not pairing.get("open",false) and not pairing.get("resetPending",false):
		var debug_rect:Rect2=DisplayContract.hud_rects(Vector2(get_window().size),presentation_orientation).debug
		draw_rect(debug_rect,Color("#102331c0"))
		var row_h:=debug_rect.size.y/4.0
		var lines:Array[String]=[
			"FPS %d | %s | population %d" % [Engine.get_frames_per_second(),Quality.NAMES[quality.tier],render_world.creatures.size()],
			"Life %s | births %d | deaths %d" % [render_world.life.mode,render_world.life.births,render_world.life.deaths],
			"O2 %.0f | water %.0f | food %d" % [render_world.ecology.oxygen,render_world.ecology.quality,render_world.foods.size()],
			"Tick %.1f ms | lost %.1fs" % [float(render_world.tick_us)/1000.0,dropped_sim_seconds]]
		for i in range(lines.size()):
			hud_text(font,lines[i],Rect2(debug_rect.position+Vector2(0,row_h*i),Vector2(debug_rect.size.x,row_h)),30,Color.WHITE)
	if not sim.world_ready and not pairing.get("open",false) and not pairing.get("resetPending",false):
		var setup_font:=ThemeDB.fallback_font
		var hint: String="Pair your phone to configure your ocean" if int(pairing.get("count",0))==0 else "Choose your ocean and confirm in NeonOcean App"
		var safe:=DisplayContract.safe_canvas(Vector2(get_window().size),presentation_orientation)
		var panel:=Rect2(safe.position+Vector2(0,safe.size.y*0.32),Vector2(safe.size.x,safe.size.y*0.32))
		draw_rect(panel,Color("#102331"))
		hud_text(setup_font,hint,panel,40,Color("#b5e8f5"))
	draw_shared_observation(font)
	draw_observe_controls(font)
	draw_pairing()
	album_public_drawn=not album_browser_open and not album_draw_private and not pairing.get("open",false) and not pairing.get("resetPending",false)
	draw_us=Time.get_ticks_usec()-draw_started

func hud_text(font:Font,value:String,rect:Rect2,wanted:int,tint:Color) -> void:
	var font_size:=mini(wanted,maxi(16,int(rect.size.y*0.72)))
	while font_size>16 and font.get_string_size(value,HORIZONTAL_ALIGNMENT_LEFT,-1,font_size).x>rect.size.x-20.0:
		font_size-=1
	draw_string(font,rect.position+Vector2(10.0,(rect.size.y+font.get_ascent(font_size)-font.get_descent(font_size))*0.5),value,HORIZONTAL_ALIGNMENT_CENTER,rect.size.x-20.0,font_size,tint)

func draw_pairing() -> void:
	if pairing.is_empty():
		return
	var font:=ThemeDB.fallback_font
	var hud:=DisplayContract.hud_rects(Vector2(get_window().size),presentation_orientation)
	var pair_rect:Rect2=hud.pair
	var reset_rect:Rect2=hud.reset
	var modal:Rect2=hud.modal
	var confirm:Rect2=hud.confirm
	var small:=pair_rect.size.y>80.0
	draw_rect(pair_rect,Color("#102b3e"))
	hud_text(font,str(pairing.get("name","NeonOcean")),Rect2(pair_rect.position,Vector2(pair_rect.size.x,pair_rect.size.y*0.5)),34 if small else 25,Color("#6be4ff"))
	hud_text(font,"Add phone | F2",Rect2(pair_rect.position+Vector2(0,pair_rect.size.y*0.5),Vector2(pair_rect.size.x,pair_rect.size.y*0.5)),34 if small else 23,Color.WHITE)
	if int(pairing.get("count",0))>0:
		draw_rect(reset_rect,Color("#102b3e"))
		hud_text(font,"Unbind all",reset_rect,32 if small else 25,Color("#ffcb80"))
	if pairing.get("resetPending",false):
		draw_rect(modal,Color("#132431"))
		hud_text(font,"Remove all phone permissions?",Rect2(modal.position+Vector2(12,20),Vector2(modal.size.x-24,90)),44 if small else 38,Color.WHITE)
		hud_text(font,"Tap Confirm or press F1 again.",Rect2(modal.position+Vector2(12,110),Vector2(modal.size.x-24,64)),36 if small else 30,Color("#ffcb80"))
		draw_rect(confirm,Color("#65442f"))
		hud_text(font,"Confirm unbind all phones",confirm,40 if small else 33,Color.WHITE)
	elif pairing.get("open",false):
		draw_rect(modal,Color("#102331"))
		var row_h:=modal.size.y/4.0
		hud_text(font,"PAIR YOUR OCEAN",Rect2(modal.position,Vector2(modal.size.x,row_h)),48 if small else 42,Color("#6be4ff"))
		var code=pairing.get("code")
		hud_text(font,str(code) if code!=null else "Connect in NeonOcean App",Rect2(modal.position+Vector2(0,row_h),Vector2(modal.size.x,row_h)),76 if code!=null else 40,Color.WHITE)
		hud_text(font,"Enter code in system Bluetooth prompt",Rect2(modal.position+Vector2(0,row_h*2),Vector2(modal.size.x,row_h)),36 if small else 28,Color("#9bbdca"))
		hud_text(font,"%d seconds remaining" % int(pairing.get("remaining",0)),Rect2(modal.position+Vector2(0,row_h*3),Vector2(modal.size.x,row_h)),36 if small else 28,Color.WHITE)

func _draw_decoration(d: Dictionary) -> void:
	var p := Vector2(float(d.x)*1280.0,float(d.y)*720.0)
	var c := Color(str(d.color))
	object_draw_transform(p,deg_to_rad(float(d.rotation)),Vector2.ONE*float(d.scale))
	var kind: String=d.kind
	var tex: Texture2D=null
	if cached_renderer:
		tex=decor_textures.get_texture(kind,quality.tier if float(scenes.visual.get("glow",1.0))>0.0 else 0)
	if tex!=null:
		draw_texture(tex,Vector2(-104,-104),c)
	else:
		for stroke in decor_geometry.generate_decor(kind,visual_time,c):
			glow(stroke.points,stroke.color,float(stroke.width))
	world_draw_transform()

func _draw_creature(c: Dictionary,band: int=-1) -> void:
	var spec: Dictionary = c.spec
	var color: Color = Simulation.Life.color_for(c)
	var s: float = float(spec.scale) * Simulation.Life.size_factor(c)
	for event in expressions:
		if event.type in ["creature.life.arrival","creature.life.birth"] and event.get("uuid","")==c.uuid:
			var reveal:=smoothstep(0.28,0.67,float(event.age)/float(event.duration))
			s*=reveal
			if reveal<0.01:
				return
			break
	var shape: String = spec.shape
	if scale_mode == 1:
		s *= 1.18 if Simulation.Behavior.MIGRATORY.has(shape) else 0.82
	elif scale_mode == 2:
		s *= 0.72 if Simulation.Behavior.MIGRATORY.has(shape) else 1.12
	var frequency := 7.0
	if shape in ["whale", "orca", "turtle", "humpback", "sperm"]:
		frequency = 2.4
	elif shape in ["squid", "shrimp", "krill"]:
		frequency = 12.0
	var wave := sin(visual_time * frequency + float(c.phase)) * 5.0
	var direction: float = float(c.dir)
	if shape in ["jelly", "squid", "coral", "anemone", "seaweed", "starfish", "phyto", "zoo", "octopus"]:
		direction = 1.0
	var pulse := 1.0
	if shape in ["jelly", "anemone", "octopus"]:
		pulse += sin(visual_time * 2.5 + float(c.phase)) * 0.09
	var render_pos: Vector2=visual_positions.get(c.uuid,c.pos) if interpolate_motion else c.pos
	if shared_tile_camera.is_empty() and render_lod.simplified.get(c.uuid,false):
		world_draw_transform()
		draw_circle(render_pos,maxf(1.5,s*15.0),color)
		return
	object_draw_transform(render_pos,0.0,Vector2(s * direction * pulse,s / pulse))
	var visual_shape: String=Geometry.visual_key(spec)
	var frame: int=creature_cache.frame_for(visual_shape,visual_time,float(c.phase))
	var tier: int=quality.tier if float(scenes.visual.get("glow",1.0))>0.0 else 0
	var tex: Texture2D=null
	var appearance:Dictionary=spec.get("appearance",{})
	if cached_renderer and appearance.is_empty():
		tex=creature_cache.request(visual_shape,frame,tier)
	if tex!=null:
		var transform_2d:=observation.matrix()*Transform2D(0.0,Vector2(s*direction*pulse,s/pulse),0.0,render_pos)
		if creature_cache.atlas_enabled:
			draw_texture_rect_region(tex,Rect2(-104,-104,208,208),creature_cache.region(false),color,false,true)
		elif band>=0:
			sprite_batch.add(tex,transform_2d,color,band)
		else:
			draw_texture(tex,Vector2(-104,-104),color)
		if visual_shape=="clownfish":
			var stripe: Texture2D=creature_cache.stripe(visual_shape,frame,tier)
			if stripe!=null:
				if creature_cache.atlas_enabled:
					draw_texture_rect_region(stripe,Rect2(-104,-104,208,208),creature_cache.region(true),Color("#F4EDFF"),false,true)
				elif band>=0:
					sprite_batch.add(stripe,transform_2d,Color("#F4EDFF"),band,true)
				else:
					draw_texture(stripe,Vector2(-104,-104),Color("#F4EDFF"))
	else:
		var shared_draw: Array[Dictionary]=geometry.shared_strokes(visual_shape,frame,color,appearance)
		if not shared_draw.is_empty():
			for stroke in shared_draw:
				glow(stroke.points,stroke.color,float(stroke.width))
			if not appearance.is_empty() and not Geometry.CREATOR_SHAPES.has(visual_shape):
				_draw_custom_marks(shape,appearance,sin(float(frame)*TAU/12.0)*5.0)
		else:
			for stroke in geometry.generate(visual_shape,visual_time,wave,color):
				glow(stroke.points,stroke.color,float(stroke.width))
			if not appearance.is_empty():
				_draw_custom_marks(shape,appearance,wave)
	world_draw_transform()


# Small render-only overlay; no extra textures or per-species cache keys.
func _draw_custom_marks(shape:String,appearance:Dictionary,wave:float) -> void:
	var accent:=Color(str(appearance.get("accent","#F4EDFF")))
	var fin:=Color(str(appearance.get("finColor","#F4EDFF")))
	var extent:=Vector2(24,12)
	if shape in ["whale","orca","humpback","sperm","pilot","shark"]:
		extent=Vector2(38,14)
	elif shape=="jelly":
		extent=Vector2(15,6)
	elif shape=="turtle":
		extent=Vector2(20,14)
	if appearance.get("pattern")=="stripes":
		for i in [-1,0,1]:
			path([[float(i)*extent.x*0.55,-extent.y],[float(i)*extent.x*0.55+3,0],[float(i)*extent.x*0.55,extent.y]],accent,2.0)
	elif appearance.get("pattern")=="spots":
		for i in [-1,0,1]:
			ring(Vector2(float(i)*extent.x*0.65,4.0*float(i%2)),3.0,accent,1.8)
	match shape:
		"fish":
			path([[-34,-12+wave],[-16,0],[-34,12-wave]],fin,2.6)
		"clownfish":
			path([[-38,0],[-53,-19+wave],[-53,19-wave],[-38,0]],fin,2.6)
		"shark":
			path([[-18,-17],[-2,-41],[9,-16]],fin,2.6)
		"whale","orca":
			path([[-13,20],[-32,36],[-44,26],[-32,17]],fin,2.6)
		"dolphin":
			path([[-12,-21],[-11,-39],[7,-33],[4,-21]],fin,2.6)
		"turtle":
			path([[-22,-17],[-6,-34-wave],[8,-27],[-1,-19]],fin,2.6)
		"jelly":
			for x in [-14,0,14]:
				path([[x,4],[x+wave,17],[x,28]],fin,2.0)


# Visual only: shell opens in two halves, then fades as the real creature is revealed.
func _draw_hatch_shell(pos:Vector2,progress:float,tint:Color) -> void:
	if progress>=0.72:
		return
	var opening:=smoothstep(0.22,0.52,progress)
	var alpha:=1.0-smoothstep(0.52,0.72,progress)
	var radius:=18.0
	for side in [-1,1]:
		var points:=PackedVector2Array()
		for i in range(13):
			var angle:=PI*float(i)/12.0
			points.append(pos+Vector2(cos(angle)*radius,float(side)*sin(angle)*radius*1.3)+Vector2(float(side)*opening*12.0,float(side)*opening*16.0))
		glow(points,Color(tint,alpha),2.0)
		var crack:=PackedVector2Array()
		for i in range(7):
			crack.append(pos+Vector2(-radius+float(i)*radius/3.0,float(i%2)*4.0+float(side)*opening*16.0)+Vector2(float(side)*opening*12.0,0))
		glow(crack,Color(tint,alpha),1.5)
