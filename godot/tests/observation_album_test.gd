extends SceneTree
const Album=preload("res://render/observation_album.gd")
var failures:=0
func check(ok:bool,label:String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func _initialize() -> void:
	var root:String=OS.get_user_data_dir().path_join("observe-test-"+Crypto.new().generate_random_bytes(8).hex_encode())
	var image:=Image.create(1280,720,false,Image.FORMAT_RGB8)
	image.fill(Color.CORNFLOWER_BLUE)
	var meta:Dictionary={"scope":{"worldId":"legacy","worldEpoch":2},"capturedAt":100.0,"lifeClock":20.0,"cameraMode":"follow","cameraTargetUUID":"fixture","directorEventKind":"","cameraRevision":1}
	var job:=Thread.new()
	var started:Error=job.start(Album.write_entry.bind(root,image,meta))
	check(started==OK,"album worker started")
	if started!=OK:
		quit(1)
		return
	var receipt:Variant=job.wait_to_finish()
	check(receipt=="saved","album worker published")
	var dir:=DirAccess.open(root)
	if dir==null or dir.get_directories().size()!=1:
		check(false,"album single atomic entry")
		quit(1)
		return
	var id:String=dir.get_directories()[0]
	var path:String=root.path_join(id)
	var photo:=Image.load_from_file(path.path_join("photo.jpg"))
	var thumb:=Image.load_from_file(path.path_join("thumb.jpg"))
	check(photo!=null and photo.get_width()==768 and photo.get_height()==432,"bounded still")
	check(thumb!=null and thumb.get_width()==192 and thumb.get_height()==108,"worker thumbnail")
	var stored:Variant=JSON.parse_string(FileAccess.get_file_as_string(path.path_join("metadata.json")))
	check(stored is Dictionary and stored.get("entryId")==id and stored.get("cameraTargetUUID")=="fixture" and stored.get("scope",{}).get("worldEpoch")==2 and stored.get("lifeClock")==20.0,"frame association")
	var scope:Dictionary=meta.scope
	# JSON numbers decode as floats in Godot 4.3. Retain exact world identity
	# without rejecting equivalent integral epoch values or accepting coercion.
	check(Album.scope_matches(JSON.parse_string(JSON.stringify(scope)),scope),"JSON round-trip world scope")
	check(Album.scope_matches({"worldId":"legacy","worldEpoch":2.0},scope),"integral float epoch matches")
	for invalid_scope in [{"worldId":"legacy","worldEpoch":2.5},{"worldId":"legacy","worldEpoch":"2"},{"worldId":"legacy","worldEpoch":true},{"worldId":"legacy","worldEpoch":3},{"worldId":"other","worldEpoch":2},{"worldId":"legacy","worldEpoch":2,"extra":1},{"worldId":"legacy"},{"worldId":"legacy","worldEpoch":INF}]:
		check(not Album.scope_matches(invalid_scope,scope),"reject invalid or foreign scope")
	var later:Dictionary=meta.duplicate(true)
	later.capturedAt=200.0
	later.directorEventKind="creature.life.birth"
	check(Album.write_entry(root,Image.create(128,72,false,Image.FORMAT_RGB8),later)=="saved","second still")
	var foreign:Dictionary=meta.duplicate(true)
	foreign.scope={"worldId":"legacy","worldEpoch":3}
	check(Album.write_entry(root,Image.create(128,72,false,Image.FORMAT_RGB8),foreign)=="saved","foreign scope fixture")
	var pending_name:String="pending-"+"f".repeat(32)
	DirAccess.make_dir_absolute(root.path_join(pending_name))
	var reader:=Thread.new()
	var reader_error:Error=reader.start(Album.read_page.bind(root,scope,0))
	check(reader_error==OK,"album browser worker")
	if reader_error!=OK:
		quit(1)
		return
	var first:Dictionary=reader.wait_to_finish()
	check(first.get("status")=="ready" and first.get("total")==2 and first.get("item",{}).get("capturedAt")==200.0,"scope and descending capture order")
	check(first.get("item",{}).get("eventKind")=="creature.life.birth" and not first.get("item",{}).has("cameraTargetUUID"),"safe director context")
	check(first.get("image") is Image,"worker returns detached image")
	var second:Dictionary=Album.read_page(root,scope,1)
	check(second.get("item",{}).get("id")==id,"second chronological page")
	check(Album.read_page(root,{"worldId":"other","worldEpoch":2},0).get("total")==0,"other world unavailable")
	check(Album.read_page(root,scope,-1).get("status")=="invalid","invalid page")
	var events:Array=[{"source":"committed_event","id":"event-1","eventKind":"creature.life.birth","lifeClock":25.0,"recordedAt":150.0},{"source":"committed_event","id":"event-2","eventKind":"creature.life.rest","lifeClock":30.0,"recordedAt":null}]
	var mixed:Dictionary=Album.read_page(root,scope,1,events)
	check(mixed.get("total")==4 and mixed.get("status")=="event_only" and mixed.get("item",{}).get("id")=="event-1" and not mixed.has("image"),"chronological real event between stills")
	var unknown:Dictionary=Album.read_page(root,scope,3,events)
	check(unknown.get("item",{}).get("id")=="event-2" and unknown.get("item",{}).get("recordedAt")==null,"unknown recording date is not invented")
	var broken:=FileAccess.open(path.path_join("thumb.jpg"),FileAccess.WRITE)
	if broken!=null:
		broken.store_buffer(PackedByteArray([1,2,3]))
		broken.close()
	check(Album.read_page(root,scope,1).get("status")=="thumbnail_unavailable","corrupt thumbnail keeps metadata")
	for name in dir.get_directories():
		if name!=id:
			Album.discard(root.path_join(name))
	for i in range(Album.MAX_ENTRIES-1):
		var name:String="%032x" % (i+1)
		DirAccess.make_dir_absolute(root.path_join(name))
	check(Album.write_entry(root,Image.create(8,8,false,Image.FORMAT_RGB8),meta)=="album_full","hard quota rejects without eviction")
	for name in dir.get_directories():
		Album.discard(root.path_join(name))
	DirAccess.remove_absolute(root)
	check(Album.valid_readback_size(1920,1080),"bounded 1080p readback")
	check(not Album.valid_readback_size(3840,2160) and not Album.valid_readback_size(0,720),"reject oversized or invalid readback before allocation")
	var state=Album.new()
	check(state.request({"worldId":"legacy","worldEpoch":2}),"explicit request")
	check(not state.request({"worldId":"legacy","worldEpoch":2}),"single slot")
	state.cancel()
	check(not state.pending and state.last_status=="cancelled","scope cancel")
	if failures==0:
		print("OBSERVE local album: PASS")
	quit(0 if failures==0 else 1)
