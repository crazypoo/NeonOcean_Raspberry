extends RefCounted
## All entries originate from the detached render projection, never the
## simulation. Each UUID is rendered as one sprite OR one school member.
const Grid=preload("res://core/spatial_grid.gd")
var grid=Grid.new()
var simplified:Dictionary={}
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
		var small:bool=enabled and pixels<(10.0 if simplified.get(uid,false) else 6.0)
		var ordinary:bool=str(c.get("action","cruise"))=="cruise" and not bool(c.get("brooding",false)) and float(c.get("health",100.0))>=70.0
		simplified[uid]=small and ordinary
		if small and ordinary:
			simplified_count+=1
		if small and ordinary and bool(c.spec.get("school",false)) and c.spec.shape=="fish" and c.spec.get("appearance",{}).is_empty():
			var key:String="%s:%d:%d"%[c.spec.id,floori(p.x/40.0),floori(p.y/40.0)]
			if not aggregates.has(key):
				aggregates[key]={"sum":Vector2.ZERO,"members":[],"sample":c}
			aggregates[key].sum+=p
			aggregates[key].members.append(uid)
		else:
			individual.append(c)
	var schools:Array[Dictionary]=[]
	for row in aggregates.values():
		if row.members.size()<2:
			individual.append(row.sample)
		else:
			schools.append({"position":row.sum/float(row.members.size()),"count":row.members.size(),"ids":row.members,"sample":row.sample})
	for uid in simplified.keys():
		if not live.has(uid):
			simplified.erase(uid)
	summary={"worldSlots":creatures.size(),"visibleSlots":visible_count,"culledSlots":creatures.size()-visible_count,"individualSprites":individual.size(),"schoolGroups":schools.size(),"simplifiedSlots":simplified_count}
	return {"individual":individual,"schools":schools}
