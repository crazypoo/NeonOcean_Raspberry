extends RefCounted
## Single owner, fixed 30Hz scientific ticks. Budget limits execution, not dt.
const Sim=preload("res://core/ocean_simulation.gd")
const MAX_CONTEXTS=3
var contexts:Dictionary={}
var foreground:String=""
var cursor:int=0
var last_us:int=-1
var cpu_budget_us:int=4000
var max_background_ticks:int=2
var total_cpu_us:int=0

func register(context) -> bool:
	if context.world_id.is_empty() or contexts.has(context.world_id) or contexts.size()>=MAX_CONTEXTS or context.status!="ready":
		return false
	contexts[context.world_id]=context
	if foreground.is_empty():
		foreground=context.world_id
		context.role="foreground"
		context.sim.configure_background_steering(0)
	else:
		context.role="background"
	return true

func select(id:String) -> bool:
	if not contexts.has(id) or contexts[id].status!="ready":
		return false
	if id==foreground:
		return true
	var previous=contexts[foreground]
	if not previous.flush() or not contexts[id].flush():
		return false
	previous.role="background"
	contexts[id].role="foreground"
	contexts[id].sim.configure_background_steering(0)
	if OS.get_environment("NEONOCEAN_BACKGROUND_STEERING_EXPERIMENT")!="0":
		previous.sim.configure_background_steering(4)
	foreground=id
	return true

func sleep_world(id:String) -> bool:
	if id==foreground or not contexts.has(id) or contexts[id].status not in ["ready","limited"]:
		return false
	if not contexts[id].flush():
		return false
	contexts[id].status="sleeping"
	return true

func resume_world(id:String) -> bool:
	if not contexts.has(id) or contexts[id].status!="sleeping":
		return false
	contexts[id].status="ready"
	return true

func release(id:String) -> bool:
	if id==foreground or not contexts.has(id) or not contexts[id].flush():
		return false
	contexts.erase(id)
	return true

func step(now_us:int,pressure:bool=false) -> void:
	if last_us<0:
		last_us=now_us
		return
	if now_us<last_us:
		return
	var seconds:=float(now_us-last_us)/1000000.0
	last_us=now_us
	for id in contexts:
		var c=contexts[id]
		if id!=foreground and c.status in ["ready","limited"]:
			c.status="limited" if pressure else "ready"
			c.reason="device_budget" if pressure else ""
		c.accrue(seconds,id==foreground or not pressure)
	var started:=Time.get_ticks_usec()
	if contexts.has(foreground):
		contexts[foreground].advance_one()
	var ids:=contexts.keys()
	if not pressure and ids.size()>1:
		var visited:=0
		var ran:=0
		while visited<ids.size() and ran<max_background_ticks and Time.get_ticks_usec()-started<cpu_budget_us:
			var id:String=ids[cursor%ids.size()]
			cursor=(cursor+1)%ids.size()
			visited+=1
			if id!=foreground and contexts[id].advance_one():
				ran+=1
	total_cpu_us+=Time.get_ticks_usec()-started

func flush_all() -> bool:
	var ok:=true
	for c in contexts.values():
		ok=c.flush() and ok
	return ok
