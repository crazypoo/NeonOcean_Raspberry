extends RefCounted
## Scene-local nonliving interaction props, never habitat decorations,
## food, biomass, inventory or durable resources. Bounded 2D carry proxy.
const Micro=preload("res://core/microhabitat_v1.gd")
const MAX_OBJECTS:int=8
const RADIUS:float=4.0
const MAX_CARRY:float=24.0
const MAX_HOLD_TICKS:int=90
var _rows:Dictionary={}
var _held:Dictionary={}
var grabs:int=0
var carries:int=0
var releases:int=0

func clear() -> void:
	_rows.clear()
	_held.clear()
	grabs=0
	carries=0
	releases=0

func configure(layout:Dictionary) -> void:
	clear()
	# A distinct small loose shell fragment near a fixed shell feature.
	# No modification of the feature or its shelter/collision metadata.
	for feature in layout.get("features",[]):
		if _rows.size()>=MAX_OBJECTS:
			break
		if feature.kind!="shell":
			continue
		var center:Vector2=feature.center
		for side in [1.0,-1.0]:
			var p:Vector2=center+Vector2(side*(float(feature.footprint)+12.0),0)
			if valid_position(layout,p) and separated(p,""):
				_rows["loose:"+str(feature.id)]={"position":p,"holder":"","offset":Vector2.ZERO,"distance":0.0,"deadline":0,"cooldown":0}
				break

static func valid_position(layout:Dictionary,p:Vector2) -> bool:
	return p.is_finite() and p.x>=RADIUS and p.x<=1280.0-RADIUS and p.y>=RADIUS and p.y<=720.0-RADIUS and not Micro.blocked(layout,p,p,RADIUS)

func separated(p:Vector2,skip:String) -> bool:
	for id in _rows:
		if id!=skip and p.distance_to(_rows[id].position)<2.0*RADIUS:
			return false
	return true

static func ready(c:Dictionary) -> bool:
	return c.get("spec",{}).get("id","") in ["octopus","common_octopus"] and c.get("action","")=="cruise" and float(c.get("health",0))>=75 and float(c.get("energy",0))>=55 and float(c.get("satiety",0))>=65 and float(c.get("stress",100))<=35 and not c.get("resting",false) and not c.get("air_risk",false) and not c.get("environment_risk",false)

func holds(uid:String) -> bool:
	return _held.has(uid)

func release(uid:String,tick:int) -> void:
	var id:String=str(_held.get(uid,""))
	if id.is_empty():
		return
	_held.erase(uid)
	if _rows.has(id):
		_rows[id].holder=""
		_rows[id].cooldown=tick+90
		_rows[id].offset=Vector2.ZERO
		releases+=1

func begin_tick(creatures:Array,tick:int,active:bool) -> void:
	if _held.is_empty():
		return
	var live:Dictionary={}
	for c in creatures:
		live[str(c.uuid)]=c
	for uid in _held.keys():
		var row:Dictionary=_rows[_held[uid]]
		if not active or not live.has(uid) or not ready(live[uid]) or tick>=int(row.deadline):
			release(uid,tick)

func candidate(layout:Dictionary,c:Dictionary,heading:Vector2,body:float,band:Vector2,tick:int) -> Dictionary:
	if not ready(c) or holds(str(c.uuid)):
		return {}
	var p:Vector2=c.pos
	for id in _rows:
		var row:Dictionary=_rows[id]
		var delta:Vector2=Vector2(row.position)-p
		var distance:float=delta.length()
		if not str(row.holder).is_empty() or tick<int(row.cooldown) or distance<=body+RADIUS+5.0 or distance>70.0 or heading.dot(delta)<0.0:
			continue
		var dest:Vector2=row.position-delta.normalized()*(body+RADIUS)
		if dest.y>=band.x and dest.y<=band.y and Micro.reachable(layout,p,dest,body):
			return {"kind":"object_grab","position":dest,"featureId":str(id)}
	return {}

func valid_target(id:String,target:Vector2,body:float,tick:int) -> bool:
	if not _rows.has(id):
		return false
	var row:Dictionary=_rows[id]
	return str(row.holder).is_empty() and tick>=int(row.cooldown) and absf(target.distance_to(row.position)-(body+RADIUS))<0.1

func carry_goal(layout:Dictionary,c:Dictionary,body:float,band:Vector2,tick:int) -> Dictionary:
	var uid:String=str(c.uuid)
	if not holds(uid) or not ready(c):
		return {}
	var id:String=str(_held[uid])
	var row:Dictionary=_rows[id]
	if tick>=int(row.deadline):
		return {}
	var p:Vector2=c.pos
	var offset:Vector2=row.offset
	var remaining:float=MAX_CARRY-float(row.distance)
	if remaining<0.5:
		return {}
	var dest:Vector2=p+offset.normalized()*minf(12.0,remaining)
	var next:Vector2=dest+offset
	if dest.y<band.x or dest.y>band.y or not Micro.reachable(layout,p,dest,body) or not valid_position(layout,next) or Micro.blocked(layout,row.position,next,RADIUS) or not separated(next,id):
		return {}
	return {"kind":"object_carry","position":dest,"featureId":id}

# Only called after canonical movement publication. Single writer, atomic
# claim, no coordinate writes to the animal, no motion/food fabrication.
func commit(layout:Dictionary,c:Dictionary,selected:Dictionary,opening:Vector2,closing:Vector2,body:float,tick:int,arrived:bool) -> void:
	var uid:String=str(c.uuid)
	if not ready(c) or c.pos!=closing or not opening.is_finite() or not closing.is_finite():
		release(uid,tick)
		return
	var id:String=str(selected.get("featureId",""))
	if holds(uid):
		if selected.get("kind")!="object_carry" or id!=_held[uid]:
			release(uid,tick)
			return
		var row:Dictionary=_rows[id]
		var delta:Vector2=closing-opening
		var next:Vector2=closing+Vector2(row.offset)
		if not Vector2(row.position).is_equal_approx(opening+Vector2(row.offset)):
			release(uid,tick)
			return
		var distance:float=delta.length()
		if tick>=int(row.deadline) or distance<=0.001 or distance>8.0 or float(row.distance)+distance>MAX_CARRY+0.001 or opening.distance_to(selected.position)<=closing.distance_to(selected.position) or not valid_position(layout,next) or Micro.blocked(layout,row.position,next,RADIUS) or not separated(next,id):
			release(uid,tick)
			return
		row.position=next
		row.distance=float(row.distance)+distance
		carries+=1
		if float(row.distance)>=MAX_CARRY-0.5:
			release(uid,tick)
		return
	if not arrived or selected.get("kind")!="object_grab" or not valid_target(id,selected.position,body,tick) or closing.distance_to(selected.position)>5.0 or opening.distance_to(selected.position)<=closing.distance_to(selected.position)+0.001:
		return
	var row:Dictionary=_rows[id]
	var offset:Vector2=Vector2(row.position)-closing
	if offset.length()>body+RADIUS+5.0 or offset.length()<RADIUS or Micro.blocked(layout,closing,row.position,RADIUS):
		return
	row.holder=uid
	row.offset=offset
	row.distance=0.0
	row.deadline=tick+MAX_HOLD_TICKS
	_held[uid]=id
	grabs+=1

func projection() -> Array[Dictionary]:
	var out:Array[Dictionary]=[]
	for id in _rows:
		out.append({"id":str(id),"position":_rows[id].position,"held":not str(_rows[id].holder).is_empty()})
	return out

func stats() -> Dictionary:
	return {"objects":_rows.size(),"held":_held.size(),"grabs":grabs,"carrySteps":carries,"releases":releases}
