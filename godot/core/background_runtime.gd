extends RefCounted
## Default-on development attachment. Foreground remains the sole render/IPC owner.
## Supervisor owns every additional engine.lock until this process exits.
const Context=preload("res://core/background_context.gd")
const Budget=preload("res://core/background_budget.gd")
var budget=Budget.new()
var retired:Dictionary={}
var pressure_since:int=-1
var contexts:Dictionary={}
var session:String=""
var active:String=""
var runtime:String=""
var revision:int=-1
var last_poll:int=-1
var last_frame:int=-1
var pressure:bool=true
var disk_safe:bool=false
var admitted:Dictionary={}
var failure:Dictionary={}
var next_save_status:int=0
var last_advance:Dictionary={}
var expected_ids:PackedStringArray=[]
var bound_roots:Dictionary={}

func accept_plan(raw:Dictionary) -> bool:
	if raw.is_empty() or not raw.get("rows") is Array or raw.rows.size()>1:
		return false
	var rev:Variant=raw.get("revision")
	if not (rev is int or rev is float) or not is_finite(float(rev)) or rev!=int(rev) or rev<maxi(0,revision) or rev>=2147483647:
		return false
	var ids:PackedStringArray=[]
	var roots:Dictionary={}
	for row in raw.rows:
		if not row is Dictionary or not row.get("id") is String or row.id==active or ids.has(row.id) or not row.get("roots") is Dictionary or row.get("policy") not in ["continue","sleep"]:
			return false
		if row.id!="legacy" and (row.id.length()!=36 or row.id.contains("/") or row.id.contains("..")):
			return false
		for key in ["world","scene","ecology","ota"]:
			if not row.roots.get(key) is String or not row.roots[key].is_absolute_path():
				return false
		if bound_roots.has(row.id) and bound_roots[row.id]!=row.roots:
			return false
		ids.append(row.id)
		roots[row.id]=row.roots.duplicate(true)
	# Admission is monotonic within a single supervisor session. No lock
	# release/reuse or second background world until a full session close.
	for id in expected_ids:
		if not ids.has(id): return false
	expected_ids=ids
	bound_roots=roots
	revision=int(rev)
	return true

func start(folder:String) -> void:
	session=OS.get_environment("NEONOCEAN_BACKGROUND_SESSION") if OS.get_environment("NEONOCEAN_BACKGROUND_EXPERIMENT")!="0" else ""
	active=OS.get_environment("NEONOCEAN_WORLD_ID")
	runtime=folder
	expected_ids=OS.get_environment("NEONOCEAN_BACKGROUND_IDS").split(",",false)

func plan() -> Dictionary:
	if session.is_empty() or runtime.is_empty():
		return {}
	var path:=runtime.path_join("background-plan.json")
	var age:=Time.get_unix_time_from_system()-float(FileAccess.get_modified_time(path))
	if age<0 or age>8:
		return {}
	var file:=FileAccess.open(path,FileAccess.READ)
	if file==null or file.get_length()>16384:
		return {}
	var raw:Variant=JSON.parse_string(file.get_as_text())
	if not raw is Dictionary or raw.get("version")!=1 or raw.get("session")!=session or raw.get("active")!=active or not raw.get("rows") is Array or raw.rows.size()>1:
		return {}
	return raw

func update_plan(eligible:bool,io_idle:bool) -> void:
	var raw:=plan()
	pressure=raw.is_empty() or raw.get("pressure",true)!=false
	disk_safe=false
	if raw.is_empty():
		return
	if not accept_plan(raw):
		pressure=true
		return
	disk_safe=raw.get("diskSafe",false)==true
	for row in raw.rows:
		if not row is Dictionary or not row.get("id") is String or row.id==active or not expected_ids.has(row.id) or not row.get("roots") is Dictionary:
			continue
		var id:String=row.id
		var policy:String=str(row.get("policy","sleep"))
		admitted[id]=policy
		if policy=="sleep":
			if contexts.has(id):
				contexts[id].request_retirement()
			continue
		if not contexts.has(id) and not failure.has(id) and not pressure and eligible and contexts.is_empty():
			var c=Context.new()
			if c.open(id,0,row.roots,true):
				if retired.has(id):
					c.completed=int(retired[id].get("completedTicks",0))
					c.cpu_us=int(retired[id].get("cpuUs",0))
					c.paused_seconds=float(retired[id].get("pausedSeconds",0.0))
					retired.erase(id)
				contexts[id]=c
			else:
				failure[id]="snapshot_unavailable"
		elif contexts.has(id) and contexts[id].status=="sleeping" and not pressure:
			contexts[id].status="ready"

func tick(now:int,eligible:bool,remaining_us:int,io_idle:bool=true,ceiling_us:int=12000) -> void:
	if session.is_empty():
		return
	var seconds:=0.0 if last_frame<0 else maxf(0.0,float(now-last_frame)/1000000.0)
	last_frame=now
	if last_poll<0 or now-last_poll>=1000000:
		last_poll=now
		update_plan(eligible and io_idle and remaining_us>=4000,io_idle)
	for id in retired:
		retired[id]["pausedSeconds"]=float(retired[id].get("pausedSeconds",0.0))+seconds
	budget.refill(now,eligible and not pressure)
	if pressure:
		if pressure_since<0: pressure_since=now
	else:
		pressure_since=-1
	# Retire without blocking on SQLite, including when pressure prevents ticks.
	if pressure_since>=0 and now-pressure_since>=10000000:
		for c in contexts.values():
			c.request_retirement(now)
	for id in contexts.keys():
		var c=contexts[id]
		if c.status=="unavailable":
			if c.retire_failed():
				failure[id]=c.reason
				retired[id]=c.summary()
				contexts.erase(id)
				last_advance.erase(id)
			continue
		if c.retirement_pending:
			c.accrue(seconds,false)
			var retirement_start:=Time.get_ticks_usec()
			# Do not consume a permit while an existing detached write is running.
			var capture:bool=false
			if c.store.worker==null and c.retirement_head==0:
				capture=budget.permit_retirement_capture(now,remaining_us,io_idle,disk_safe,maxi(0,now-c.retirement_started_us))
			if c.poll_retirement(capture):
				retired[id]=c.summary()
				contexts.erase(id)
				last_advance.erase(id)
			budget.charge_maintenance(int(Time.get_ticks_usec()-retirement_start))
			continue
		var run:bool=eligible and not pressure and admitted.get(id)=="continue"
		# Never charge an empty tick or consume the rare probe before debt is due.
		var can_tick:bool=run and c.debt+seconds+0.00000001>=c.sim.STEP and (budget.permits(remaining_us) or budget.permit_probe(now,remaining_us,ceiling_us))
		if c.status in ["ready","limited"]:
			c.status="ready" if run else "limited"
			c.reason="" if run else "device_budget"
		c.accrue(seconds,run)
		if can_tick and c.status=="ready":
			var started:=Time.get_ticks_usec()
			if c.advance_one():
				last_advance[id]=now
			var cost:=int(Time.get_ticks_usec()-started)
			budget.charge(cost,remaining_us)
			remaining_us-=cost
		# Wall-time maintenance accrues even when a full ecological tick cannot run.
		# Reap a completed worker independently; do not start IO under pressure.
		var maintenance_start:=Time.get_ticks_usec()
		c.maintain(seconds,run and io_idle and remaining_us>=1000)
		budget.charge_maintenance(int(Time.get_ticks_usec()-maintenance_start))
	if now>=next_save_status:
		next_save_status=now+2000000
		publish()

func publish() -> void:
	if session.is_empty():
		return
	var rows:Array=[]
	for id in admitted:
		if contexts.has(id):
			var c=contexts[id]
			var row:Dictionary=c.summary()
			var recent:bool=Time.get_ticks_usec()-int(last_advance.get(id,-10000000))<=3000000
			row.state="background" if c.status=="ready" and recent else "limited" if c.status=="ready" else c.status
			if row.state=="limited" and row.reason in ["","saving"]:
				row.reason="device_budget"
			rows.append(row)
		else:
			var row:Dictionary=retired.get(id,{}).duplicate(true)
			row.merge({"id":id,"state":"unavailable" if failure.has(id) else "sleeping" if admitted[id]=="sleep" else "limited","reason":failure.get(id,"" if admitted[id]=="sleep" else "device_budget")},true)
			rows.append(row)
	var path:=runtime.path_join("background-health.tmp")
	var file:=FileAccess.open(path,FileAccess.WRITE)
	if file!=null:
		file.store_string(JSON.stringify({"version":1,"session":session,"active":active,"revision":revision,"budget":{"measuredUs":budget.measured_us,"estimatedTickUs":budget.estimate_us,"overruns":budget.overrun_count,"maintenanceUs":budget.maintenance_us,"forcedRetirementCaptures":budget.forced_retirement_captures},"rows":rows}))
		file.close()
		DirAccess.rename_absolute(path,runtime.path_join("background-health.json"))

# Called only while the owner thread is frozen and both SQLite heads committed.
func exchange(target:String,source_context,source_roots:Dictionary) -> bool:
	if not contexts.has(target) or contexts.size()!=1 or not failure.is_empty() or source_context.world_id!=active or source_context.store.worker!=null:
		return false
	var old:String=active
	contexts.clear()
	contexts[old]=source_context
	active=target
	expected_ids=PackedStringArray([old])
	bound_roots={old:source_roots.duplicate(true)}
	admitted={old:"sleep"}
	retired.clear()
	last_advance.clear()
	last_frame=-1
	last_poll=-1
	pressure=true
	disk_safe=false
	return true

func close() -> bool:
	if session.is_empty():
		return true
	# The supervisor may have admitted a new untouched world just before stop.
	# Never open it during close; include it in the exact receipt instead.
	var final_plan:=plan()
	if not final_plan.is_empty() and not accept_plan(final_plan):
		return false
	var ok:=true
	var rows:Array=[]
	for id in expected_ids:
		if contexts.has(id):
			var c=contexts[id]
			var saved:bool=c.flush()
			ok=saved and ok
			rows.append({"id":id,"state":"saved" if saved else "failed","completedTicks":c.completed,"savedAt":c.store.last_saved,"snapshotId":c.store.fenced_head})
		elif failure.has(id):
			ok=false
			rows.append({"id":id,"state":"failed"})
		elif retired.has(id):
			var row:Dictionary=retired[id]
			rows.append({"id":id,"state":"saved","completedTicks":int(row.get("completedTicks",0)),"savedAt":row.get("savedAt",0.0),"snapshotId":int(row.get("snapshotId",0))})
		else:
			rows.append({"id":id,"state":"untouched"})
	var path:=runtime.path_join("background-close.tmp")
	var file:=FileAccess.open(path,FileAccess.WRITE)
	if file==null:
		return false
	file.store_string(JSON.stringify({"version":1,"session":session,"active":active,"ok":ok,"rows":rows}))
	file.close()
	return DirAccess.rename_absolute(path,runtime.path_join("background-close.json"))==OK and ok
