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
var bound_world:String=""
var bound_epoch:int=-1

func start(simulation: RefCounted,world_id:String="",session_token:String="") -> void:
	sim = simulation
	bound_world=OS.get_environment("NEONOCEAN_WORLD_ID") if world_id.is_empty() else world_id
	token = OS.get_environment("NEONOCEAN_IPC_TOKEN") if session_token.is_empty() else session_token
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
func world_scope_allowed(raw:Dictionary,require_epoch:bool=false) -> bool:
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
	if manifest.get("active")!=bound_world or manifest.get("pending")!=null:
		return false
	var last:Variant=manifest.get("last")
	if last is Dictionary and last.get("state")=="activating":
		return false
	if require_epoch:
		var epoch:Variant=raw.get("worldEpoch")
		if raw.get("worldId")!=manifest.get("active") or not (epoch is int or epoch is float) or epoch!=manifest.get("activationEpoch",manifest.get("revision")):
			return false
		bound_epoch=int(epoch)
	return true

func world_write_allowed(raw:Dictionary) -> bool:
	if not world_scope_allowed(raw,true):
		return false
	if not OS.get_environment("NEONOCEAN_WORLD_MASTER").is_empty() and raw.get("op")!="drop" and (not raw.get("ownerHash") is String or raw.ownerHash.length()!=64):
		return false
	return true

func retire_scope() -> void:
	close_peer()
	server.stop()
	receipts.clear()
	receipt_order.clear()
	bound_epoch=-1
	bound_world=""

func handle(raw: Variant) -> Dictionary:
	if not raw is Dictionary or raw.get("token", "") != token or token.length() < 32:
		return {"ok": false}
	var rid: String = str(raw.get("id", ""))
	if rid.length() < 1 or rid.length() > 80:
		return {"ok":false,"id":rid}
	if raw.get("op")=="world_changes":
		if not world_scope_allowed(raw,true):
			return {"ok":false,"id":rid,"error":"world_context_changed"}
		# Authenticated local reader only; a process/world change forces baseline.
		var cursor_text:String=str(raw.get("cursor","-1"))
		if not cursor_text.is_valid_int() or not sim.world_ready or not sim.graph_consistent():
			return {"ok":false,"id":rid}
		var same:bool=raw.get("session")==sim.journal_session
		var vector:=PackedInt64Array([-1,-1,-1])
		var supplied:Variant=raw.get("vector",[])
		if same and supplied is Array and supplied.size()==3:
			for i in range(3):
				if not str(supplied[i]).is_valid_int():
					return {"ok":false,"id":rid}
				vector[i]=int(str(supplied[i]))
		var full:Dictionary=sim.native_world_delta(vector,8)
		if full.is_empty():
			full=sim.native_world_delta(PackedInt64Array([-1,-1,-1]),8)
		if not full.is_empty():
			var next:Array=[]
			for revision in full.cursor:
				next.append(str(revision))
			if raw.get("values",false)==true:
				var payload:=delta_payload(rid,full)
				# A bounded complete baseline is always preferable to a
				# truncated change set or prematurely acknowledged cursor.
				if JSON.stringify(payload).to_utf8_buffer().size()>32000:
					full=sim.native_world_delta(PackedInt64Array([-1,-1,-1]),8)
					if full.is_empty():
						return {"ok":false,"id":rid}
					payload=delta_payload(rid,full)
				if JSON.stringify(payload).to_utf8_buffer().size()>32000:
					return {"ok":false,"id":rid,"error":"delta_size"}
				return payload
			return {"ok":true,"id":rid,"session":sim.journal_session,"revision":next[0],"vector":next,"fields":Array(full.fields),"reset":bool(full.vitals.reset),"changed":Array(full.vitals.changed),"removed":Array(full.vitals.removed),"masks":Array(full.vitals.masks),"ageChanged":Array(full.ages.ids),"ageMasks":Array(full.ages.masks)}
		var cursor:int=int(cursor_text) if same else -1
		var changes:PackedInt64Array=sim.native_world_changes(cursor)
		if changes.is_empty():
			changes=sim.native_world_changes(-1)
		if changes.size()<6:
			return {"ok":false,"id":rid,"error":"native_unavailable"}
		return {"ok":true,"id":rid,"session":sim.journal_session,"revision":str(changes[0]),"fields":Array(changes.slice(1))}
	if str(raw.get("op","")).begins_with("population_"):
		var result:Dictionary
		if not world_scope_allowed(raw):
			return {"ok":false,"id":rid,"error":"world_context_changed"}
		match raw.op:
			"population_catalog": result=sim.population_catalog(str(raw.get("after","")),str(raw.get("speciesId","")),raw.get("filters",{}))
			"population_list": result=sim.population_list(str(raw.get("speciesId","")),str(raw.get("after","")))
			"population_add","population_remove","population_policy","population_companion","population_expand":
				if not world_write_allowed(raw):
					result={"ok":false,"error":"world_context_changed"}
				elif persistence==null or not persistence.enabled or persistence.failed:
					result={"ok":false,"error":"persistence_disabled"}
				else:
					result=persistence.mutate_population(raw)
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


# Compact public projection: positions and condition values are presentation
# numbers (milliprecision), never inputs to the authoritative simulation.
func delta_payload(rid:String,full:Dictionary) -> Dictionary:
	var vector:Array=[]
	for revision in full.cursor:
		vector.append(str(revision))
	var rows:Array=[]
	for value in full.vitals.rows:
		rows.append(snappedf(float(value),0.001))
	var age_rows:Array=[]
	for value in full.ages.rows:
		age_rows.append(float(value))
	var environment:PackedFloat64Array=sim.ecology.environment_checkpoint()
	return {"ok":true,"id":rid,"session":sim.journal_session,"revision":vector[0],"vector":vector,"fields":Array(full.fields),"environment":Array(environment),"nutrients":sim.ecology.nutrients,"stocks":sim.ecology.balance.stocks.duplicate(true),"vitals":{"reset":full.vitals.reset,"ids":Array(full.vitals.changed),"removed":Array(full.vitals.removed),"masks":Array(full.vitals.masks),"width":8,"rows":rows},"ages":{"reset":full.ages.reset,"ready":full.ages.ready,"ids":Array(full.ages.ids),"masks":Array(full.ages.masks),"width":4,"rows":age_rows}}
