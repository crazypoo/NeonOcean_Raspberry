extends SceneTree
## One isolated background context during an explicitly fenced owner wait.
## Parent holds the selected engine.lock; no renderer, IPC or network service.
const Context=preload("res://core/background_context.gd")
func _initialize() -> void:
	var file=FileAccess.open(OS.get_environment("NEONOCEAN_PENDING_BACKGROUND_PLAN"),FileAccess.READ)
	if file==null or file.get_length()>8192:
		quit(1)
		return
	var plan=JSON.parse_string(file.get_as_text())
	file.close()
	if not plan is Dictionary or not plan.get("roots") is Dictionary or not plan.get("id") is String or not plan.get("seconds") is float or not plan.get("head") is float:
		quit(1)
		return
	var seconds:int=int(plan.seconds)
	if seconds<1 or seconds>15 or seconds!=plan.seconds or int(plan.head)<=0:
		quit(1)
		return
	var context=Context.new()
	if not context.open(plan.id,0,plan.roots,true) or context.store.fenced_head!=int(plan.head):
		quit(1)
		return
	var end:int=Time.get_ticks_msec()+seconds*1000
	while Time.get_ticks_msec()<end:
		var started:int=Time.get_ticks_msec()
		context.accrue(context.sim.STEP,true)
		if not context.advance_one():
			quit(1)
			return
		OS.delay_msec(maxi(1,34-(Time.get_ticks_msec()-started)))
	if not context.flush() or context.store.fenced_head<=int(plan.head):
		quit(1)
		return
	print("SHARED_PENDING_BACKGROUND="+JSON.stringify({"id":plan.id,"head":context.store.fenced_head,"ticks":context.completed}))
	quit(0)
