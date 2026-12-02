extends RefCounted
## Explicit local stills only. No capture loop, upload, ecology writes, or
## automatic deletion of existing memories. The owner thread performs one
## public viewport readback; JPEG conversion/thumbnail/disk are worker work.
const MAX_ENTRIES:=64
const MAX_PHOTO:=1048576
const MAX_THUMB:=131072
const MAX_META:=4096
const COOLDOWN_US:=5000000
const ROOT:="user://observe-album"
var pending:bool=false
var requested_scope:Dictionary={}
var requested_at:int=0
var last_request:int=-COOLDOWN_US
var worker:Thread
var last_status:String="idle"

func request(scope:Dictionary) -> bool:
	reap()
	var now:int=Time.get_ticks_usec()
	if pending or worker!=null or scope.is_empty() or now-last_request<COOLDOWN_US:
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
		worker=null

func dispose() -> void:
	cancel()
	if worker!=null:
		last_status=str(worker.wait_to_finish())
		worker=null

func capture(viewport:Viewport,meta:Dictionary,safe:bool) -> void:
	if not pending:
		return
	var wanted:Dictionary=requested_scope.duplicate(true)
	var expired:bool=Time.get_ticks_usec()-requested_at>2000000
	cancel()
	if not safe or expired or worker!=null or meta.get("scope")!=wanted:
		return
	var texture:ViewportTexture=viewport.get_texture()
	if texture==null:
		return
	var started:int=Time.get_ticks_usec()
	var image:Image=texture.get_image()
	if image==null or image.is_empty() or Time.get_ticks_usec()-started>100000:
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
