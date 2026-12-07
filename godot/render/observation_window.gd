extends RefCounted
## Local render-only 16:9 viewport. Hidden migration margins remain world
## coordinates but cannot accidentally become new ecology boundaries.
const SIZE:=Vector2(1280.0,720.0)
var center:=SIZE*0.5
var zoom:=1.0
var revision:=0

func configure(target:Vector2,factor:float) -> bool:
	if not target.is_finite() or not is_finite(factor) or factor<1.0 or factor>4.0:
		return false
	var half:=SIZE/(factor*2.0)
	# Vector2.clamp is reported as Variant by some Godot 4.3 parser builds;
	# keep the render-only viewport state explicitly typed so the aquarium
	# preflight cannot fail before the scene is created.
	var next:Vector2=target.clamp(half,SIZE-half)
	if next!=center or factor!=zoom:
		center=next
		zoom=factor
		revision+=1
	return true

func bounds() -> Rect2:
	return Rect2(center-SIZE/(2.0*zoom),SIZE/zoom)

func matrix() -> Transform2D:
	return Transform2D(0.0,Vector2.ONE*zoom,0.0,-bounds().position*zoom)

func to_world(p:Vector2) -> Vector2:
	return bounds().position+p/zoom

func visible(p:Vector2,margin:float=0.0) -> bool:
	return p.is_finite() and bounds().grow(maxf(0.0,margin)).has_point(p)

static func interpolated(previous:Vector2,current:Vector2,alpha:float) -> Vector2:
	# Wrapped/teleported coordinates snap; never draw a line across the ocean.
	return current if previous.distance_squared_to(current)>10000.0 else previous.lerp(current,clampf(alpha,0.0,1.0))


# Render-owned observation. Never store a resident Dictionary reference or
# call simulation methods. Automatic shots consume committed event notices.
const DIRECTOR_SCORES={"creature.life.birth":100,"creature.life.arrival":80,"creature.life.brood":70,"creature.life.courtship":60,"creature.life.mutation":50,"creature.territory.claim":40}
const CHILD_EVENTS: Array[String]=["creature.life.birth","creature.life.arrival","creature.life.brood","creature.life.milestone","creature.life.rest","creature.life.mutation"]
const DIRECTOR_COOLDOWN:=8.0
const DIRECTOR_HOLD:=5.0
const EVENT_TTL:=3.0
var child_filter:bool=false
var mode: String="manual"
var target_uuid: String=""
var status: String="idle"
var clock: float=0.0
var next_shot: float=0.0
var hold_until: float=0.0
var pending: Dictionary={}
var last_event: String=""
var total_count: int=0
var visible_count: int=0

func manual() -> void:
	if mode!="manual" or not target_uuid.is_empty() or status!="idle":
		revision+=1
	mode="manual"
	target_uuid=""
	status="idle"
	pending.clear()
	last_event=""

func follow(uid:String) -> bool:
	if uid.is_empty() or uid.length()>128:
		return false
	mode="follow"
	target_uuid=uid
	status="tracking"
	pending.clear()
	last_event=""
	revision+=1
	return true

func automatic() -> void:
	mode="auto"
	status="waiting"
	target_uuid=""
	last_event=""
	pending.clear()
	next_shot=clock
	revision+=1

func allows_decoration(kind:String) -> bool:
	return not child_filter or kind in CHILD_EVENTS

func set_child_filter(enabled:bool) -> void:
	if child_filter==enabled:
		return
	child_filter=enabled
	# Drop hidden queued shots and end a hidden automatic shot, but keep
	# manual/follow selection and factual target departure processing.
	if not pending.is_empty() and not allows_decoration(str(pending.type)):
		pending.clear()
	if mode=="auto" and not last_event.is_empty() and not allows_decoration(last_event):
		target_uuid=""
		last_event=""
		status="waiting"
	revision+=1

func suspend_presentation() -> void:
	# Follow identity survives a display sleep. Director shots do not.
	pending.clear()
	last_event=""
	if mode=="auto":
		target_uuid=""
		status="waiting"
		next_shot=clock
		hold_until=clock
		revision+=1

func offer_event(event:Dictionary) -> void:
	var kind:String=str(event.get("type",""))
	var uid:String=str(event.get("uuid",""))
	if kind=="creature.life.death" and uid==target_uuid and not uid.is_empty():
		mode="manual"
		target_uuid=""
		status="dead"
		last_event=""
		pending.clear()
		revision+=1
		return
	if mode!="auto" or not allows_decoration(kind) or not DIRECTOR_SCORES.has(kind) or uid.is_empty() or uid.length()>128:
		return
	if not event.get("position") is Vector2 or not event.position.is_finite():
		return
	var score:int=int(DIRECTOR_SCORES[kind])
	if pending.is_empty() or clock-float(pending.at)>EVENT_TTL or score>int(pending.score):
		pending={"uuid":uid,"type":kind,"score":score,"at":clock}

func nearest(rows:Array,point:Vector2) -> String:
	if not point.is_finite() or rows.size()>1000:
		return ""
	var best:float=INF
	var uid:String=""
	for c in rows:
		if not c is Dictionary or not c.get("pos") is Vector2 or not c.pos.is_finite():
			continue
		var id:String=str(c.get("uuid",""))
		if id.is_empty() or id.length()>128:
			continue
		var distance:float=point.distance_squared_to(c.pos)
		if distance<best or (distance==best and id<uid):
			best=distance
			uid=id
	return uid

func sample(rows:Array,dt:float) -> void:
	if not is_finite(dt) or dt<0.0 or rows.size()>1000:
		return
	clock+=minf(dt,1.0)
	if mode=="auto":
		if not pending.is_empty() and clock-float(pending.at)>EVENT_TTL:
			pending.clear()
		if clock>=next_shot and not pending.is_empty():
			target_uuid=str(pending.uuid)
			last_event=str(pending.type)
			pending.clear()
			next_shot=clock+DIRECTOR_COOLDOWN
			hold_until=clock+DIRECTOR_HOLD
			status="tracking"
			revision+=1
		elif not target_uuid.is_empty() and clock>=hold_until:
			target_uuid=""
			status="waiting"
			revision+=1
	total_count=rows.size()
	visible_count=0
	var target:Variant=null
	for c in rows:
		if not c is Dictionary or not c.get("pos") is Vector2 or not c.pos.is_finite():
			continue
		if not target_uuid.is_empty() and c.get("uuid")==target_uuid:
			target=c.pos
		if visible(c.pos):
			visible_count+=1
	if target_uuid.is_empty():
		return
	if target==null:
		target_uuid=""
		status="unavailable" if mode=="follow" else "waiting"
		if mode=="follow":
			mode="manual"
		revision+=1
		return
	var factor:float=maxf(2.0,zoom)
	var alpha:float=1.0-exp(-4.0*minf(dt,0.25))
	configure(center.lerp(target,alpha),factor)
	# Counts correspond to the published camera transform, not the
	# previous frame's rectangle after a follow zoom or pan.
	visible_count=0
	for c in rows:
		if c is Dictionary and c.get("pos") is Vector2 and visible(c.pos):
			visible_count+=1

func overview() -> Dictionary:
	# No private target UUID, event text or raw health crosses the wire.
	return {"mode":mode,"targetStatus":status,"visibleCount":visible_count,"totalCount":total_count}


# Presentation-only wall-clock dimming; independent of simulated sunlight.
static func night_dim(policy:Dictionary,minute:int) -> float:
	if policy.get("enabled")!=true or minute<0 or minute>=1440:
		return 0.0
	for key in ["startMinute","endMinute","percent"]:
		var value:Variant=policy.get(key)
		if not (value is int or value is float) or not is_finite(float(value)) or floorf(float(value))!=float(value):
			return 0.0
	var start:int=int(policy.startMinute)
	var end:int=int(policy.endMinute)
	var percent:int=int(policy.percent)
	if start<0 or start>=1440 or end<0 or end>=1440 or start==end or percent<20 or percent>100:
		return 0.0
	var active:bool=(minute>=start and minute<end) if start<end else (minute>=start or minute<end)
	return 1.0-float(percent)/100.0 if active else 0.0

func remote_command(cmd:Dictionary,scope:Dictionary,pid:int,now:float,local_at:float,rows:Array) -> bool:
	if cmd.get("version")!=1 or scope.is_empty() or cmd.get("worldId")!=scope.get("worldId") or cmd.get("worldEpoch")!=scope.get("worldEpoch") or cmd.get("enginePid")!=pid:
		return false
	var issued:Variant=cmd.get("issuedAt")
	if not (issued is int or issued is float) or not is_finite(float(issued)) or float(issued)<=local_at or now-float(issued)<0.0 or now-float(issued)>3.0:
		return false
	match cmd.get("mode"):
		"manual":
			manual()
			return true
		"auto":
			automatic()
			return true
		"follow":
			var uid:Variant=cmd.get("uuid")
			if not uid is String or uid.length()!=36 or rows.size()>1000:
				return false
			for row in rows:
				if row is Dictionary and row.get("uuid")==uid:
					return follow(uid)
	return false


# A display grid, not a biological region partition. Hidden migration
# margins are counted separately instead of inventing map positions.
const MAP_COLUMNS:=12
const MAP_ROWS:=8
func distribution(rows:Array) -> Dictionary:
	if rows.size()>1000:
		return {}
	var cells:=PackedInt32Array()
	cells.resize(MAP_COLUMNS*MAP_ROWS)
	var outside:int=0
	var visible_total:int=0
	for row in rows:
		if not row is Dictionary or not row.get("pos") is Vector2 or not row.pos.is_finite() or not Rect2(Vector2.ZERO,SIZE).has_point(row.pos):
			outside+=1
			continue
		var pos:Vector2=row.pos
		var col:int=clampi(floori(pos.x/SIZE.x*MAP_COLUMNS),0,MAP_COLUMNS-1)
		var line:int=clampi(floori(pos.y/SIZE.y*MAP_ROWS),0,MAP_ROWS-1)
		cells[line*MAP_COLUMNS+col]+=1
		if visible(pos):
			visible_total+=1
	return {"cells":cells,"outside":outside,"total":rows.size(),"visible":visible_total}

func map_jump(point:Vector2,map_rect:Rect2) -> bool:
	if not map_rect.has_area() or not point.is_finite() or not map_rect.has_point(point):
		return false
	var target:Vector2=(point-map_rect.position)/map_rect.size*SIZE
	if not configure(target,maxf(2.0,zoom)):
		return false
	manual()
	return true
