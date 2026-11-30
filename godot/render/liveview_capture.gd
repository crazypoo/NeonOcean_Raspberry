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
	if root.is_empty() or DisplayServer.get_name() == "headless":
		return
	var now: int = Time.get_ticks_usec()
	if not safe:
		lease_id = ""
		return
	if now >= next_poll_us:
		next_poll_us = now + 200000
		if not read_lease(root):
			lease_id = ""
	if pending or lease_id.is_empty() or now < next_capture_us:
		return
	next_capture_us = now + int(1000000.0 / fps)
	pending = true
	var requested: String = lease_id
	RenderingServer.frame_post_draw.connect(func() -> void:
		pending = false
		if not gate.call() or not read_lease(root) or lease_id != requested:
			skipped += 1
			return
		capture(root, viewport)
	, Object.CONNECT_ONE_SHOT | Object.CONNECT_DEFERRED)

func capture(root: String, viewport: Viewport) -> void:
	var started: int = Time.get_ticks_usec()
	var data: PackedByteArray = capture_rgb(viewport)
	if data.size() != width * height * 3:
		return
	sequence += 1
	var temp: String = root.path_join("liveview-frame.tmp")
	var file := FileAccess.open(temp, FileAccess.WRITE)
	if file == null:
		return
	file.big_endian = false
	file.store_buffer("NLV1".to_ascii_buffer())
	file.store_buffer(lease_id.to_ascii_buffer())
	file.store_32(sequence)
	file.store_32(width)
	file.store_32(height)
	file.store_32(Time.get_ticks_usec() - started)
	file.store_buffer(data)
	file.close()
	if DirAccess.rename_absolute(temp, root.path_join("liveview-frame.rgb")) == OK:
		frame_count += 1
	capture_us = Time.get_ticks_usec() - started
	# Slow readback automatically lowers capture cadence without touching ecology.
	if capture_us > 20000:
		next_capture_us = maxi(next_capture_us, Time.get_ticks_usec() + 333333)

func capture_rgb(viewport: Viewport) -> PackedByteArray:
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
		var data: PackedByteArray = native_kernel.call("capture_rgb", viewport, width, height)
		return data
	var texture: ViewportTexture = viewport.get_texture()
	if texture == null:
		return PackedByteArray()
	var image: Image = texture.get_image()
	if image == null or image.is_empty():
		return PackedByteArray()
	# Letterbox to negotiated output; preserve original aspect ratio.
	var ratio: float = minf(float(width) / image.get_width(), float(height) / image.get_height())
	var w: int = clampi(int(round(image.get_width() * ratio)), 1, width)
	var h: int = clampi(int(round(image.get_height() * ratio)), 1, height)
	image.convert(Image.FORMAT_RGB8)
	image.resize(w, h, Image.INTERPOLATE_BILINEAR)
	if w != width or h != height:
		var canvas: Image = Image.create(width, height, false, Image.FORMAT_RGB8)
		canvas.fill(Color.BLACK)
		canvas.blit_rect(image, Rect2i(0, 0, w, h), Vector2i(int((width-w)/2.0), int((height-h)/2.0)))
		image = canvas
	return image.get_data()
