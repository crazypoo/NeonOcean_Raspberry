extends RefCounted
## Optional authenticated loopback bridge. Poll only on the Godot main thread.
const MAX_LINE := 512
const CACHE_LIMIT := 256
var server := TCPServer.new()
var peer: StreamPeerTCP
var buffer := PackedByteArray()
var token: String = ""
var deadline: int = 0
var receipts: Dictionary = {}
var receipt_order: Array[String] = []
var sim
var persistence

func start(simulation: RefCounted) -> void:
	sim = simulation
	token = OS.get_environment("NEONOCEAN_IPC_TOKEN")
	if token.length() < 32:
		return
	var port := 47831
	if OS.has_environment("NEONOCEAN_IPC_PORT"):
		port = OS.get_environment("NEONOCEAN_IPC_PORT").to_int()
	if port < 1024 or port > 65535:
		push_error("Invalid NeonOcean IPC port")
		return
	if server.listen(port, "127.0.0.1") != OK:
		push_error("NeonOcean IPC listen failed")

func close_peer() -> void:
	if peer != null:
		peer.disconnect_from_host()
	peer = null
	buffer.clear()

func poll() -> void:
	if not server.is_listening():
		return
	if peer == null and server.is_connection_available():
		peer = server.take_connection()
		deadline = Time.get_ticks_msec() + 250
	if peer == null:
		return
	peer.poll()
	if peer.get_status() != StreamPeerTCP.STATUS_CONNECTED or Time.get_ticks_msec() > deadline:
		close_peer()
		return
	var available := peer.get_available_bytes()
	if available <= 0:
		return
	if buffer.size() + available > MAX_LINE:
		close_peer()
		return
	var result := peer.get_data(available)
	if result[0] != OK:
		close_peer()
		return
	buffer.append_array(result[1])
	var end := buffer.find(10)
	if end < 0:
		return
	var raw = JSON.parse_string(buffer.slice(0, end).get_string_from_utf8())
	var reply := handle(raw)
	peer.put_data((JSON.stringify(reply) + "\n").to_utf8_buffer())
	close_peer()

# The radio process also checks this fence. IPC independently rejects an
# old session or queued transition so a delayed local request cannot commit.
func world_write_allowed(raw:Dictionary) -> bool:
	var master:=OS.get_environment("NEONOCEAN_WORLD_MASTER")
	if master.is_empty():
		return true
	var path:=master.path_join("worlds-v1.json")
	var manifest:Dictionary={"active":"legacy","revision":0,"pending":null,"last":null}
	if FileAccess.file_exists(path):
		var file:=FileAccess.open(path,FileAccess.READ)
		if file==null or file.get_length()>32768:
			return false
		var data:Variant=JSON.parse_string(file.get_as_text())
		file.close()
		if not data is Dictionary:
			return false
		manifest=data
	if manifest.get("active")!=OS.get_environment("NEONOCEAN_WORLD_ID") or manifest.get("pending")!=null:
		return false
	var last:Variant=manifest.get("last")
	if last is Dictionary and last.get("state")=="activating":
		return false
	if str(raw.get("op","")).begins_with("population_") or raw.get("op")=="drop":
		var epoch:Variant=raw.get("worldEpoch")
		if raw.get("worldId")!=manifest.get("active") or not (epoch is int or epoch is float) or epoch!=manifest.get("revision"):
			return false
		if raw.get("op")!="drop" and (not raw.get("ownerHash") is String or raw.ownerHash.length()!=64):
			return false
	return true

func handle(raw: Variant) -> Dictionary:
	if not raw is Dictionary or raw.get("token", "") != token or token.length() < 32:
		return {"ok": false}
	var rid: String = str(raw.get("id", ""))
	if rid.length() < 1 or rid.length() > 80:
		return {"ok":false,"id":rid}
	if str(raw.get("op","")).begins_with("population_"):
		var result:Dictionary
		match raw.op:
			"population_catalog": result=sim.population_catalog(str(raw.get("after","")))
			"population_list": result=sim.population_list(str(raw.get("speciesId","")),str(raw.get("after","")))
			"population_add","population_remove","population_policy":
				if not world_write_allowed(raw):
					result={"ok":false,"error":"world_context_changed"}
				elif persistence==null or not persistence.enabled or persistence.failed:
					result={"ok":false,"error":"persistence_disabled"}
				else:
					var already_seen:bool=sim.population_receipts.has(str(raw.get("request","")))
					result=sim.population_set_policy(raw) if raw.op=="population_policy" else sim.population_mutate(raw)
					if result.ok and not persistence.flush():
						# A failed child exit may follow SQLite COMMIT. Do not roll back
						# blindly or autosave the uncertain in-memory mutation. Fail
						# closed until the supervisor/operator restarts from disk.
						persistence.failed=true
						sim.world_ready=false
						result={"ok":false,"error":"save_uncertain"}
					elif result.ok and not already_seen and raw.get("op")=="population_add":
						for creature in sim.creatures:
							if result.affected.has(creature.uuid):
								sim.ocean_event.emit({"type":"creature.life.arrival","uuid":creature.uuid,"position":creature.pos,"text":str(creature.spec.get("displayName",""))})
			_: result={"ok":false,"error":"invalid"}
		result=result.duplicate(true)
		result.id=rid
		return result
	if raw.get("op") != "drop" or not sim.world_ready or not world_write_allowed(raw):
		return {"ok": false, "id": rid}
	var kind: String = str(raw.get("food", ""))
	var n = raw.get("count")
	var x = raw.get("x")
	if not (n is float or n is int) or not (x is float or x is int):
		return {"ok": false, "id": rid}
	if not is_finite(float(n)) or not is_finite(float(x)) or n != int(n) or x != int(x):
		return {"ok": false, "id": rid}
	if int(n) < 1 or int(n) > 32 or int(x) < 0 or int(x) > 1000:
		return {"ok": false, "id": rid}
	if not ["flake", "meat", "krill", "shrimp", "plankton"].has(kind):
		return {"ok": false, "id": rid}
	var fingerprint := [kind, int(n), int(x)]
	if receipts.has(rid):
		var previous: Dictionary = receipts[rid]
		if previous.fingerprint != fingerprint:
			return {"ok": false, "id": rid}
		return previous.reply
	var accepted: int = sim.drop_food(float(x) * 1.28, int(n), kind)
	var reply := {"ok": true, "id": rid, "accepted": accepted}
	receipts[rid] = {"fingerprint": fingerprint, "reply": reply}
	receipt_order.append(rid)
	if receipt_order.size() > CACHE_LIMIT:
		receipts.erase(receipt_order.pop_front())
	return reply
