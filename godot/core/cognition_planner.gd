extends RefCounted
## Authored symbolic intentions only; no resource writes and no fabricated observations.
const MAX_NODES:int=12
const MAX_ACTIONS:int=8
# Cooperative wall-clock fence in addition to deterministic node/action caps.
# This is a soft scheduling bound, not a preemptive real-time guarantee.
const DEFAULT_BUDGET_USEC:int=2000

static func now_usec(clock:Callable) -> int:
	return int(clock.call()) if clock.is_valid() else Time.get_ticks_usec()

static func search(start:int,goal:int,actions:Array[Dictionary],limit:int=MAX_NODES,budget_usec:int=DEFAULT_BUDGET_USEC,clock:Callable=Callable()) -> Dictionary:
	if budget_usec<=0 or budget_usec>DEFAULT_BUDGET_USEC:
		return {}
	var started:int=now_usec(clock)
	if start<0 or start>255 or goal<=0 or goal>255 or actions.size()>MAX_ACTIONS or limit<=0 or limit>MAX_NODES:
		return {}
	for action in actions:
		if now_usec(clock)-started>=budget_usec:
			return {}
		if not action.get("name") is String or str(action.name).is_empty():
			return {}
		for key in ["requires","forbids","adds","removes"]:
			var value:Variant=action.get(key)
			if not value is int or int(value)<0 or int(value)>255:
				return {}
		var cost:Variant=action.get("cost")
		if not (cost is int or cost is float) or not is_finite(float(cost)) or float(cost)<0.0:
			return {}
	var opening:Array[String]=[]
	var frontier:Array[Dictionary]=[{"state":start,"cost":0.0,"steps":opening}]
	var best:Dictionary={}
	best[start]=0.0
	var expanded:int=0
	while not frontier.is_empty() and expanded<limit:
		if now_usec(clock)-started>=budget_usec:
			return {}
		var index:int=0
		for i in range(1,frontier.size()):
			if float(frontier[i].cost)<float(frontier[index].cost):
				index=i
		var node:Dictionary=frontier[index]
		frontier.remove_at(index)
		var state:int=int(node.state)
		if float(node.cost)>float(best[state]):
			continue
		expanded+=1
		if (state & goal)==goal:
			if now_usec(clock)-started>=budget_usec:
				return {}
			return {"steps":node.steps.duplicate(),"cost":node.cost,"expanded":expanded}
		for action in actions:
			if now_usec(clock)-started>=budget_usec:
				return {}
			if (state & int(action.requires))!=int(action.requires) or (state & int(action.forbids))!=0:
				continue
			var next_state:int=(state & ~int(action.removes)) | int(action.adds)
			var total:float=float(node.cost)+float(action.cost)
			if not is_finite(total) or total>=float(best.get(next_state,INF)):
				continue
			if not best.has(next_state) and best.size()>=limit:
				continue
			var steps:Array=node.steps.duplicate()
			steps.append(str(action.name))
			best[next_state]=total
			frontier.append({"state":next_state,"cost":total,"steps":steps})
	return {}

static func inspect_plan(distance:float,limit:int=MAX_NODES,budget_usec:int=DEFAULT_BUDGET_USEC,clock:Callable=Callable()) -> Dictionary:
	if not is_finite(distance) or distance<0.0:
		return {}
	var actions:Array[Dictionary]=[
		{"name":"approach","requires":3,"forbids":0,"adds":4,"removes":0,"cost":distance/36.0},
		{"name":"inspect","requires":5,"forbids":0,"adds":8,"removes":0,"cost":0.1}]
	return search(3,8,actions,limit,budget_usec,clock)
