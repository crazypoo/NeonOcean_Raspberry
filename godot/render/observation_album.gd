extends RefCounted
## Explicit local stills only. No capture loop, upload, ecology writes, or
## automatic deletion of existing memories. The owner thread performs one
## public viewport readback; JPEG conversion/thumbnail/disk are worker work.
const MAX_ENTRIES:=64
const MAX_EVENTS:=32
const MAX_TIMELINE:=MAX_ENTRIES+MAX_EVENTS
const MAX_PHOTO:=1048576
const MAX_THUMB:=131072
const MAX_READBACK_PIXELS:=2073600
const MAX_META:=4096
const COOLDOWN_US:=5000000
const ROOT:="user://observe-album"
var pending:bool=false
var requested_scope:Dictionary={}
var requested_at:int=0
var last_request:int=-COOLDOWN_US
var worker:Thread
var last_status:String="idle"
var slow_readbacks:int=0
var last_readback_us:int=0
var next_readback_at:int=0
var readback_attempts:int=0
var readback_rejected:int=0
var readback_max_us:int=0
var saved_count:int=0

func request(scope:Dictionary) -> bool:
	reap()
	var now:int=Time.get_ticks_usec()
	if pending or worker!=null or scope.is_empty() or now-last_request<COOLDOWN_US or now<next_readback_at:
		return false
	pending=true
	requested_scope=scope.duplicate(true)
	requested_at=now
	last_request=now
	last_status="pending"
	return true

func cancel() -> void:
	if pending:
		last_status="cancelled"
	pending=false
	requested_scope.clear()

func reap() -> void:
	if pending and Time.get_ticks_usec()-requested_at>2000000:
		cancel()
	if worker!=null and not worker.is_alive():
		var result:Variant=worker.wait_to_finish()
		last_status=str(result)
		if last_status=="saved":
			saved_count+=1
		worker=null

func dispose() -> void:
	cancel()
	if worker!=null:
		last_status=str(worker.wait_to_finish())
		worker=null

static func valid_readback_size(width:int,height:int) -> bool:
	return width>0 and height>0 and width<=4096 and height<=4096 and width*height<=MAX_READBACK_PIXELS

func capture(viewport:Viewport,meta:Dictionary,safe:bool) -> void:
	if not pending:
		return
	var wanted:Dictionary=requested_scope.duplicate(true)
	var expired:bool=Time.get_ticks_usec()-requested_at>2000000
	cancel()
	if not safe or expired or worker!=null or meta.get("scope")!=wanted:
		return
	var texture:ViewportTexture=viewport.get_texture()
	if texture==null or not valid_readback_size(texture.get_width(),texture.get_height()):
		readback_rejected+=1
		last_status="readback_size_budget"
		return
	readback_attempts+=1
	var started:int=Time.get_ticks_usec()
	var image:Image=texture.get_image()
	last_readback_us=Time.get_ticks_usec()-started
	readback_max_us=maxi(readback_max_us,last_readback_us)
	if last_readback_us>20000:
		slow_readbacks=mini(3,slow_readbacks+1)
	else:
		slow_readbacks=maxi(0,slow_readbacks-1)
	next_readback_at=Time.get_ticks_usec()+slow_readbacks*10000000
	if image==null or image.is_empty() or last_readback_us>100000:
		readback_rejected+=1
		last_status="readback_unavailable"
		return
	worker=Thread.new()
	var err:Error=worker.start(write_entry.bind(ProjectSettings.globalize_path(ROOT),image,meta.duplicate(true)))
	if err!=OK:
		worker=null
		last_status="worker_unavailable"
	else:
		last_status="saving"

static func entry_id(value:String) -> bool:
	if value.length()!=32:
		return false
	for c in value:
		if not "0123456789abcdef".contains(c):
			return false
	return true

static func bytes_to(path:String,data:PackedByteArray) -> bool:
	var file:=FileAccess.open(path,FileAccess.WRITE)
	if file==null:
		return false
	file.store_buffer(data)
	file.flush()
	var ok:bool=file.get_error()==OK
	file.close()
	return ok

static func discard(path:String) -> void:
	# Only a newly created private staging entry, never existing albums.
	for name in ["photo.jpg","thumb.jpg","metadata.json"]:
		DirAccess.remove_absolute(path.path_join(name))
	DirAccess.remove_absolute(path)

static func write_entry(root:String,image:Image,meta:Dictionary) -> String:
	if image==null or image.is_empty() or image.get_width()>4096 or image.get_height()>4096:
		return "invalid_image"
	var parent:=DirAccess.open(root.get_base_dir())
	if parent==null or parent.is_link(root.get_file()):
		return "storage_unavailable"
	if DirAccess.make_dir_recursive_absolute(root)!=OK and not DirAccess.dir_exists_absolute(root):
		return "storage_unavailable"
	var dir:=DirAccess.open(root)
	if dir==null or not dir.get_files().is_empty():
		return "storage_unavailable"
	var names:PackedStringArray=dir.get_directories()
	# Staging entries count against the limit after a crash. An unknown
	# directory or symlink closes admission rather than following it.
	if names.size()>=MAX_ENTRIES:
		return "album_full"
	for name in names:
		if dir.is_link(name) or not (entry_id(name) or (name.begins_with("pending-") and entry_id(name.substr(8)))):
			return "storage_unavailable"
	var ratio:float=minf(1.0,minf(768.0/image.get_width(),432.0/image.get_height()))
	image.convert(Image.FORMAT_RGB8)
	image.resize(maxi(1,roundi(image.get_width()*ratio)),maxi(1,roundi(image.get_height()*ratio)),Image.INTERPOLATE_BILINEAR)
	var photo:PackedByteArray=image.save_jpg_to_buffer(0.85)
	var width:int=image.get_width()
	var height:int=image.get_height()
	ratio=minf(1.0,minf(192.0/width,108.0/height))
	image.resize(maxi(1,roundi(width*ratio)),maxi(1,roundi(height*ratio)),Image.INTERPOLATE_BILINEAR)
	var thumb:PackedByteArray=image.save_jpg_to_buffer(0.8)
	if photo.is_empty() or thumb.is_empty() or photo.size()>MAX_PHOTO or thumb.size()>MAX_THUMB:
		return "image_budget"
	var id:String=Crypto.new().generate_random_bytes(16).hex_encode()
	if not entry_id(id):
		return "id_unavailable"
	var tmp:String=root.path_join("pending-"+id)
	var output:String=root.path_join(id)
	if DirAccess.dir_exists_absolute(output) or DirAccess.make_dir_absolute(tmp)!=OK:
		return "storage_unavailable"
	meta.merge({"version":1,"entryId":id,"width":width,"height":height,"source":"local_display_still"},true)
	var json:PackedByteArray=JSON.stringify(meta).to_utf8_buffer()
	if json.size()>MAX_META or not bytes_to(tmp.path_join("photo.jpg"),photo) or not bytes_to(tmp.path_join("thumb.jpg"),thumb) or not bytes_to(tmp.path_join("metadata.json"),json):
		discard(tmp)
		return "write_failed"
	if DirAccess.rename_absolute(tmp,output)!=OK:
		discard(tmp)
		return "write_failed"
	return "saved"


# Godot JSON parses all numbers as floats; dictionary equality must not
# be used across the on-disk JSON / in-memory integer scope boundary.
# Compare only the two validated identity fields, without truncating
# fractional epochs or accepting string coercions.
static func scope_matches(stored:Variant,expected:Variant) -> bool:
	if not stored is Dictionary or not expected is Dictionary:
		return false
	if stored.size()!=2 or expected.size()!=2:
		return false
	var a:Variant=stored.get("worldId")
	var b:Variant=expected.get("worldId")
	if not a is String or not b is String or a.is_empty() or a!=b:
		return false
	var x:Variant=stored.get("worldEpoch")
	var y:Variant=expected.get("worldEpoch")
	for epoch in [x,y]:
		if not (epoch is int or epoch is float):
			return false
		if not is_finite(float(epoch)) or float(epoch)<0.0 or float(epoch)>9007199254740991.0 or floorf(float(epoch))!=float(epoch):
			return false
	return int(x)==int(y)

# Read-only local browser: one thumbnail per request. No GPU calls in worker.
static func bounded_bytes(path:String,limit:int) -> PackedByteArray:
	var f:=FileAccess.open(path,FileAccess.READ)
	if f==null or f.get_length()<=0 or f.get_length()>limit:
		return PackedByteArray()
	return f.get_buffer(f.get_length())

# Reject malformed or oversized JPEG dimensions before allocating the decoded image.
static func thumbnail_header_ok(data:PackedByteArray) -> bool:
	if data.size()<4 or data[0]!=255 or data[1]!=216:
		return false
	var i:int=2
	while i+3<data.size():
		if data[i]!=255:
			return false
		while i<data.size() and data[i]==255:
			i+=1
		if i+2>=data.size():
			return false
		var marker:int=data[i]
		i+=1
		if marker in [0,216,217,218] or (marker>=208 and marker<=215):
			return false
		var length:int=(int(data[i])<<8)|int(data[i+1])
		if length<2 or i+length>data.size():
			return false
		if marker in [192,193,194]:
			if length<8:
				return false
			var h:int=(int(data[i+3])<<8)|int(data[i+4])
			var w:int=(int(data[i+5])<<8)|int(data[i+6])
			return w>0 and w<=192 and h>0 and h<=108
		i+=length
	return false

static func read_page(root:String,scope:Dictionary,offset:int,events:Array=[]) -> Dictionary:
	var out:Dictionary={"total":0,"offset":0,"status":"empty"}
	if scope.is_empty() or offset<0 or offset>=MAX_TIMELINE or events.size()>MAX_EVENTS:
		return {"status":"invalid"}
	var parent:=DirAccess.open(root.get_base_dir())
	if parent==null or parent.is_link(root.get_file()):
		return {"status":"unavailable"}
	var dir:=DirAccess.open(root)
	var names:PackedStringArray=dir.get_directories() if dir!=null else PackedStringArray()
	if names.size()>MAX_ENTRIES:
		return {"status":"unavailable"}
	var records:Array[Dictionary]=[]
	for id in names:
		if not entry_id(id) or dir.is_link(id):
			continue
		var path:String=root.path_join(id)
		var entry:=DirAccess.open(path)
		if entry==null or not entry.get_directories().is_empty() or entry.get_files().size()!=3:
			continue
		if entry.is_link("metadata.json") or entry.is_link("thumb.jpg") or entry.is_link("photo.jpg"):
			continue
		var raw:PackedByteArray=bounded_bytes(path.path_join("metadata.json"),MAX_META)
		if raw.is_empty():
			continue
		var meta:Variant=JSON.parse_string(raw.get_string_from_utf8())
		if not meta is Dictionary or meta.get("version")!=1 or meta.get("entryId")!=id or meta.get("source")!="local_display_still" or not scope_matches(meta.get("scope"),scope):
			continue
		var at:Variant=meta.get("capturedAt")
		var clock:Variant=meta.get("lifeClock")
		if not (at is int or at is float) or not is_finite(float(at)) or float(at)<0.0 or float(at)>253402300799.0:
			continue
		if not (clock is int or clock is float) or not is_finite(float(clock)) or float(clock)<0.0:
			continue
		var mode:Variant=meta.get("cameraMode")
		if not mode in ["manual","follow","auto"]:
			continue
		var kind:Variant=meta.get("directorEventKind","")
		if not kind in ["","creature.life.birth","creature.life.arrival","creature.life.brood","creature.life.courtship","creature.life.mutation","creature.territory.claim"]:
			kind=""
		records.append({"source":"still","id":id,"capturedAt":float(at),"sortAt":float(at),"lifeClock":float(clock),"mode":mode,"eventKind":kind})
	for event in events:
		if not event is Dictionary or event.get("source")!="committed_event":
			continue
		var at:Variant=event.get("recordedAt")
		var clock:Variant=event.get("lifeClock")
		var kind:Variant=event.get("eventKind")
		var id:Variant=event.get("id")
		if not id is String or not id.begins_with("event-") or id.length()>30 or not id.substr(6).is_valid_int():
			continue
		if not (clock is int or clock is float) or not is_finite(float(clock)) or float(clock)<0.0:
			continue
		if not kind in ["creature.life.birth","creature.life.arrival","creature.life.milestone","creature.life.courtship","creature.life.brood","creature.life.mutation","creature.life.rest","creature.life.sex_change","creature.life.egg_handoff"]:
			continue
		if at!=null and (not (at is int or at is float) or not is_finite(float(at)) or float(at)<0.0 or float(at)>253402300799.0):
			continue
		var actual:Variant=event.get("occurredAt")
		if actual!=null and (not (actual is int or actual is float) or not is_finite(float(actual)) or float(actual)<0.0 or float(actual)>253402300799.0 or (at!=null and float(actual)>float(at))):
			actual=null
		var sort_time:float=float(actual) if actual!=null else (float(at) if at!=null else -1.0)
		records.append({"source":"committed_event","id":id,"recordedAt":at,"occurredAt":actual,"sortAt":sort_time,"lifeClock":float(clock),"eventKind":kind})
	records.sort_custom(func(a:Dictionary,b:Dictionary)->bool:
		if a.sortAt!=b.sortAt:
			return a.sortAt>b.sortAt
		if a.lifeClock!=b.lifeClock:
			return a.lifeClock>b.lifeClock
		return a.id<b.id)
	out.total=records.size()
	if records.is_empty():
		return out
	var index:int=mini(offset,records.size()-1)
	var item:Dictionary=records[index]
	out.offset=index
	out.item=item
	if item.source=="committed_event":
		out.status="event_only"
		return out
	var data:PackedByteArray=bounded_bytes(root.path_join(item.id).path_join("thumb.jpg"),MAX_THUMB)
	var image:=Image.new()
	if not thumbnail_header_ok(data) or image.load_jpg_from_buffer(data)!=OK or image.get_width()>192 or image.get_height()>108:
		out.status="thumbnail_unavailable"
		return out
	out.status="ready"
	out.image=image
	return out


# The Python query and file decoding run on the same bounded worker.
# The read-only committed event snapshot is pinned for the browser session.
static func read_timeline_page(root:String,scope:Dictionary,offset:int,prior:Dictionary,python:String,repo:String,world_root:String) -> Dictionary:
	var timeline:Dictionary=prior
	if timeline.is_empty():
		timeline={"available":false,"items":[]}
		if not repo.is_empty() and not world_root.is_empty():
			var args:PackedStringArray=["-c","import sys,runpy,signal;signal.alarm(5);sys.path.insert(0,sys.argv.pop(1));runpy.run_module('services.observe_timeline',run_name='__main__')",repo,"--root",world_root]
			var output:Array=[]
			var status:int=OS.execute(python,args,output,false)
			if status==0 and output.size()==1 and str(output[0]).length()<=16384:
				var parsed:Variant=JSON.parse_string(str(output[0]))
				if parsed is Dictionary and parsed.get("available")==true and parsed.get("items") is Array and parsed.items.size()<=MAX_EVENTS:
					timeline=parsed
	var result:Dictionary=read_page(root,scope,offset,timeline.get("items",[]))
	result["timeline"]=timeline
	return result
