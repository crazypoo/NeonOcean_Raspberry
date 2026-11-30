extends SceneTree
const Capture = preload("res://render/liveview_capture.gd")
const SID := "00000000-0000-4000-8000-000000000001"
const OTHER := "00000000-0000-4000-8000-000000000002"

func _initialize() -> void:
	call_deferred("run")

func write_lease(root: String, id: String) -> void:
	var file := FileAccess.open(root.path_join("liveview-capture.json"), FileAccess.WRITE)
	file.store_string(JSON.stringify({"id":id,"expires":Time.get_unix_time_from_system()+2.0}))
	file.close()

func run() -> void:
	var root: String = OS.get_user_data_dir().path_join("liveview-test-"+str(OS.get_process_id()))
	DirAccess.make_dir_recursive_absolute(root)
	write_lease(root, SID)
	var image: Image = Image.create(480, 320, false, Image.FORMAT_RGBA8)
	image.fill(Color.RED)
	var worker := Thread.new()
	var job := func() -> Dictionary:
		return Capture.publish_frame(root, SID, 1, 320, 180, Time.get_ticks_usec(), 123, image, PackedByteArray())
	if worker.start(job) != OK:
		push_error("liveview worker start failed")
		quit(1)
		return
	var result: Dictionary = worker.wait_to_finish()
	var slot: String = root.path_join("liveview-frame.rgb")
	var valid: bool = result.get("published",false) and FileAccess.file_exists(slot)
	if valid:
		var file := FileAccess.open(slot, FileAccess.READ)
		valid = file.get_length() == 56+320*180*3 and file.get_buffer(4).get_string_from_ascii()=="NLV1"
		valid = valid and file.get_buffer(36).get_string_from_ascii()==SID and file.get_32()==1 and file.get_32()==320 and file.get_32()==180 and file.get_32()==123
		file.close()
	write_lease(root, OTHER)
	var data := PackedByteArray()
	data.resize(320*180*3)
	var stale: Dictionary = Capture.publish_frame(root, SID, 2, 320, 180, Time.get_ticks_usec(), 0, null, data)
	valid = valid and not stale.get("published",false)
	var old: Dictionary = Capture.publish_frame(root, OTHER, 3, 320, 180, Time.get_ticks_usec()-600000, 0, null, data)
	valid = valid and not old.get("published",false)
	DirAccess.remove_absolute(slot)
	DirAccess.remove_absolute(root.path_join("liveview-capture.json"))
	DirAccess.remove_absolute(root)
	if not valid:
		push_error("liveview worker publication regression")
		quit(1)
		return
	print("LiveView CPU worker and session fence: PASS")
	quit(0)
