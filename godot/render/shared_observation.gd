extends RefCounted
## Read-only presentation adapter; never references simulation, resident store,
## food, lineage, or resource pools. Private same-user IPC is the trust boundary.
const Pool=preload("res://core/visitor_capacity.gd")
const Album=preload("res://render/observation_album.gd")
const MAX_BYTES:=32768
var pool=Pool.new()
var scope:Dictionary={}
var published:float=-1.0
var manager_epoch:String=""
var frames:Dictionary={}
var visual:Dictionary={}

static func integral(value:Variant,lo:int,hi:int) -> bool:
	return (value is int or value is float) and is_finite(float(value)) and float(value)>=float(lo) and float(value)<=float(hi) and floorf(float(value))==float(value)

static func hex64(value:Variant) -> bool:
	if not value is String or value.length()!=64:
		return false
	for c in value:
		if not "0123456789abcdef".contains(c):
			return false
	return true

func clear() -> void:
	pool.clear()
	scope.clear()
	published=-1.0
	manager_epoch=""
	frames.clear()
	visual.clear()

func hide() -> void:
	# Keep watermark on temporary modal/thermal suppression; never revive
	# the same mailbox merely because the display became available again.
	pool.clear()
	visual.clear()

func read(path:String,expected:Dictionary,wall:float,now:int) -> bool:
	if path.is_empty() or not FileAccess.file_exists(path):
		hide()
		return false
	var f:=FileAccess.open(path,FileAccess.READ)
	if f==null or f.get_length()>MAX_BYTES:
		hide()
		return false
	var value:Variant=JSON.parse_string(f.get_as_text())
	f.close()
	return ingest(value,expected,wall,now)

func ingest(value:Variant,expected:Dictionary,wall:float,now:int) -> bool:
	if not Album.scope_matches(scope,expected):
		clear()
		scope=expected.duplicate(true)
	if not value is Dictionary or not Album.scope_matches(value.get("scope"),expected) or not integral(value.get("version"),1,1):
		hide()
		return false
	var stamp:Variant=value.get("publishedAt")
	if not (stamp is int or stamp is float) or not is_finite(float(stamp)) or float(stamp)>wall or wall-float(stamp)>6.0:
		hide()
		return false
	if float(stamp)<published:
		hide()
		return false
	if float(stamp)==published:
		pool.expire(now)
		return true
	var status:Variant=value.get("status")
	if not status is Dictionary or status.get("ecologyWrites")!=false or not hex64(status.get("epoch")) or not integral(status.get("members"),0,4):
		hide()
		return false
	var entries:Variant=status.get("projections",[])
	if not entries is Array or entries.size()>int(status.members):
		hide()
		return false
	var next_pool=Pool.new()
	if not next_pool.configure_scoped(str(expected.worldId),int(expected.worldEpoch)):
		hide()
		return false
	var next_frames:Dictionary={}
	var next_visual:Dictionary={}
	var epoch:String=status.epoch
	for entry in entries:
		if not entry is Dictionary or not hex64(entry.get("peer")) or not hex64(entry.get("session")) or next_frames.has(entry.peer) or not integral(entry.get("revision"),1,9007199254740991) or not integral(entry.get("sequence"),1,9007199254740991) or not integral(entry.get("remainingMs"),0,5000):
			hide()
			return false
		var rows:Variant=entry.get("rows")
		if not rows is Array or rows.size()>8:
			hide()
			return false
		var remaining:int=int(entry.remainingMs)-ceili((wall-float(stamp))*1000.0)
		var old:Dictionary=frames.get(entry.peer,{}) if manager_epoch==epoch else {}
		if not old.is_empty() and old.session==entry.session and (int(entry.sequence)<int(old.sequence) or int(entry.revision)<int(old.revision) or (int(entry.revision)==int(old.revision) and JSON.stringify(rows)!=old.rowsJSON)):
			hide()
			return false
		var safe:Array=[]
		for row in rows:
			if not row is Dictionary or row.size()!=3 or not row.get("uuid") is String or row.uuid.length()!=36 or not row.get("species") is String or row.species.is_empty() or row.species.length()>48:
				hide()
				return false
			var pos:Variant=row.get("position")
			if not pos is Array or pos.size()!=2 or not (pos[0] is int or pos[0] is float) or not (pos[1] is int or pos[1] is float):
				hide()
				return false
			var p:=Vector2(float(pos[0]),float(pos[1]))
			if not p.is_finite() or p.x<0 or p.x>1280 or p.y<0 or p.y>720:
				hide()
				return false
			safe.append({"uuid":row.uuid,"species":row.species,"position":p})
		next_frames[entry.peer]={"session":entry.session,"sequence":int(entry.sequence),"revision":int(entry.revision),"rowsJSON":JSON.stringify(rows)}
		if remaining<=0 or safe.is_empty():
			continue
		if not next_pool.admit_scoped(str(expected.worldId),int(expected.worldEpoch),entry.peer,entry.session,int(entry.sequence),safe,now,remaining):
			hide()
			return false
		for row in safe:
			var key:String=entry.peer+":"+entry.session+":"+row.uuid
			var prior:Dictionary=visual.get(key,{})
			var from:Vector2=row.position if prior.is_empty() else point(prior,now)
			# Snap large displacements; no invented crossing or extrapolation.
			if from.distance_to(row.position)>320.0:
				from=row.position
			next_visual[key]={"from":from,"to":row.position,"at":now,"species":row.species,"peer":entry.peer}
	pool=next_pool
	frames=next_frames
	visual=next_visual
	manager_epoch=epoch
	published=float(stamp)
	return true

static func point(row:Dictionary,now:int) -> Vector2:
	return Vector2(row.from).lerp(Vector2(row.to),clampf(float(now-int(row.at))/750.0,0.0,1.0))

func projections(now:int) -> Array[Dictionary]:
	pool.expire(now)
	var result:Array[Dictionary]=[]
	for row in pool.projections():
		# At most 32; lookup by trusted peer/session/UUID, not local residents.
		var frame:Dictionary=frames.get(row.peer,{})
		if frame.is_empty():
			continue
		var key:String=row.peer+":"+str(frame.session)+":"+row.uuid
		if visual.has(key):
			result.append({"peer":row.peer,"species":row.species,"position":point(visual[key],now)})
	return result
