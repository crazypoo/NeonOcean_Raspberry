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
var display_layout:Dictionary={}
var control_revision:int=-1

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
	display_layout.clear()
	control_revision=-1

func hide() -> void:
	# Keep watermark on temporary modal/thermal suppression; never revive
	# the same mailbox merely because the display became available again.
	pool.clear()
	visual.clear()
	display_layout.clear()

# Presentation-only check of the owner-local pause latch. The Python
# transaction gate remains authoritative; invalid input only hides visitors.
static func owner_revision(master:String) -> int:
	if master.is_empty() or not DirAccess.dir_exists_absolute(master):
		return -2
	var path:String=master.path_join("shared-control-v1.json")
	if not FileAccess.file_exists(path):
		return 0
	var file:=FileAccess.open(path,FileAccess.READ)
	if file==null or file.get_length()>512:
		return -2
	var value:Variant=JSON.parse_string(file.get_as_text())
	file.close()
	if not value is Dictionary or value.size()!=3 or not integral(value.get("version"),1,1) or not value.get("paused") is bool or not integral(value.get("revision"),0,2147483646):
		return -2
	return -2 if value.paused else int(value.revision)

func read(path:String,expected:Dictionary,wall:float,now:int,revision:int=-1) -> bool:
	if path.is_empty() or not FileAccess.file_exists(path):
		hide()
		return false
	var f:=FileAccess.open(path,FileAccess.READ)
	if f==null or f.get_length()>MAX_BYTES:
		hide()
		return false
	var value:Variant=JSON.parse_string(f.get_as_text())
	f.close()
	return ingest(value,expected,wall,now,revision)

func ingest(value:Variant,expected:Dictionary,wall:float,now:int,revision:int=-1) -> bool:
	if not Album.scope_matches(scope,expected):
		clear()
		scope=expected.duplicate(true)
	if not value is Dictionary or not Album.scope_matches(value.get("scope"),expected) or not integral(value.get("version"),1,1):
		hide()
		return false
	var status:Variant=value.get("status")
	if revision<-1 or (revision>=0 and (not status is Dictionary or not integral(status.get("controlRevision"),revision,revision))):
		hide()
		return false
	if revision!=control_revision:
		clear()
		scope=expected.duplicate(true)
		control_revision=revision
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
		next_frames[entry.peer]={"session":entry.session,"sequence":int(entry.sequence),"revision":int(entry.revision),"rowsJSON":JSON.stringify(rows),"deadline":now+maxi(0,remaining)}
		if remaining<=0 or safe.is_empty():
			continue
		if not next_pool.admit_scoped(str(expected.worldId),int(expected.worldEpoch),entry.peer,entry.session,int(entry.sequence),safe,now,remaining):
			hide()
			return false
		for row in safe:
			var key:String=entry.peer+":"+entry.session+":"+row.uuid
			# Never interpolate across a manager restart, expired lease or
			# replacement session. An expired visual is not a live visitor.
			var prior:Dictionary=visual.get(key,{}) if not old.is_empty() and now<int(old.deadline) and old.session==entry.session else {}
			var from:Vector2=row.position if prior.is_empty() else point(prior,now)
			# Snap large displacements; no invented crossing or extrapolation.
			if from.distance_to(row.position)>320.0:
				from=row.position
			# Only a new authenticated sample near an edge fades in; never
			# fabricate a trajectory, carry a visitor across epochs, or retain
			# a departed/revoked projection for an exit animation.
			var edge:bool=minf(minf(row.position.x,1280.0-row.position.x),minf(row.position.y,720.0-row.position.y))<=48.0
			var entered:int=int(prior.get("entered",now if edge else now-350))
			next_visual[key]={"from":from,"to":row.position,"at":now,"entered":entered,"species":row.species,"peer":entry.peer}
	pool=next_pool
	frames=next_frames
	visual=next_visual
	manager_epoch=epoch
	display_layout=parse_layout(status.get("displayLayout"),next_frames)
	if not display_layout.is_empty() and status.has("displaySeams"):
		# An invalid/newly missing seam list never grants guessed adjacency.
		display_layout["seams"]=parse_seams(status.displaySeams,display_layout,str(status.displayLayout.revision))
	var tile:Variant=status.get("displayTile")
	if not display_layout.is_empty() and tile is Dictionary and tile.size()==4 and integral(tile.get("version"),1,1) and tile.get("revision")==status.displayLayout.revision and tile.get("ecologyWrites")==false and integral(tile.get("remainingMs"),1,5000):
		display_layout["tileDeadline"]=now+maxi(0,int(tile.remainingMs)-ceili((wall-float(stamp))*1000.0))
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
			var item:Dictionary=visual[key]
			var alpha:float=smoothstep(0.0,1.0,clampf(float(now-int(item.entered))/350.0,0.0,1.0))
			result.append({"peer":row.peer,"species":row.species,"position":point(item,now),"alpha":alpha})
	return result


static func unit_number(value:Variant) -> bool:
	return (value is int or value is float) and is_finite(float(value)) and float(value)>=0.0 and float(value)<=1.0

static func parse_layout(value:Variant,peer_frames:Dictionary) -> Dictionary:
	if not value is Dictionary or value.size()!=5 or value.get("ecologyWrites")!=false or not hex64(value.get("revision")) or not hex64(value.get("localPeer")) or peer_frames.has(value.localPeer):
		return {}
	var extent:Variant=value.get("extent")
	var screens:Variant=value.get("screens")
	if not extent is Array or extent.size()!=2 or not unit_number(extent[0]) or not unit_number(extent[1]) or float(extent[0])<=0.0 or float(extent[1])<=0.0:
		return {}
	if not screens is Array or screens.size()<2 or screens.size()>5 or screens.size()!=peer_frames.size()+1:
		return {}
	var bounds:=Vector2(float(extent[0]),float(extent[1]))
	var rects:Dictionary={}
	for screen in screens:
		if not screen is Dictionary or screen.size()!=2 or not hex64(screen.get("peer")) or rects.has(screen.peer) or (screen.peer!=value.localPeer and not peer_frames.has(screen.peer)):
			return {}
		var v:Variant=screen.get("rect")
		if not v is Array or v.size()!=4:
			return {}
		for component in v:
			if not unit_number(component):
				return {}
		var rect:=Rect2(float(v[0]),float(v[1]),float(v[2]),float(v[3]))
		if rect.size.x<=0.0 or rect.size.y<=0.0 or rect.end.x>bounds.x+0.00001 or rect.end.y>bounds.y+0.00001:
			return {}
		for prior in rects.values():
			if rect.intersects(prior):
				var intersection:Rect2=rect.intersection(prior)
				if intersection.size.x>0.00001 and intersection.size.y>0.00001:
					return {}
		rects[screen.peer]=rect
	if not rects.has(value.localPeer):
		return {}
	return {"extent":bounds,"rects":rects,"localPeer":value.localPeer,"revision":value.revision}

static func parse_seams(value:Variant,layout:Dictionary,revision:String) -> Array:
	var result:Array=[]
	if not value is Dictionary or value.size()!=3 or not integral(value.get("version"),1,1) or value.get("revision")!=revision:
		return result
	var edges:Variant=value.get("edges")
	if not edges is Array or edges.size()>10:
		return result
	var rects:Dictionary=layout.rects
	var seen:Dictionary={}
	for edge in edges:
		if not edge is Dictionary or edge.size()!=4 or not hex64(edge.get("first")) or not hex64(edge.get("second")) or edge.first==edge.second or not rects.has(edge.first) or not rects.has(edge.second) or edge.get("axis") not in ["horizontal","vertical"]:
			return []
		var pair:Array=[edge.first,edge.second]
		pair.sort()
		var key:String=pair[0]+":"+pair[1]
		if seen.has(key):
			return []
		seen[key]=true
		var span:Variant=edge.get("span")
		if not span is Array or span.size()!=2 or not unit_number(span[0]) or not unit_number(span[1]) or float(span[1])<=float(span[0]):
			return []
		var a:Rect2=rects[edge.first]
		var b:Rect2=rects[edge.second]
		var horizontal:bool=edge.axis=="horizontal"
		var low:float=maxf(a.position.y,b.position.y) if horizontal else maxf(a.position.x,b.position.x)
		var high:float=minf(a.end.y,b.end.y) if horizontal else minf(a.end.x,b.end.x)
		var gap:float=b.position.x-a.end.x if horizontal else b.position.y-a.end.y
		if gap< -0.00001 or absf(float(span[0])-low)>0.00001 or absf(float(span[1])-high)>0.00001:
			return []
		result.append(edge.duplicate(true))
	return result

func current_layout(now:int) -> Dictionary:
	if display_layout.is_empty():
		return {}
	for frame in frames.values():
		if now>=int(frame.deadline):
			return {}
	return display_layout

# Fixed overview camera for the calibrated physical atlas. This is a
# presentation-only coordinate system, not a shared ecological world.
# One uniform scale preserves physical screen proportions and bezel gaps.
static func atlas_viewport(layout:Dictionary,content:Rect2) -> Dictionary:
	if layout.is_empty() or not content.position.is_finite() or not content.size.is_finite() or content.size.x<=0.0 or content.size.y<=0.0:
		return {}
	var extent:Vector2=layout.extent
	var scale:float=minf(content.size.x/extent.x,content.size.y/extent.y)
	var origin:Vector2=content.position+(content.size-extent*scale)*0.5
	var regions:Dictionary={}
	for peer in layout.rects:
		var mm:Rect2=layout.rects[peer]
		regions[peer]=Rect2(origin+mm.position*scale,mm.size*scale)
	return regions

# A calibrated local camera maps the physical active rectangle, not its
# chassis, to the entire matching-aspect canvas. Its world scale is common
# across every peer; logical resident positions remain owner-local.
static func tile_camera(layout:Dictionary,canvas:Rect2) -> Dictionary:
	if layout.is_empty() or not canvas.has_area() or not canvas.position.is_finite() or not canvas.size.is_finite():
		return {}
	var home:Rect2=layout.rects[layout.localPeer]
	if absf((canvas.size.x/canvas.size.y)/(home.size.x/home.size.y)-1.0)>0.05:
		return {}
	var unit:float=minf(canvas.size.x/home.size.x,canvas.size.y/home.size.y)
	var fitted:=Rect2(canvas.get_center()-home.size*unit*0.5,home.size*unit)
	return {"canvas":fitted,"physical":home,"extent":layout.extent,"scale":unit/1280.0}

func tile(now:int,canvas:Rect2) -> Dictionary:
	var layout:Dictionary=current_layout(now)
	if layout.is_empty() or now>=int(layout.get("tileDeadline",-1)):
		return {}
	return tile_camera(layout,canvas)

static func tile_point(camera:Dictionary,position:Vector2) -> Vector2:
	var canvas:Rect2=camera.canvas
	return canvas.position+position/Vector2(1280.0,720.0)*canvas.size

# Scene positions retain their local logical axes; sprite sizes use the
# uniform physical scale separately, so mixed aspect tiles do not stretch fish.
static func tile_scene_matrix(camera:Dictionary) -> Transform2D:
	var canvas:Rect2=camera.canvas
	return Transform2D(Vector2(canvas.size.x/1280.0,0.0),Vector2(0.0,canvas.size.y/720.0),canvas.position)

static func tile_water_color(global_depth:float) -> Color:
	return Color("#0b4159").lerp(Color("#020e24"),clampf(global_depth,0.0,1.0))

static func atlas_point(region:Rect2,position:Vector2) -> Vector2:
	# No invented cross-boundary movement. Each sample remains in its
	# authenticated owner's physical region, with its own logical axes.
	return region.position+Vector2(clampf(position.x/1280.0,0.0,1.0),clampf(position.y/720.0,0.0,1.0))*region.size

# Read-only grouping cue on the calibrated overview. It does not steer
# either animal, grant remote authority, or assert a real social bond.
# Local sample must be an existing schooling species in the current renderer.
static func boundary_school_links(regions:Dictionary,local_peer:String,local_samples:Array,remote_samples:Array,seams:Variant=null) -> Array[Dictionary]:
	var links:Array[Dictionary]=[]
	if not regions.has(local_peer) or local_samples.size()>32 or remote_samples.size()>32:
		return links
	var home:Rect2=regions[local_peer]
	if home.size.x<=0.0 or home.size.y<=0.0:
		return links
	for local in local_samples:
		if local.get("school")!=true or not local.get("species") is String or not local.get("position") is Vector2:
			continue
		var lp:Vector2=local.position
		if not lp.is_finite() or lp.x<0.0 or lp.x>1280.0 or lp.y<0.0 or lp.y>720.0:
			continue
		var best:Dictionary={}
		var best_distance:float=INF
		for remote in remote_samples:
			var peer:String=str(remote.get("peer",""))
			if peer==local_peer or not regions.has(peer) or remote.get("species")!=local.species or not remote.get("position") is Vector2:
				continue
			var rp:Vector2=remote.position
			var area:Rect2=regions[peer]
			if not rp.is_finite() or rp.x<0.0 or rp.x>1280.0 or rp.y<0.0 or rp.y>720.0 or area.size.x<=0.0 or area.size.y<=0.0:
				continue
			var p:Vector2=atlas_point(home,lp)
			var q:Vector2=atlas_point(area,rp)
			var gap:float=minf(home.size.x,area.size.x)*0.2
			var adjacent:bool=false
			var vertical:bool=false
			if seams is Array:
				for edge in seams:
					var forward:bool=edge.first==local_peer and edge.second==peer
					var reverse:bool=edge.second==local_peer and edge.first==peer
					if not forward and not reverse:
						continue
					vertical=edge.axis=="vertical"
					if vertical:
						adjacent=((forward and lp.y>=655.0 and rp.y<=65.0) or (reverse and lp.y<=65.0 and rp.y>=655.0)) and p.x>=area.position.x and p.x<=area.end.x and q.x>=home.position.x and q.x<=home.end.x
					else:
						adjacent=((forward and lp.x>=1165.0 and rp.x<=115.0) or (reverse and lp.x<=115.0 and rp.x>=1165.0)) and p.y>=area.position.y and p.y<=area.end.y and q.y>=home.position.y and q.y<=home.end.y
					break
			else:
				# Older managers expose only rectangles; retain bounded
				# horizontal cues without inferring vertical adjacency.
				if area.position.x>=home.end.x-0.001 and area.position.x-home.end.x<=gap:
					adjacent=lp.x>=1165.0 and rp.x<=115.0 and p.y>=area.position.y and p.y<=area.end.y and q.y>=home.position.y and q.y<=home.end.y
				elif home.position.x>=area.end.x-0.001 and home.position.x-area.end.x<=gap:
					adjacent=lp.x<=115.0 and rp.x>=1165.0 and p.y>=area.position.y and p.y<=area.end.y and q.y>=home.position.y and q.y<=home.end.y
			if not adjacent:
				continue
			var distance:float=absf(p.x-q.x) if vertical else absf(p.y-q.y)
			var threshold:float=minf(home.size.x,area.size.x)*115.0/1280.0 if vertical else minf(home.size.y,area.size.y)*115.0/720.0
			if distance>threshold or distance>=best_distance:
				continue
			best_distance=distance
			best={"from":p,"to":q,"alpha":clampf(float(remote.get("alpha",1.0)),0.0,1.0),"ecologyWrites":false}
		if not best.is_empty():
			links.append(best)
			if links.size()>=16:
				break
	return links

func atlas(now:int,content:Rect2) -> Dictionary:
	var layout:Dictionary=current_layout(now)
	if layout.is_empty():
		return {}
	var regions:Dictionary=atlas_viewport(layout,content)
	if regions.is_empty():
		return {}
	return {"regions":regions,"localPeer":layout.localPeer,"seams":layout.get("seams")}
