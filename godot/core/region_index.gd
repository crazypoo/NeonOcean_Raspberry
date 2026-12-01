extends RefCounted
## Derived spatial partition, not a second ecological owner. Coordinates include
## the existing hidden migration margins. Dense row order remains unchanged.
const ORIGIN:=Vector2(-640.0,0.0)
const CELL:=Vector2(320.0,240.0)
const COLS:=8
const ROWS:=3
const LIMIT:=1000
var _membership:Dictionary={}
var _buckets:Dictionary={}
var _positions:Array[Vector2]=[]
var _ids:Array[String]=[]
var _revision:int=0
const HISTORY_BATCHES:=64
const HISTORY_ROWS:=2048
var _epoch:int=0
var _floor:int=0
var _history:Array[Dictionary]=[]
var _history_rows:int=0

static func layout() -> Dictionary:
	return {"version":1,"originX":-640,"originY":0,"cellWidth":320,"cellHeight":240,"columns":8,"rows":3}

static func valid_layout(value:Variant) -> bool:
	if not value is Dictionary or value.size()!=7:
		return false
	for key in layout():
		var n:Variant=value.get(key)
		if not (n is int or n is float) or not is_finite(float(n)) or n!=layout()[key]:
			return false
	return true

static func cell(p:Vector2) -> int:
	if not p.is_finite():
		return -1
	# Clamp before integer conversion: old saves may contain hidden positions.
	var x:=floori(clampf((p.x-ORIGIN.x)/CELL.x,0.0,float(COLS-1)))
	var y:=floori(clampf((p.y-ORIGIN.y)/CELL.y,0.0,float(ROWS-1)))
	return y*COLS+x

static func bounds(index:int) -> Rect2:
	if index<0 or index>=COLS*ROWS:
		return Rect2()
	return Rect2(ORIGIN+Vector2(float(index%COLS),floorf(float(index)/COLS))*CELL,CELL)

func clear() -> void:
	_membership.clear()
	_buckets.clear()
	_positions.clear()
	_ids.clear()
	_history.clear()
	_history_rows=0
	_revision=0
	_floor=0
	_epoch+=1

# Stage complete membership before replacing the index. Crossings are one
# bounded, committed batch; births/deaths are not migrations. Rebuild of the
# same positions emits no second crossing and never changes canonical rows.
func sync(creatures:Array) -> bool:
	if creatures.size()>LIMIT:
		return false
	var next:Dictionary={}
	var buckets:Dictionary={}
	var positions:Array[Vector2]=[]
	var ids:Array[String]=[]
	var migrations:Array[Dictionary]=[]
	for i in range(creatures.size()):
		if not creatures[i] is Dictionary:
			return false
		var c:Dictionary=creatures[i]
		if not c.get("uuid") is String:
			return false
		var uid:String=c.uuid
		var p:Variant=c.get("pos")
		if uid.is_empty() or next.has(uid) or not p is Vector2 or not p.is_finite():
			return false
		var region:=cell(p)
		next[uid]=region
		if not buckets.has(region):
			buckets[region]=[]
		buckets[region].append(i)
		positions.append(p)
		ids.append(uid)
		if _membership.has(uid) and int(_membership[uid])!=region:
			migrations.append({"uuid":uid,"from":int(_membership[uid]),"to":region})
	if next!=_membership:
		_revision+=1
		for row in migrations:
			row.revision=_revision
		# Keep whole revision batches; no partially replayed crossing batch.
		_history.append({"revision":_revision,"items":migrations})
		_history_rows+=migrations.size()
		while _history.size()>HISTORY_BATCHES or _history_rows>HISTORY_ROWS:
			var removed:Dictionary=_history.pop_front()
			_history_rows-=removed.items.size()
			_floor=int(removed.revision)
	_membership=next
	_buckets=buckets
	_positions=positions
	_ids=ids
	return true

func membership() -> Dictionary:
	return _membership.duplicate()
func migration_batch(after:int=-1,epoch:int=-1) -> Dictionary:
	# Independent cursor per reader. Restore/overflow forces a fresh baseline;
	# never replay a crossing from an obsolete world epoch.
	var reset:=epoch!=_epoch or after<_floor or after>_revision
	var items:Array[Dictionary]=[]
	if not reset:
		for batch in _history:
			if int(batch.revision)>after:
				for row in batch.items:
					items.append(row.duplicate(true))
	return {"epoch":_epoch,"revision":_revision,"reset":reset,"items":items}

func matches_rows(creatures:Array) -> bool:
	if creatures.size()!=_ids.size():
		return false
	for i in range(creatures.size()):
		if creatures[i].uuid!=_ids[i] or creatures[i].pos!=_positions[i]:
			return false
	return true

func query(window:Rect2,halo:float=0.0) -> Array[int]:
	var result:Array[int]=[]
	if not window.position.is_finite() or not window.size.is_finite() or window.size.x<=0 or window.size.y<=0 or not is_finite(halo) or halo<0 or halo>4096:
		return result
	var area:=window.grow(halo)
	if not area.position.is_finite() or not area.end.is_finite():
		return result
	# Each resident is owned by exactly one cell. A halo is a read query,
	# never a duplicate resident or a second opportunity to mutate it.
	var low:=cell(area.position)
	var high:=cell(area.end)
	for y in range(floori(float(low)/COLS),floori(float(high)/COLS)+1):
		for x in range(low%COLS,high%COLS+1):
			for i in _buckets.get(y*COLS+x,[]):
				if area.has_point(_positions[i]):
					result.append(i)
	result.sort()
	return result

func summary() -> Dictionary:
	var rows:Array[Dictionary]=[]
	for i in range(COLS*ROWS):
		rows.append({"region":i,"residentSlots":_buckets.get(i,[]).size()})
	return {"layout":layout(),"revision":_revision,"residentSlots":_ids.size(),"regions":rows}
