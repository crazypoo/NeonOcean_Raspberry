extends RefCounted
## Bounded sparse relationship graph, keyed by stable UUID pairs.
const MAX_RELATIONS := 768
var relations: Dictionary = {}

func reset() -> void:
	relations.clear()

static func key(a: String, b: String) -> String:
	return a+"|"+b if a<b else b+"|"+a

func observe(a: Dictionary, b: Dictionary, kind: String, now: float, winner: String = "") -> void:
	if a.uuid == b.uuid:
		return
	var k := key(a.uuid,b.uuid)
	if not relations.has(k):
		if relations.size()>=MAX_RELATIONS:
			var oldest: String = ""
			var stamp := INF
			for id in relations:
				if float(relations[id].last_seen)<stamp:
					oldest = id
					stamp = float(relations[id].last_seen)
			relations.erase(oldest)
		relations[k] = {"a":a.uuid,"b":b.uuid,"familiarity":0.0,"affinity":0.0,"rivalry":0.0,"dominant":"","last_seen":now,"interactions":0,"kind":kind}
	var edge: Dictionary = relations[k]
	edge.last_seen = now
	edge.kind = kind
	edge.interactions += 1
	edge.familiarity = minf(100.0,float(edge.familiarity)+1.5)
	if kind in ["cooperate","symbiosis","family","partner","school"]:
		edge.affinity = minf(100.0,float(edge.affinity)+2.0)
		edge.rivalry = maxf(0.0,float(edge.rivalry)-0.5)
	elif kind in ["rival","predator"]:
		edge.affinity = maxf(-100.0,float(edge.affinity)-8.0)
		edge.rivalry = minf(100.0,float(edge.rivalry)+10.0)
	if not winner.is_empty():
		edge.dominant = winner

func relationship(a: Dictionary, b: Dictionary) -> Dictionary:
	var edge: Dictionary = relations.get(key(a.uuid,b.uuid),{}).duplicate(true)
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

func decay(now: float, live: Dictionary) -> void:
	for k in relations.keys():
		var edge: Dictionary = relations[k]
		if not live.has(edge.a) or not live.has(edge.b) or now-float(edge.last_seen)>300.0:
			relations.erase(k)
			continue
		edge.familiarity = maxf(0.0,float(edge.familiarity)-0.2)
		edge.affinity = move_toward(float(edge.affinity),0.0,0.1)
		edge.rivalry = maxf(0.0,float(edge.rivalry)-0.25)
