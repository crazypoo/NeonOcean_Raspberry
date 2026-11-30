extends RefCounted
## Experimental CPU readback bridge. One latest-frame slot in supervisor's private
## runtime directory; never change local viewport resolution or simulation cadence.
var lease_id: String = ""
var last_session_id: String = ""
var native_checked: bool = false
var native_kernel: RefCounted
var width: int = 0
var height: int = 0
var fps: int = 0
var sequence: int = 0
var next_capture_us: int = 0
var next_poll_us: int = 0
var pending: bool = false
var capture_us: int = 0
var frame_count: int = 0
var skipped: int = 0
var worker: Thread
var closing: bool = false
var slow_readbacks: int = 0

func read_lease(root: String) -> bool:
	if root.is_empty():
		return false
	var path: String = root.path_join("liveview-capture.json")
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null or file.get_length() > 1024:
		return false
	var raw: Variant = JSON.parse_string(file.get_as_text())
	file.close()
	if not raw is Dictionary:
		return false
	var expires: float = float(raw.get("expires", 0.0))
	var now: float = Time.get_unix_time_from_system()
	if expires < now or expires > now + 4.0:
		return false
	var id: String = str(raw.get("id", ""))
	var w: int = int(raw.get("width", 0))
	var h: int = int(raw.get("height", 0))
	var rate: int = int(raw.get("fps", 0))
	if id.length() != 36 or not ((w == 320 and h == 180 and rate in [3, 5]) or (w == 640 and h == 360 and rate in [5, 10])):
		return false
	if last_session_id != id:
		last_session_id = id
		sequence = 0
		next_capture_us = 0
	lease_id = id
	width = w
	height = h
	fps = rate
	return true

func poll(root: String, viewport: Viewport, safe: bool, gate: Callable) -> void:
	if closing or root.is_empty() or DisplayServer.get_name() == "headless":
		return
	reap_worker()
	var now: int = Time.get_ticks_usec()
	if not safe:
		lease_id = ""
		return
	if now >= next_poll_us:
		next_poll_us = now + 200000
		if not read_lease(root):
			lease_id = ""
	if pending or worker != null or lease_id.is_empty() or now < next_capture_us:
		return
	next_capture_us = now + int(1000000.0 / fps)
	pending = true
	var requested: String = lease_id
	RenderingServer.frame_post_draw.connect(func() -> void:
		pending = false
		if closing or not gate.is_valid() or not gate.call() or not read_lease(root) or lease_id != requested:
			skipped += 1
			return
		capture(root, viewport)
	, Object.CONNECT_ONE_SHOT | Object.CONNECT_DEFERRED)

func reap_worker() -> void:
	if worker != null and not worker.is_alive():
		var result: Variant = worker.wait_to_finish()
		worker = null
		if result is Dictionary and result.get("id", "") == last_session_id:
			if result.get("published", false):
				frame_count += 1
			else:
				skipped += 1

func dispose() -> void:
	closing = true
	lease_id = ""
	# The worker owns only a CPU image and bounded local IPC; never waits on GPU.
	# Join on scene teardown only, not during rendering.
	if worker != null:
		worker.wait_to_finish()
		worker = null

func capture(root: String, viewport: Viewport) -> void:
	if worker != null or closing:
		return
	var started: int = Time.get_ticks_usec()
	var native_data := PackedByteArray()
	var image: Image
	# Native capture remains an explicit synchronous experimental option.
	if not native_checked:
		native_checked = true
		var descriptor: String = "res://native/neon_liveview.gdextension"
		if OS.get_environment("NEONOCEAN_LIVE_NATIVE") == "1" and FileAccess.file_exists(descriptor):
			if not ClassDB.class_exists("NeonLiveCaptureKernel"):
				GDExtensionManager.load_extension(descriptor)
			if ClassDB.class_exists("NeonLiveCaptureKernel"):
				var kernel = ClassDB.instantiate("NeonLiveCaptureKernel")
				if kernel != null and kernel.call("api_version") == 1:
					native_kernel = kernel
	if native_kernel != null:
		native_data = native_kernel.call("capture_rgb", viewport, width, height)
	else:
		var texture: ViewportTexture = viewport.get_texture()
		if texture == null:
			return
		# GL Compatibility public readback is still synchronous. Only this operation
		# must run on the Godot owner; CPU conversion, resize and IPC run on a worker.
		image = texture.get_image()
		if image == null or image.is_empty():
			return
	capture_us = Time.get_ticks_usec() - started
	if capture_us > 20000:
		slow_readbacks = mini(slow_readbacks + 1, 3)
	else:
		slow_readbacks = maxi(slow_readbacks - 1, 0)
	if slow_readbacks > 0:
		next_capture_us = maxi(next_capture_us, Time.get_ticks_usec() + slow_readbacks * 333333)
	if capture_us > 100000:
		# Drop an already-expensive sample; prioritize local simulation.
		skipped += 1
		return
	sequence += 1
	worker = Thread.new()
	var err: Error = worker.start(publish_frame.bind(root, lease_id, sequence, width, height, started, capture_us, image, native_data))
	if err != OK:
		worker = null
		skipped += 1

static func lease_matches(root: String, id: String) -> bool:
	var file := FileAccess.open(root.path_join("liveview-capture.json"), FileAccess.READ)
	if file == null or file.get_length() > 1024:
		return false
	var raw: Variant = JSON.parse_string(file.get_as_text())
	file.close()
	if not raw is Dictionary:
		return false
	var now: float = Time.get_unix_time_from_system()
	var expires: float = float(raw.get("expires", 0.0))
	return str(raw.get("id", "")) == id and expires >= now and expires <= now + 4.0

static func publish_frame(root: String, id: String, seq: int, out_w: int, out_h: int,
		started: int, readback: int, image: Image, data: PackedByteArray) -> Dictionary:
	# Worker does not touch scene tree, RenderingServer, shared images, or lease state.
	var result: Dictionary = {"id": id, "published": false}
	if image != null:
		var ratio: float = minf(float(out_w) / image.get_width(), float(out_h) / image.get_height())
		var w: int = clampi(int(round(image.get_width() * ratio)), 1, out_w)
		var h: int = clampi(int(round(image.get_height() * ratio)), 1, out_h)
		image.convert(Image.FORMAT_RGB8)
		image.resize(w, h, Image.INTERPOLATE_BILINEAR)
		if w != out_w or h != out_h:
			var canvas: Image = Image.create(out_w, out_h, false, Image.FORMAT_RGB8)
			canvas.fill(Color.BLACK)
			canvas.blit_rect(image, Rect2i(0, 0, w, h), Vector2i(int((out_w-w)/2.0), int((out_h-h)/2.0)))
			image = canvas
		data = image.get_data()
	if data.size() != out_w * out_h * 3 or Time.get_ticks_usec() - started > 500000 or not lease_matches(root, id):
		return result
	var temp: String = root.path_join("liveview-frame.tmp")
	var file := FileAccess.open(temp, FileAccess.WRITE)
	if file == null:
		return result
	file.big_endian = false
	file.store_buffer("NLV1".to_ascii_buffer())
	file.store_buffer(id.to_ascii_buffer())
	file.store_32(seq)
	file.store_32(out_w)
	file.store_32(out_h)
	file.store_32(readback)
	file.store_buffer(data)
	file.close()
	if Time.get_ticks_usec() - started > 500000 or not lease_matches(root, id):
		DirAccess.remove_absolute(temp)
		return result
	result["published"] = DirAccess.rename_absolute(temp, root.path_join("liveview-frame.rgb")) == OK
	return result
