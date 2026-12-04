extends RefCounted
const Graph=preload("res://core/world_graph.gd")
const Rendezvous=preload("res://core/shared_rendezvous.gd")
var graph_kernel=null
## Bounded sparse relationship graph, keyed by stable UUID pairs.
const MAX_RELATIONS := 768
var _relations: Dictionary = {}
var relations: Dictionary:
	get:
		return Graph.read(graph_kernel,"social",_relations)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned social projection")
			return
		_relations=value

# Derived steering hints only; persistent graph and resident specs remain authoritative.
var group_targets:Dictionary={}

func reset() -> void:
	graph_kernel=null
	_relations.clear()
	group_targets.clear()

static func organization(spec:Dictionary) -> Dictionary:
	return spec.get("social",{}).get("organization",{})

static func care_allowed(parent:Dictionary,young:Dictionary,kind:String) -> bool:
	if parent.is_empty() or parent.uuid==young.uuid or not young.parents.has(parent.uuid) or parent.spec.id!=young.spec.id or parent.health<=0.0 or young.health<=0.0 or parent.stage not in ["adult","elder"] or young.stage!="juvenile":
		return false
	if float(parent.personality.parental_care)<0.5:
		return false
	var policy:=organization(parent.spec)
	var mode:String=str(policy.get("careMode","both"))
	return mode=="both" or mode==kind

static func care_radius(parent:Dictionary,kind:String) -> float:
	return float(organization(parent.spec).get("careRadius",150.0 if kind=="guard" else 400.0))

static func leader_score(c:Dictionary) -> float:
	return float(c.health)+float(c.energy)+float(c.genome.boldness)*10.0

static func higher_rank(a:Dictionary,b:Dictionary) -> bool:
	if (a.stage in ["adult","elder"])!=(b.stage in ["adult","elder"]):
		return a.stage in ["adult","elder"]
	var x:=leader_score(a)
	var y:=leader_score(b)
	return x>y or (x==y and str(a.uuid)<str(b.uuid))

func plan_groups(live:Dictionary,eco,shared_natural:bool=false) -> void:
	group_targets.clear()
	var groups:Dictionary={}
	for c in live.values():
		var policy:=organization(c.spec)
		if policy.get("groupStyle","loose")=="loose" or not bool(c.spec.school) or float(c.health)<=0.0:
			continue
		if not groups.has(c.spec.id):
			groups[c.spec.id]=[]
		groups[c.spec.id].append(c)
	for members in groups.values():
		for follower in members:
			var policy:=organization(follower.spec)
			var radius:float=float(policy.groupRadius)
			var best:Dictionary={}
			var intended:=Rendezvous.target(follower,"school",eco.clock,live,shared_natural and eco.environment_enabled)
			for candidate in members:
				if candidate.uuid==follower.uuid or candidate.spec!=follower.spec or candidate.stage not in ["adult","elder"] or float(candidate.health)<55.0 or float(candidate.energy)<30.0 or not higher_rank(candidate,follower):
					continue
				if not eco.runtime_region_pair(follower.spec,candidate.spec) or follower.pos.distance_squared_to(candidate.pos)>radius*radius:
					continue
				if policy.groupStyle=="family" and not (follower.parents.has(candidate.uuid) or candidate.parents.has(follower.uuid) or follower.parents.any(func(id):return candidate.parents.has(id))):
					continue
				if candidate.uuid==intended:
					best=candidate
					break
				if best.is_empty() or higher_rank(candidate,best):
					best=candidate
			if not best.is_empty():
				group_targets[follower.uuid]=best.uuid
				# Keep the existing family/partner/predator graph semantics.
				if not _relations.has(key(follower.uuid,best.uuid)):
					observe(follower,best,"family" if policy.groupStyle=="family" else "school",eco.clock)

# A derived preference is not a completed school. Record only actual
# nearby aligned movement of two live local conspecifics.
func record_shared_schooling(sim,live:Dictionary,eco) -> void:
	if sim.life.mode!="natural" or not eco.environment_enabled or sim.lifecycle_fault:
		return
	for c in live.values():
		if not c.has("sharedRendezvous") or not bool(c.spec.school):
			continue
		var uid:=Rendezvous.target(c,"school",eco.clock,live,true)
		if uid.is_empty():
			continue
		var peer:Dictionary=live[uid]
		if peer.spec!=c.spec or not eco.runtime_region_pair(c.spec,peer.spec) or float(c.health)<55.0 or float(peer.health)<55.0 or float(c.energy)<30.0 or float(peer.energy)<30.0:
			continue
		var policy:Dictionary=organization(c.spec)
		var style:String=str(policy.get("groupStyle","loose"))
		if style=="family" and not (c.parents.has(peer.uuid) or peer.parents.has(c.uuid) or c.parents.any(func(id):return peer.parents.has(id))):
			continue
		# Organized schools must have a real planner relationship, not merely
		# two nearby swimmers with coincident headings.
		if style!="loose" and group_targets.get(c.uuid,"")!=uid and group_targets.get(uid,"")!=c.uuid:
			continue
		if bool(c.get("environment_risk",false)) or bool(peer.get("environment_risk",false)):
			continue
		if c.action not in ["cruise","follow"] or peer.action not in ["cruise","follow"] or c.pos.distance_squared_to(peer.pos)>2025.0:
			continue
		var v:Vector2=c.vel
		var w:Vector2=peer.vel
		if v.length_squared()<1.0 or w.length_squared()<1.0 or v.normalized().dot(w.normalized())<0.8:
			continue
		var evidence:=Rendezvous.complete(c,"school",uid,eco.clock,live,true)
		if not evidence.is_empty():
			evidence.merge({"target":uid,"sharedOutcome":"school_joined"})
			sim.life.emit(sim,"creature.social.school",c,"School!",evidence)

func group_goal(c:Dictionary,live:Dictionary) -> Dictionary:
	var leader:Dictionary=live.get(group_targets.get(c.uuid,""),{})
	if leader.is_empty() or leader.spec!=c.spec or float(leader.health)<55.0 or float(leader.energy)<30.0 or leader.action in ["escape","surface","retreat","combat_retreat","defend","intervene","pursuit"] or bool(leader.get("environment_risk",false)) or float(c.energy)<30.0 or float(c.satiety)<55.0:
		return {}
	var radius:float=float(organization(c.spec).get("groupRadius",0.0))
	var distance:float=c.pos.distance_squared_to(leader.pos)
	if distance<=2025.0 or distance>radius*radius:
		return {}
	return {"pos":leader.pos,"action":"follow"}

static func key(a: String, b: String) -> String:
	return a+"|"+b if a<b else b+"|"+a

func observe(a: Dictionary, b: Dictionary, kind: String, now: float, winner: String = "", committed_repair:bool=false,school_weight:float=1.0) -> void:
	if a.uuid == b.uuid:
		return
	var k := key(a.uuid,b.uuid)
	if not _relations.has(k):
		if _relations.size()>=MAX_RELATIONS:
			var oldest: String = ""
			var stamp := INF
			for id in _relations:
				if float(_relations[id].last_seen)<stamp:
					oldest = id
					stamp = float(_relations[id].last_seen)
			Graph.erase(graph_kernel,"social",_relations,oldest)
		Graph.put(graph_kernel,"social",_relations,k,{"a":a.uuid,"b":b.uuid,"familiarity":0.0,"affinity":0.0,"rivalry":0.0,"dominant":"","last_seen":now,"interactions":0,"kind":kind})
	var edge: Dictionary = _relations[k].duplicate()
	# Only a committed cooperative interaction can accelerate recovery from
	# previous conflict. Ordinary proximity/schooling keeps its original rate.
	var repair:bool=committed_repair and kind=="cooperate" and a.spec.id==b.spec.id and float(edge.rivalry)>0.0 and now>float(edge.last_seen)
	edge.last_seen = now
	edge.kind = kind
	edge.interactions += 1
	var weight:float=clampf(school_weight,0.8,1.0) if kind=="school" and is_finite(school_weight) else 1.0
	edge.familiarity = minf(100.0,float(edge.familiarity)+1.5*weight)
	if kind in ["cooperate","symbiosis","family","partner","school"]:
		edge.affinity = minf(100.0,float(edge.affinity)+2.0*weight)
		edge.rivalry = maxf(0.0,float(edge.rivalry)-(2.0 if repair else 0.5))
	elif kind in ["rival","predator"]:
		edge.affinity = maxf(-100.0,float(edge.affinity)-8.0)
		edge.rivalry = minf(100.0,float(edge.rivalry)+10.0)
	if not winner.is_empty():
		edge.dominant = winner
	Graph.put(graph_kernel,"social",_relations,k,edge)

# The caller must hold evidence of a completed reciprocal interaction.
# Keep the existing persisted edge shape and canonical graph writer.
func observe_committed_cooperation(a:Dictionary,b:Dictionary,now:float) -> void:
	if not is_finite(now) or now<0.0 or a.uuid==b.uuid or a.spec.id!=b.spec.id or float(a.health)<=0.0 or float(b.health)<=0.0:
		return
	var existing:Dictionary=_relations.get(key(a.uuid,b.uuid),{})
	if not existing.is_empty() and (now<float(existing.last_seen) or (now==float(existing.last_seen) and existing.kind=="cooperate")):
		return
	observe(a,b,"cooperate",now,"",true)

func relationship(a: Dictionary, b: Dictionary) -> Dictionary:
	var edge: Dictionary = _relations.get(key(a.uuid,b.uuid),{}).duplicate(true)
	if a.parents.has(b.uuid) or b.parents.has(a.uuid):
		edge.family = "parent_child"
	else:
		for parent in a.parents:
			if b.parents.has(parent):
				edge.family = "siblings"
				break
	if a.partner_uuid == b.uuid:
		edge.partner = true
	return edge

var decay_rows:=PackedFloat64Array()
var decay_keys: Array[String]=[]
func decay(now: float, live: Dictionary,kernel=null) -> void:
	if kernel!=null:
		decay_rows.clear()
		decay_keys.clear()
		for k in _relations:
			var edge: Dictionary=_relations[k]
			if live.has(edge.a) and live.has(edge.b) and now-float(edge.last_seen)<=300.0:
				decay_keys.append(k)
				decay_rows.append(float(edge.familiarity))
				decay_rows.append(float(edge.affinity))
				decay_rows.append(float(edge.rivalry))
		var result: PackedFloat64Array=kernel.social_decay_batch(decay_rows)
		if result.size()==decay_rows.size():
			for k in _relations.keys():
				var edge: Dictionary=_relations[k]
				if not live.has(edge.a) or not live.has(edge.b) or now-float(edge.last_seen)>300.0:
					Graph.erase(graph_kernel,"social",_relations,k)
			for i in range(decay_keys.size()):
				var edge: Dictionary=_relations[decay_keys[i]]
				Graph.put(graph_kernel,"social",edge,"familiarity",result[i*3])
				Graph.put(graph_kernel,"social",edge,"affinity",result[i*3+1])
				Graph.put(graph_kernel,"social",edge,"rivalry",result[i*3+2])
			return
	for k in _relations.keys():
		var edge: Dictionary = _relations[k]
		if not live.has(edge.a) or not live.has(edge.b) or now-float(edge.last_seen)>300.0:
			Graph.erase(graph_kernel,"social",_relations,k)
			continue
		Graph.put(graph_kernel,"social",edge,"familiarity",maxf(0.0,float(edge.familiarity)-0.2))
		Graph.put(graph_kernel,"social",edge,"affinity",move_toward(float(edge.affinity),0.0,0.1))
		Graph.put(graph_kernel,"social",edge,"rivalry",maxf(0.0,float(edge.rivalry)-0.25))
