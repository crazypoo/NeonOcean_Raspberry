extends RefCounted
## Ephemeral remote observation projections. Not local residents, never durable.
## Only a future authenticated peer/session adapter may call admit_frame.
## Production default is closed until shared-ocean authorization is integrated.
const MAX_PROJECTIONS:=32
const MAX_LEASE_MS:=15000
var _enabled:=false
var _leases:Dictionary={}
var _last_sequence:Dictionary={}
var _world_scope:String=""
var _world_epoch:int=-1
var _retired:Dictionary={}
const MAX_SESSIONS:=128

func configure(enabled:bool) -> void:
	clear()
	_enabled=enabled

func configure_scoped(world:String,epoch:int) -> bool:
	if world.is_empty() or epoch<0:
		return false
	clear()
	_world_scope=world
	_world_epoch=epoch
	_enabled=true
	return true

func clear() -> void:
	_leases.clear()
	_retired.clear()
	_world_scope=""
	_world_epoch=-1
	_last_sequence.clear()
	_enabled=false

func expire(now_ms:int) -> void:
	for peer in _leases.keys():
		if _leases.has(peer) and int(_leases[peer].expires)<=now_ms:
			disconnect_peer(peer)

func disconnect_peer(peer:String) -> void:
	if _leases.has(peer) and not _world_scope.is_empty():
		_retired[peer+":"+str(_leases[peer].session)]=true
		if _retired.size()>=MAX_SESSIONS:
			# Fail closed rather than evict an anti-replay tombstone.
			_enabled=false
			_leases.clear()
			_last_sequence.clear()
	_leases.erase(peer)
	_last_sequence.erase(peer)

func count() -> int:
	var n:=0
	for entry in _leases.values():
		n+=entry.rows.size()
	return n

func status() -> Dictionary:
	return {"enabled":_enabled,"limit":MAX_PROJECTIONS if _enabled else 0,"count":count(),"projectionOnly":true}

func admit_scoped(world:String,epoch:int,peer:String,session:String,sequence:int,rows:Array,now_ms:int,lease_ms:int=MAX_LEASE_MS) -> bool:
	if _world_scope.is_empty() or world!=_world_scope or epoch!=_world_epoch:
		return false
	return _admit(peer,session,sequence,rows,now_ms,lease_ms)

func admit_frame(peer:String,session:String,sequence:int,rows:Array,now_ms:int,lease_ms:int=MAX_LEASE_MS) -> bool:
	if not _world_scope.is_empty():
		return false
	return _admit(peer,session,sequence,rows,now_ms,lease_ms)

func _admit(peer:String,session:String,sequence:int,rows:Array,now_ms:int,lease_ms:int) -> bool:
	if not _enabled or peer.is_empty() or peer.length()>128 or session.is_empty() or session.length()>128 or sequence<0 or now_ms<0 or now_ms>9223372036854760000 or lease_ms<1 or lease_ms>MAX_LEASE_MS or rows.size()>MAX_PROJECTIONS:
		return false
	expire(now_ms)
	if not _enabled or _retired.has(peer+":"+session):
		return false
	var old:Dictionary=_leases.get(peer,{})
	if not old.is_empty() and (old.session!=session or sequence<=int(_last_sequence.get(peer,-1))):
		return false
	var seen:Dictionary={}
	var safe:Array[Dictionary]=[]
	for value in rows:
		if not value is Dictionary:
			return false
		var uid:Variant=value.get("uuid")
		var sid:Variant=value.get("species")
		var pos:Variant=value.get("position")
		if not uid is String or uid.length()!=36 or seen.has(uid) or not sid is String or sid.is_empty() or sid.length()>48 or not pos is Vector2 or not pos.is_finite() or absf(pos.x)>4096.0 or absf(pos.y)>4096.0:
			return false
		seen[uid]=true
		# Allowlist projection fields only; ignore health, genes, mass, events.
		safe.append({"uuid":uid,"species":sid,"position":pos})
	var replaced:int=old.get("rows",[]).size()
	if count()-replaced+safe.size()>MAX_PROJECTIONS:
		return false
	# Empty frames release projections; authenticated transport must retire the session.
	if safe.is_empty():
		disconnect_peer(peer)
		return true
	_leases[peer]={"session":session,"expires":now_ms+lease_ms,"rows":safe}
	_last_sequence[peer]=sequence
	return true

func projections() -> Array[Dictionary]:
	var result:Array[Dictionary]=[]
	for peer in _leases:
		for row in _leases[peer].rows:
			var copy:Dictionary=row.duplicate(true)
			copy.peer=peer
			result.append(copy)
	return result
