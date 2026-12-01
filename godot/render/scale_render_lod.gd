extends RefCounted
## All entries originate from the detached render projection, never the
## simulation. Each UUID is rendered as one sprite OR one school member.
const Grid=preload("res://core/spatial_grid.gd")
var grid=Grid.new()
var simplified:Dictionary={}
var school_cells:Dictionary={}
var school_active:Dictionary={}
var enabled:=false
var summary:Dictionary={}

func plan(creatures:Array,visual_positions:Dictionary,window,screen_scale:float) -> Dictionary:
	var positions:Array[Vector2]=[]
	for c in creatures:
		positions.append(visual_positions.get(c.uuid,c.pos))
	grid.rebuild(positions)
	var candidates:Array[int]=grid.observation_indices(positions,window.bounds(),400.0)
	var individual:Array=[]
	var aggregates:Dictionary={}
	var live:Dictionary={}
	var seen:Dictionary={}
	var visible_count:=0
	var simplified_count:=0
	var next_cells:Dictionary={}
	var next_active:Dictionary={}
	var represented:Dictionary={}
	var represented_count:=0
	for i in candidates:
		var c:Dictionary=creatures[i]
		var uid:String=c.uuid
		# Defensive duplicate rejection in the presentation layer; canonical
		# membership is separately validated before publish.
		if seen.has(uid):
			continue
		seen[uid]=true
		var p:Vector2=positions[i]
		var radius:=minf(400.0,104.0*float(c.spec.scale)*1.85)
		if not window.visible(p,radius):
			continue
		live[uid]=true
		visible_count+=1
		var pixels:float=radius*window.zoom*maxf(0.01,screen_scale)
		var small:bool=enabled and pixels<(14.0 if simplified.get(uid,false) else 9.0)
		var ordinary:bool=str(c.get("action","cruise"))=="cruise" and not bool(c.get("brooding",false)) and float(c.get("health",100.0))>=70.0 and not bool(c.get("protected",false)) and not bool(c.get("favorite",false)) and str(c.get("companion_name","")).is_empty() and str(c.get("partner_uuid","")).is_empty()
		simplified[uid]=small and ordinary
		if small and ordinary:
			simplified_count+=1
		if small and ordinary and bool(c.spec.get("school",false)) and c.spec.shape=="fish" and c.spec.get("appearance",{}).is_empty():
			var cell:=Vector2i(floori(p.x/40.0),floori(p.y/40.0))
			var previous:Vector2i=school_cells.get(uid,cell)
			# Keep a member in its previous group within a small overlap;
			# grouping remains a render decision and never changes its UUID.
			if Rect2(Vector2(previous)*40.0,Vector2(40,40)).grow(5.0).has_point(p):
				cell=previous
			next_cells[uid]=cell
			var key:String="%s:%d:%d"%[c.spec.id,cell.x,cell.y]
			if not aggregates.has(key):
				aggregates[key]={"sum":Vector2.ZERO,"members":[],"rows":[],"sample":c,"key":key}
			aggregates[key].sum+=p
			aggregates[key].members.append(uid)
			aggregates[key].rows.append(c)
		else:
			individual.append(c)
	var schools:Array[Dictionary]=[]
	for row in aggregates.values():
		var threshold:=2 if school_active.has(row.key) else 3
		if row.members.size()<threshold:
			individual.append_array(row.rows)
		else:
			next_active[row.key]=true
			schools.append({"position":row.sum/float(row.members.size()),"count":row.members.size(),"ids":row.members,"sample":row.sample,"key":row.key})
	school_cells=next_cells
	school_active=next_active
	for c in individual:
		represented[c.uuid]=true
		represented_count+=1
	for school in schools:
		for uid in school.ids:
			represented[uid]=true
			represented_count+=1
	# If a render grouping invariant fails, use the visible individual set.
	if represented.size()!=visible_count or represented_count!=visible_count:
		individual.clear()
		schools.clear()
		var fallback_seen:Dictionary={}
		for i in candidates:
			var c:Dictionary=creatures[i]
			if live.has(c.uuid) and not fallback_seen.has(c.uuid):
				individual.append(c)
				fallback_seen[c.uuid]=true
		school_active.clear()
	for uid in simplified.keys():
		if not live.has(uid):
			simplified.erase(uid)
	summary={"worldSlots":creatures.size(),"visibleSlots":visible_count,"culledSlots":creatures.size()-visible_count,"individualSprites":individual.size(),"schoolGroups":schools.size(),"aggregatedSlots":visible_count-individual.size(),"simplifiedSlots":simplified_count}
	return {"individual":individual,"schools":schools}
