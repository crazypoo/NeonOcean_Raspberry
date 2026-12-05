extends RefCounted
const Snapshot=preload("res://core/world_snapshot.gd")
const Graph=preload("res://core/world_graph.gd")
var root: String=""
var enabled:=false
var timer:=0.0
var sim
var scenes
var last_saved: float=0.0
var restored:=false
var recovered:=false
var offline_steps:=0
var failed:=false
var python: String="python3"
var repo: String=""
var worker: Thread
var queued:=false
var save_errors:=0
var last_duration_ms:=0
var last_capture_ms:=0.0
var last_json_write_ms:=0.0
var last_store_invoke_ms:=0.0
var last_cognition_bytes:int=0
var last_cognition_records:int=0
var last_cognition_encode_ms:float=0.0
var durable_journal:Dictionary={}
var pending_journal:Dictionary={}
var fenced_head:int=0
var strict_head:bool=false
var shared_v2_revision:int=0
var shared_v2_error:String=""
func start(simulation,scene_engine,world_root:Variant=null,allow_offline:bool=true,introduce_legacy:bool=true,require_head:bool=false) -> bool:
	sim=simulation
	scenes=scene_engine
	sim.life.observe_wall_time=false
	sim.life.observe_event_times.clear()
	strict_head=require_head or (world_root==null and OS.get_environment("NEONOCEAN_SHARED_INDEPENDENT_RELEASE")=="1")
	root=OS.get_environment("NEONOCEAN_WORLD_ROOT") if world_root==null else str(world_root)
	if root.is_empty():
		return true
	root=ProjectSettings.globalize_path(root)
	repo=ProjectSettings.globalize_path("res://").path_join("..").simplify_path()
	if OS.has_environment("NEONOCEAN_PYTHON"):
		python=OS.get_environment("NEONOCEAN_PYTHON")
	if DirAccess.make_dir_recursive_absolute(root)!=OK:
		return false
	enabled=true
	var raw:=read_candidate()
	if raw.has("error"):
		failed=true
		return false
	if raw.is_empty():
		# A strict continuation must never initialize an empty world.
		if strict_head:
			failed=true
			shared_v2_error="strict_head_missing"
			return false
		sim.life.observe_wall_time=true
		return true
	var head:int=int(raw.get("headSnapshotId",raw.get("snapshotId",0)))
	var opening_diagnostic:Dictionary={}
	var candidate=Snapshot.prepare(sim,raw.data,false,opening_diagnostic)
	if strict_head and (candidate==null or int(raw.get("snapshotId",0))!=head):
		shared_v2_error="strict_opening_restore "+str(opening_diagnostic.get("reason","head_mismatch"))
		failed=true
		return false
	for attempt in range(2):
		if candidate!=null:
			break
		var previous:int=int(raw.get("snapshotId",0))
		raw=read_candidate(previous)
		if raw.is_empty() or raw.has("error") or int(raw.get("headSnapshotId",0))!=head or int(raw.get("snapshotId",0))>=previous:
			failed=true
			return false
		candidate=Snapshot.prepare(sim,raw.data)
	if candidate==null:
		failed=true
		return false
	if int(raw.get("snapshotId",0))!=head:
		# Never publish an older snapshot during an OTA trial or before
		# the SQLite recovery branch has been durably committed.
		var source:int=int(raw.snapshotId)
		var file_path:=root.path_join("renderer-recovery-result.json")
		if not invoke("promote-renderer",file_path,["--head",str(head),"--snapshot",str(source)]):
			push_warning("NeonOcean renderer recovery blocked: head="+str(head)+" snapshot="+str(source))
			failed=true
			return false
		var promoted:Variant=JSON.parse_string(FileAccess.get_file_as_string(file_path))
		DirAccess.remove_absolute(file_path)
		if not promoted is Dictionary or int(promoted.get("snapshotId",0))<=head or not promoted.get("data") is Dictionary:
			failed=true
			return false
		raw=promoted
		var diagnostic:Dictionary={}
		candidate=Snapshot.prepare(sim,raw.data,false,diagnostic)
		if candidate==null:
			shared_v2_error="candidate_invalid "+str(diagnostic.get("reason","unknown"))
			failed=true
			return false
	Snapshot.adopt(sim,candidate)
	if strict_head and (not sim.world_ready or sim.lifecycle_fault or not sim.graph_consistent()):
		failed=true
		shared_v2_error="strict_head_adoption_failed"
		return false
	sim.life.observe_wall_time=false
	sim.life.observe_event_times.clear()
	fenced_head=int(raw.snapshotId) if strict_head else 0
	prune_archived(raw.data.get("archiveCandidates",[]) if raw.data.has("archiveEpoch") else [])
	if introduce_legacy:
		sim.introduce_combat_species()
	restored=true
	recovered=bool(raw.recovered)
	last_saved=float(raw.savedAt)
	# Preserve saved configuration when the same persisted scene is selected.
	scenes.last_key=str(raw.data.scene.get("key",""))
	scenes.refresh()
	scenes.poll_mode(true)
	scenes.poll_lifetime()
	offline_steps=Snapshot.compensate(sim,Time.get_unix_time_from_system()-last_saved,allow_offline and OS.get_environment("NEONOCEAN_OFFLINE_LIFE")=="1" and not OS.has_environment("NEONOCEAN_WORLD_MASTER"))
	sim.life.observe_wall_time=true
	return true
func read_candidate(before:int=0) -> Dictionary:
	var file_path:=root.path_join("load.json")
	DirAccess.remove_absolute(file_path)
	var args:Array=[]
	if before>0:
		args=["--before",str(before)]
	if not invoke("load",file_path,args):
		return {"error":"load_failed"}
	var raw:Variant=JSON.parse_string(FileAccess.get_file_as_string(file_path))
	DirAccess.remove_absolute(file_path)
	if not raw is Dictionary or (not raw.is_empty() and (not raw.get("data") is Dictionary or int(raw.get("snapshotId",0))<=0)):
		return {"error":"invalid_load"}
	return raw

func invoke(op: String,file_path: String,extra:Array=[]) -> bool:
	var output: Array=[]
	var args:PackedStringArray=["-c","import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('services.world_store',run_name='__main__')",repo,"--root",root,op,file_path]
	for value in extra:
		args.append(str(value))
	var status:=OS.execute(python,args,output,true)
	if status!=0:
		push_warning("NeonOcean world store "+op+" failed")
		return false
	return true
# Snapshot capture is main-thread only; immutable detached data goes to one worker.
func timed_capture(simulation) -> Dictionary:
	var started:=Time.get_ticks_usec()
	if not simulation.graph_consistent():
		return {}
	var result:=Snapshot.capture(simulation,scenes)
	last_capture_ms=float(Time.get_ticks_usec()-started)/1000.0
	return result

# Read at the same idle fence as capture. Advance only after SQLite success.
# The disk format remains full snapshots, not a competing delta-only store.
func capture_journal() -> Dictionary:
	var same:bool=durable_journal.get("session")==sim.journal_session
	var vector:=PackedInt64Array(durable_journal.get("cursor",[-1,-1,-1])) if same else PackedInt64Array([-1,-1,-1])
	var full:Dictionary=sim.native_world_delta(vector,14)
	if not full.is_empty():
		return {"session":sim.journal_session,"revision":full.cursor[0],"cursor":Array(full.cursor),"fields":Array(full.fields),"changedResidents":full.vitals.changed.size(),"removedResidents":full.vitals.removed.size(),"changedAges":full.ages.ids.size()}
	var cursor:int=int(durable_journal.get("revision",-1)) if same else -1
	var delta:PackedInt64Array=sim.native_world_changes(cursor)
	if delta.size()<6:
		return {}
	return {"session":sim.journal_session,"revision":delta[0],"fields":Array(delta.slice(1))}

func write_snapshot(data: Dictionary,initial: bool=false) -> Dictionary:
	var started:=Time.get_ticks_msec()
	# Opt-in diagnostic only: measure the detached cognition wire envelope.
	# No second persistence owner, no extra IO, no live simulation reads.
	var cognition_bytes:int=0
	var cognition_records:int=0
	var cognition_encode_ms:float=0.0
	if OS.get_environment("NEONOCEAN_COGNITION_IO_AUDIT")=="1":
		var audit_started:int=Time.get_ticks_usec()
		var section:Dictionary=data.get("cognition",{})
		cognition_bytes=JSON.stringify(section,"",true,true).to_utf8_buffer().size()
		for records in section.get("rows",{}).values():
			cognition_records+=records.size()
		cognition_encode_ms=float(Time.get_ticks_usec()-audit_started)/1000.0
	var write_started:=Time.get_ticks_usec()
	var file_path:=root.path_join("pending.json")
	var file:=FileAccess.open(file_path,FileAccess.WRITE)
	if file==null:
		return {"ok":false,"ms":Time.get_ticks_msec()-started}
	file.store_string(JSON.stringify(data,"",true,true))
	file.close()
	var json_written:=Time.get_ticks_usec()
	var receipt_path:=root.path_join("pending-receipt.json")
	var base:=fenced_head
	var args:Array=[]
	if strict_head:
		DirAccess.remove_absolute(receipt_path)
		if base<=0 or initial:
			DirAccess.remove_absolute(file_path)
			return {"ok":false,"ms":Time.get_ticks_msec()-started}
		args=["--expected-head",str(base),"--receipt",receipt_path]
	var ok:=invoke("initialize" if initial else "save",file_path,args)
	var snapshot_id:=0
	if strict_head and ok:
		var receipt:Variant=JSON.parse_string(FileAccess.get_file_as_string(receipt_path))
		if not receipt is Dictionary or receipt.get("version")!=1 or receipt.get("base")!=base or not (receipt.get("snapshotId") is float or receipt.get("snapshotId") is int) or receipt.snapshotId!=int(receipt.snapshotId) or int(receipt.snapshotId)<=base:
			ok=false
		else:
			snapshot_id=int(receipt.snapshotId)
		DirAccess.remove_absolute(receipt_path)
	var invoked:=Time.get_ticks_usec()
	DirAccess.remove_absolute(file_path)
	return {"ok":ok,"snapshotId":snapshot_id,"ms":Time.get_ticks_msec()-started,"jsonWriteMs":float(json_written-write_started)/1000.0,"cognitionBytes":cognition_bytes,"cognitionRecords":cognition_records,"cognitionEncodeMs":cognition_encode_ms,"storeInvokeMs":float(invoked-json_written)/1000.0,"at":Time.get_unix_time_from_system(),"archived":data.get("archiveCandidates",[]) if ok else []}

func prune_archived(ids: Array) -> void:
	# Snapshot worker only returns candidates after successful SQLite COMMIT.
	for uid in ids:
		var row: Dictionary=sim.life.lineage.get(uid,{})
		if not row.is_empty() and (row.get("death_at")!=null or row.get("removed_at")!=null):
			Graph.erase(sim.life.graph_kernel,"lineage",sim.life.lineage,uid)

func reap(block: bool=false) -> void:
	if worker==null or (not block and worker.is_alive()):
		return
	var result: Dictionary=worker.wait_to_finish()
	worker=null
	last_duration_ms=int(result.ms)
	last_json_write_ms=float(result.get("jsonWriteMs",0.0))
	last_store_invoke_ms=float(result.get("storeInvokeMs",0.0))
	last_cognition_bytes=int(result.get("cognitionBytes",0))
	last_cognition_records=int(result.get("cognitionRecords",0))
	last_cognition_encode_ms=float(result.get("cognitionEncodeMs",0.0))
	if result.ok:
		if strict_head: fenced_head=int(result.snapshotId)
		durable_journal=pending_journal
		last_saved=float(result.at)
		prune_archived(result.get("archived",[]))
	else:
		save_errors+=1
		if strict_head: failed=true
	pending_journal={}

func save() -> bool:
	if not enabled or failed or not sim.world_ready:
		return false
	reap()
	if failed: return false
	if worker!=null:
		queued=true
		return true
	queued=false
	var data:=timed_capture(sim)
	if data.is_empty():
		save_errors+=1
		return false
	pending_journal=capture_journal()
	if not pending_journal.is_empty():
		data["commitJournal"]=pending_journal.duplicate(true)
	worker=Thread.new()
	if worker.start(write_snapshot.bind(data))!=OK:
		worker=null
		pending_journal={}
		save_errors+=1
		return false
	return true

func flush() -> bool:
	if not enabled or failed:
		return not enabled
	if not sim.world_ready:
		if strict_head:
			failed=true
			shared_v2_error="strict_head_not_ready"
			return false
		return true
	reap(true)
	if failed: return false
	queued=false
	var data:=timed_capture(sim)
	if data.is_empty():
		save_errors+=1
		return false
	var journal:=capture_journal()
	if not journal.is_empty():
		data["commitJournal"]=journal.duplicate(true)
	var result:=write_snapshot(data)
	last_duration_ms=int(result.ms)
	last_json_write_ms=float(result.get("jsonWriteMs",0.0))
	last_store_invoke_ms=float(result.get("storeInvokeMs",0.0))
	last_cognition_bytes=int(result.get("cognitionBytes",0))
	last_cognition_records=int(result.get("cognitionRecords",0))
	last_cognition_encode_ms=float(result.get("cognitionEncodeMs",0.0))
	if result.ok:
		if strict_head: fenced_head=int(result.snapshotId)
		durable_journal=journal
		last_saved=float(result.at)
		prune_archived(result.get("archived",[]))
	else:
		save_errors+=1
		if strict_head: failed=true
	return bool(result.ok)

# Population command is executed on a detached candidate. The existing SQLite
# transaction commits the new world and receipt together, before live publication.
func mutate_population(raw:Dictionary) -> Dictionary:
	if not enabled or failed or not sim.world_ready:
		return {"ok":false,"error":"persistence_disabled"}
	reap(true)
	queued=false
	var opening:=timed_capture(sim)
	if opening.is_empty():
		return {"ok":false,"error":"native_graph_diverged"}
	var candidate=Snapshot.prepare(sim,opening,true)
	if candidate==null:
		return {"ok":false,"error":"candidate_invalid"}
	var already_seen:bool=candidate.population_receipts.has(str(raw.get("request","")))
	var reply:Dictionary
	if raw.op=="population_expand":
		reply=candidate.population_expand_candidate(raw)
	elif raw.op=="population_policy":
		reply=candidate.population_set_policy(raw)
	else:
		reply=candidate.population_mutate(raw)
	if not reply.get("ok",false) or already_seen:
		return reply
	var data:=timed_capture(candidate)
	if data.is_empty():
		return {"ok":false,"error":"native_graph_diverged"}
	var result:=write_snapshot(data)
	last_duration_ms=int(result.ms)
	last_json_write_ms=float(result.get("jsonWriteMs",0.0))
	last_store_invoke_ms=float(result.get("storeInvokeMs",0.0))
	last_cognition_bytes=int(result.get("cognitionBytes",0))
	last_cognition_records=int(result.get("cognitionRecords",0))
	last_cognition_encode_ms=float(result.get("cognitionEncodeMs",0.0))
	if not result.ok:
		# A subprocess failure can follow COMMIT; never publish a candidate or
		# overwrite the possibly committed snapshot. Restart and query receipt.
		save_errors+=1
		failed=true
		sim.world_ready=false
		return {"ok":false,"error":"save_uncertain"}
	Snapshot.adopt(sim,candidate)
	if strict_head: fenced_head=int(result.snapshotId)
	durable_journal={}
	last_saved=float(result.at)
	prune_archived(result.get("archived",[]))
	if raw.op in ["population_add","population_expand"]:
		for creature in sim.creatures:
			if reply.affected.has(creature.uuid):
				sim.ocean_event.emit({"type":"creature.life.arrival","uuid":creature.uuid,"position":creature.pos,"text":str(creature.spec.get("displayName",""))})
	return reply

# Only the foreground engine's idle frame boundary can publish this
# explicitly enabled V2 candidate. The worker is drained before capture.
# The private owner mailbox is not a BLE/phone/peer command endpoint.
func shared_v2_frame() -> bool:
	shared_v2_error="disabled_or_not_ready"
	if not enabled or failed or not strict_head or not sim.world_ready or OS.get_environment("NEONOCEAN_SHARED_V2_FRAME")!="1" or ((OS.get_environment("NEONOCEAN_MANAGED_RELEASE")=="1" or OS.has_environment("NEONOCEAN_RELEASE_ROOT")) and OS.get_environment("NEONOCEAN_SHARED_STABLE_RUNTIME")!="1"):
		return false
	var runtime:=OS.get_environment("NEONOCEAN_RUNTIME_DIR")
	var config:=OS.get_environment("NEONOCEAN_SHARED_V2_FRAME_CONFIG")
	if runtime.is_empty() or config.is_empty():
		return false
	var request:=runtime.path_join("v2-frame-request.json")
	if not FileAccess.file_exists(request):
		return false
	var result_path:=runtime.path_join("v2-frame-result.json")
	var plan_path:=runtime.path_join("v2-frame-plan.json")
	DirAccess.remove_absolute(result_path)
	DirAccess.remove_absolute(plan_path)
	shared_v2_error="flush"
	if not flush():
		return false
	var base:=fenced_head
	shared_v2_error="plan_invoke"
	if not invoke_v2_frame("plan",runtime,config,base):
		# No transaction has been committed by plan.
		DirAccess.remove_absolute(request)
		return false
	shared_v2_error="plan_rejected"
	if FileAccess.file_exists(result_path):
		# A rejected plan has no ecological side effect.
		DirAccess.remove_absolute(request)
		return false
	shared_v2_error="plan_schema"
	var raw:Variant=JSON.parse_string(FileAccess.get_file_as_string(plan_path))
	if not raw is Dictionary or raw.get("version")!=2 or int(raw.get("base",0))!=base or not raw.has("data"):
		DirAccess.remove_absolute(request)
		DirAccess.remove_absolute(plan_path)
		return false
	var candidate=null
	var changed:bool=raw.data!=null
	# Evidence-only commits advance the journal, not the live ecology.
	var journal_only:bool=changed and raw.get("event") is Dictionary and raw.event.get("kind") in ["cooperative_plan","cooperative_counter_confirmation"]
	if changed and not journal_only:
		if not raw.data is Dictionary:
			DirAccess.remove_absolute(request)
			DirAccess.remove_absolute(plan_path)
			return false
		# Do not preserve old per-resident hunt caches across transfer.
		var diagnostic:Dictionary={}
		candidate=Snapshot.prepare(sim,raw.data,false,diagnostic)
		if candidate==null:
			shared_v2_error="candidate_invalid "+str(diagnostic.get("reason","unknown"))
			DirAccess.remove_absolute(request)
			DirAccess.remove_absolute(plan_path)
			return false
		# The detached candidate crosses two JSON parsers. Permit only a
		# sub-nanosecond representation error, never a real clock rollback.
		# Check before commit; retain the live monotonic clock at adoption.
		if not is_finite(candidate.elapsed) or absf(candidate.elapsed-sim.elapsed)>0.000000001:
			shared_v2_error="candidate_clock_mismatch live="+str(sim.elapsed)+" candidate="+str(candidate.elapsed)
			DirAccess.remove_absolute(request)
			DirAccess.remove_absolute(plan_path)
			return false
		candidate.elapsed=maxf(candidate.elapsed,sim.elapsed)
	var native_closing:Dictionary={}
	# Verify the exact signed counter candidate using the authoritative
	# live Native opening state. Staging is isolated until SQLite commits.
	if changed and raw.get("event") is Dictionary and raw.event.get("kind")=="contact_attempt":
		var attempt:Dictionary=raw.event.attempt.body
		var offer:Dictionary=attempt.offer.body
		if offer.get("version")==7:
			shared_v2_error="source_native_stage"
			var payment:Variant=attempt.get("sourceVital")
			if not payment is Dictionary or sim.graph_kernel==null or sim.vitals_kernel!=sim.graph_kernel or not sim.graph_kernel.has_method("shared_source_stage"):
				DirAccess.remove_absolute(request)
				DirAccess.remove_absolute(plan_path)
				return false
			var paid:float=sim.graph_kernel.shared_source_stage(str(offer.actor),float(payment.health),float(payment.before))
			if paid<0.0 or absf(paid-float(payment.after))>0.000000001:
				DirAccess.remove_absolute(request)
				DirAccess.remove_absolute(plan_path)
				return false
			native_closing={"subject":str(offer.actor),"field":1,"value":paid}
	if changed and raw.get("event") is Dictionary and raw.event.has("counterReceipt"):
		var proof:Dictionary=raw.event.counterReceipt.body
		if proof.status=="applied":
			shared_v2_error="counter_native_stage"
			if sim.graph_kernel==null or sim.vitals_kernel!=sim.graph_kernel or not sim.graph_kernel.has_method("shared_counter_stage"):
				DirAccess.remove_absolute(request)
				DirAccess.remove_absolute(plan_path)
				return false
			var closing:float=sim.graph_kernel.shared_counter_stage(str(proof.subject),float(proof.before),int(proof.units))
			if closing<0.0 or absf(closing-float(proof.after))>0.000000001:
				DirAccess.remove_absolute(request)
				DirAccess.remove_absolute(plan_path)
				return false
			native_closing={"subject":str(proof.subject),"field":0,"value":closing}
	# The detached restore must preserve the actual Native result, not just
	# the Python candidate. Refuse before durable commit on any mismatch.
	if not native_closing.is_empty():
		shared_v2_error="native_candidate_projection"
		var matched:bool=false
		var field_name:String="health" if native_closing.field==0 else "energy"
		for row in candidate.creatures:
			if str(row.uuid)==native_closing.subject:
				matched=absf(float(row[field_name])-float(native_closing.value))<=0.000000001
				break
		if not matched or not sim.graph_kernel.has_method("shared_vital_matches"):
			DirAccess.remove_absolute(request)
			DirAccess.remove_absolute(plan_path)
			return false
	if not native_closing.is_empty():
		native_closing["base"]=base
		native_closing["requestDigest"]=raw.requestDigest
		native_closing["event"]=raw.event.id
	shared_v2_error="commit_invoke"
	if not invoke_v2_frame("commit",runtime,config,base,native_closing):
		# Commit may have succeeded before the result was published.
		# Never resume an older in-memory world on an uncertain result.
		failed=true
		sim.world_ready=false
		return false
	shared_v2_error="commit_receipt"
	var receipt:Variant=JSON.parse_string(FileAccess.get_file_as_string(result_path))
	# A helper-certified pre-write expiry is safe to abandon. Any missing,
	# inconsistent or post-write receipt still fences the whole local head.
	if receipt is Dictionary and receipt.get("version")==2 and receipt.get("ok")==false and receipt.get("error") in ["precommit_expired","precommit_paused"] and int(receipt.get("base",0))==base:
		shared_v2_error=str(receipt.error)
		DirAccess.remove_absolute(request)
		DirAccess.remove_absolute(plan_path)
		return false
	if not receipt is Dictionary or receipt.get("version")!=2 or receipt.get("ok")!=true or receipt.get("changed")!=changed or receipt.get("id")!=raw.event.get("id") or int(receipt.get("base",0))!=base or (int(receipt.get("snapshotId",0))<=base if changed else int(receipt.get("snapshotId",0))!=base):
		failed=true
		sim.world_ready=false
		return false
	if changed:
		if not journal_only:
			Snapshot.adopt(sim,candidate)
			if not sim.world_ready or sim.lifecycle_fault or not sim.graph_consistent():
				# SQLite already committed. Never resume an older or partially
				# adopted Native world; restore the fenced head on restart.
				failed=true
				sim.world_ready=false
				shared_v2_error="strict_head_adoption_failed"
				return false
		if not native_closing.is_empty():
			if sim.graph_kernel==null or sim.graph_kernel!=sim.vitals_kernel or not sim.graph_kernel.has_method("shared_vital_matches") or not sim.graph_kernel.shared_vital_matches(native_closing.subject,int(native_closing.field),float(native_closing.value)):
				failed=true
				sim.world_ready=false
				shared_v2_error="strict_native_closing_mismatch"
				return false
		shared_v2_revision+=1
		fenced_head=int(receipt.snapshotId)
		durable_journal={}
		pending_journal={}
		last_saved=Time.get_unix_time_from_system()
		prune_archived(raw.data.get("archiveCandidates",[]) if raw.data.has("archiveEpoch") else [])
		sim.life.observe_wall_time=true
		sim.life.observe_event_times.clear()
	DirAccess.remove_absolute(request)
	DirAccess.remove_absolute(plan_path)
	shared_v2_error=""
	return true

func invoke_v2_frame(op:String,runtime:String,config:String,base:int,native_closing:Dictionary={}) -> bool:
	var output:Array=[]
	var args:PackedStringArray=["-c","import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('services.shared_v2_frame',run_name='__main__')",repo,op,"--root",root,"--runtime",runtime,"--config",config,"--head",str(base)]
	if not native_closing.is_empty():
		args.append("--native-closing")
		args.append(JSON.stringify(native_closing))
	return OS.execute(python,args,output,true)==0

func poll(delta: float) -> void:
	if not enabled or not sim.world_ready:
		return
	reap()
	if strict_head and OS.get_environment("NEONOCEAN_SHARED_V2_FRAME")=="1":
		shared_v2_frame()
		if failed: return
	if queued and worker==null:
		save()
	timer+=delta
	if timer>=30.0:
		timer=0.0
		save()

# The first snapshot is committed once under SQLite BEGIN IMMEDIATE before the
# renderer becomes live. Any uncertain commit stops the process for recovery.
func initialize_world(record: Dictionary) -> bool:
	if not enabled or failed or sim.world_ready or restored:
		return false
	var Bootstrap=preload("res://core/world_bootstrap.gd")
	if not Bootstrap.generate(sim,scenes,record):
		failed=true
		return false
	var data:=timed_capture(sim)
	if data.is_empty():
		failed=true
		return false
	var journal:=capture_journal()
	var result:=write_snapshot(data,true)
	last_duration_ms=int(result.ms)
	last_json_write_ms=float(result.get("jsonWriteMs",0.0))
	last_store_invoke_ms=float(result.get("storeInvokeMs",0.0))
	last_cognition_bytes=int(result.get("cognitionBytes",0))
	last_cognition_records=int(result.get("cognitionRecords",0))
	last_cognition_encode_ms=float(result.get("cognitionEncodeMs",0.0))
	if not result.ok:
		failed=true
		sim.world_ready=false
		save_errors+=1
		return false
	durable_journal=journal
	last_saved=float(result.at)
	sim.world_ready=true
	return true
