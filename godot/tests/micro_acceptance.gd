extends SceneTree
## Real regional full-tick acceptance; no live world directory or synthetic proxy cohort.
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Bootstrap=preload("res://core/world_bootstrap.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Social=preload("res://core/social_engine.gd")
var failed:bool=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)
# Reduced-cadence social evidence is intentionally not full-motion
# cognition evidence. Inspect the canonical graph without modifying it.
func social_sample(sim) -> Dictionary:
	var edges:Dictionary=sim.ecology.social.relations
	var interactions:int=0
	var rivalry_total:float=0.0
	var valid:bool=edges.size()<=Social.MAX_RELATIONS
	for key in edges:
		var edge:Dictionary=edges[key]
		for field in ["familiarity","rivalry","affinity","last_seen"]:
			var value:float=float(edge.get(field,NAN))
			valid=valid and is_finite(value)
		valid=valid and float(edge.get("familiarity",-1.0))>=0.0 and float(edge.get("familiarity",101.0))<=100.0
		valid=valid and float(edge.get("rivalry",-1.0))>=0.0 and float(edge.get("rivalry",101.0))<=100.0
		valid=valid and absf(float(edge.get("affinity",101.0)))<=100.0
		valid=valid and float(edge.get("last_seen",-1.0))>=0.0 and float(edge.get("last_seen",INF))<=float(sim.ecology.clock)+0.000001
		valid=valid and int(edge.get("interactions",-1))>=0
		interactions+=int(edge.get("interactions",0))
		rivalry_total+=float(edge.get("rivalry",0.0))
	return {"valid":valid,"edges":edges.size(),"retainedEdgeInteractions":interactions,"meanRivalry":rivalry_total/maxf(1.0,float(edges.size())),"groupHints":sim.ecology.social.group_targets.size(),"clock":sim.ecology.clock}

func _initialize() -> void:
	var ticks:int=3600
	var days:int=0
	var boundary:String="open"
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--ticks="):
			ticks=int(arg.trim_prefix("--ticks="))
		elif arg.begins_with("--days="):
			days=int(arg.trim_prefix("--days="))
		elif arg.begins_with("--boundary="):
			boundary=arg.trim_prefix("--boundary=")
	for key in ["WORLD_ROOT","SCENE_ROOT","ECOLOGY_ROOT","OTA_ROOT","WORLD_MASTER"]:
		if not OS.get_environment("NEONOCEAN_"+key).is_empty():
			push_error("MICRO acceptance requires isolated unset "+key)
			quit(1)
			return
	if ticks<120 or ticks>108000 or days not in [0,1,7,30] or boundary not in ["open","semi_open","closed"]:
		quit(1)
		return
	# Diagnostic-only matched opening snapshot; never a production world path.
	var opening_path:String=OS.get_environment("NEONOCEAN_ACCEPTANCE_OPENING")
	var opening_mode:String=OS.get_environment("NEONOCEAN_ACCEPTANCE_OPENING_MODE")
	var opening:String=""
	if opening_mode not in ["","write","read"] or (opening_mode!="" and opening_path.is_empty()):
		push_error("invalid acceptance opening configuration")
		quit(1)
		return
	if opening_mode=="read":
		opening=FileAccess.get_file_as_string(opening_path)
	else:
		var original=Sim.new()
		if not original.setup(731,false):
			quit(1)
			return
		var first=Scenes.new()
		first.start(original)
		var request:Dictionary={"schemaVersion":1,"requestId":"00000000-0000-4000-8000-000000000731","modeRevision":0,"lifetimeRevision":0,"config":{"catalogVersion":1,"oceanId":"pacific","biomeId":"pacific_reef","mode":"natural","timeScale":30,"acceptProvisional":true,"initialCount":80}}
		if not Bootstrap.generate(original,first,request):
			push_error("regional generation failed")
			quit(1)
			return
		opening=JSON.stringify(Snapshot.capture(original,first),"",true,true)
		if opening_mode=="write":
			if FileAccess.file_exists(opening_path):
				push_error("refuse to overwrite acceptance opening")
				quit(1)
				return
			var file:=FileAccess.open(opening_path,FileAccess.WRITE)
			if file==null:
				push_error("cannot write acceptance opening")
				quit(1)
				return
			file.store_string(opening)
			file.close()
	var decoded:Variant=JSON.parse_string(opening)
	if not decoded is Dictionary:
		push_error("invalid matched opening snapshot")
		quit(1)
		return
	var opening_digest:String=opening.sha256_text()
	var sim=Sim.new()
	if not sim.setup(731,false) or not Snapshot.restore(sim,decoded):
		push_error("regional checkpoint restore failed")
		quit(1)
		return
	var scenes=Scenes.new()
	scenes.start(sim)
	scenes.manual_id="coral_reef"
	scenes.refresh()
	sim.life.set_mode("natural")
	sim.ecology.balance.set_flags(int({"open":5,"semi_open":20,"closed":4}[boundary]))
	var expect_native:bool=OS.get_environment("NEONOCEAN_REQUIRE_NATIVE")=="1"
	if expect_native and (not sim.native_motion.active() or not sim.native_motion.kernel.has_method("water_advect_2d") or not sim.resident_motion_enabled):
		push_error("required MICRO Native owner unavailable")
		quit(1)
		return
	check(sim.micro_runtime.enabled and sim.ecology.habitat.active() and sim.creatures.size()==80,"regional MICRO activation and opening cohort")
	if expect_native and boundary=="open":
		# Detached from the timed run. Actual native water steps, not an
		# approximation from elapsed wall time or a synthetic signed offer.
		var probe=Sim.new()
		check(probe.setup(731,false) and Snapshot.restore(probe,decoded),"native boundary fixture")
		var column=probe.ecology.habitat.column
		check(column.native_kernel!=null,"native boundary owner")
		if column.native_kernel!=null and not column.rows.is_empty():
			var before:float=column.total()
			var first:Dictionary=column.advect_shared_boundary(Vector2(4.5,0),0.25)
			check(bool(first.get("ok",false)) and first.get("backend")=="native" and column.shared_boundary_budget.get("direction")==0,"native boundary first interval")
			var amount:float=0.0
			for row in column.shared_boundary_budget.get("rows",[]): amount+=float(row.amount)
			column.advect_shared_boundary(Vector2(4.5,0),0.25)
			var cumulative:float=0.0
			for row in column.shared_boundary_budget.get("rows",[]): cumulative+=float(row.amount)
			check(amount>0.0 and cumulative>amount and absf(column.total()-before)<0.000001,"native elapsed intervals accrue without mass debit")
			column.advect_shared_boundary(Vector2(-4.5,0),0.25)
			check(column.shared_boundary_budget.get("direction")==1,"native boundary reversal replaces direction")
			column.advect_shared_boundary(Vector2.ZERO,0.25)
			check(column.shared_boundary_budget.get("rows",[]).is_empty(),"native zero current clears opportunity")

	var samples:Array[int]=[]
	var start_population:int=sim.creatures.size()
	var opening_orca_models:Dictionary={}
	for c in sim.creatures:
		if c.spec.id=="orca":
			opening_orca_models[str(c.uuid)]=sim.cognition.Profiles.resident_population_model(c)
	var b=sim.ecology.balance
	var completed:int=0
	var peak_memory:float=0.0
	var maximum_residual:float=0.0
	var received_2d:bool=false
	var cognition_peak_records:int=0
	var cognition_peak_decisions:int=0
	var cognition_peak_nodes:int=0
	var cognition_peak_per_resident:int=0
	var cognition_peak_orphans:int=0
	var cognition_peak_expired:int=0
	var cognition_audit_samples:int=0
	# Optional separate IO experiment: capture detached full world snapshots
	# outside tick_us. Additional capture/IO overhead invalidates comparison
	# of this run's process memory to ordinary non-exporting runs.
	var io_export:String=OS.get_environment("NEONOCEAN_COGNITION_IO_EXPORT")
	var io_stride:int=maxi(60,ceili(float(ticks)/12.0))
	var io_samples:int=0
	if not io_export.is_empty() and (not DirAccess.dir_exists_absolute(io_export) or not sim.cognition.enabled()):
		push_error("invalid cognition IO export directory or mode")
		quit(1)
		return
	for frame in range(ticks):
		if failed:
			break
		sim.tick()
		completed+=1
		samples.append(sim.tick_us)
		peak_memory=maxf(peak_memory,Performance.get_monitor(Performance.MEMORY_STATIC))
		var stats:Dictionary=sim.micro_runtime.stats()
		var cognitive:Dictionary=sim.cognition.stats()
		cognition_peak_records=maxi(cognition_peak_records,int(cognitive.records))
		cognition_peak_decisions=maxi(cognition_peak_decisions,int(cognitive.decisions))
		cognition_peak_nodes=maxi(cognition_peak_nodes,int(cognitive.plannerNodes))
		check(int(cognitive.records)<=int(cognitive.recordLimit) and int(cognitive.decisions)<=int(cognitive.decisionLimit) and int(cognitive.plannerNodes)<=int(cognitive.plannerNodeLimit) and int(cognitive.socialChecks)<=int(cognitive.socialCheckLimit),"COGNITION budgets")
		received_2d=received_2d or (bool(stats.transport.get("ok",false)) and stats.transport.get("axes","")=="logical_x_depth")
		if frame%60==0 or frame==ticks-1:
			var memory:Dictionary=sim.cognition.memory_audit(sim.creatures,sim.cognition.clock_for(sim))
			check(bool(memory.valid),"COGNITION memory count and ownership invariants")
			cognition_peak_per_resident=maxi(cognition_peak_per_resident,int(memory.maxPerResident))
			cognition_peak_orphans=maxi(cognition_peak_orphans,int(memory.orphanRecords))
			cognition_peak_expired=maxi(cognition_peak_expired,int(memory.expiredRecords))
			cognition_audit_samples+=1
			var gate:Dictionary=b.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
			maximum_residual=maxf(maximum_residual,absf(float(gate.residual)))
			check(bool(gate.passed) and not sim.lifecycle_fault and sim.graph_consistent(),"full-tick conservation and ownership "+JSON.stringify(gate))
			check(bool(stats.frameValid) and int(stats.fields)<=int(stats.fieldLimit) and int(stats.perception.used)<=int(stats.perception.limit),"MICRO runtime budgets")
			for c in sim.creatures:
				check(Vector2(c.pos).is_finite() and Vector2(c.vel).is_finite(),"finite resident")
		if not failed and not io_export.is_empty() and ((frame+1)%io_stride==0 or frame==ticks-1):
			var path:String=io_export.path_join("%09d.json" % (frame+1))
			if FileAccess.file_exists(path):
				check(false,"refuse to overwrite IO snapshot")
				break
			var file:=FileAccess.open(path,FileAccess.WRITE)
			if file==null:
				check(false,"cannot export IO snapshot")
				break
			file.store_string(JSON.stringify(Snapshot.capture(sim,scenes),"",true,true))
			var error:int=file.get_error()
			file.close()
			check(error==OK,"IO snapshot write")
			io_samples+=1
	if ticks>=360:
		check(received_2d,"2D water transaction actually executed")
	# Reduced-cadence biological time is reported separately from full motion.
	var completed_days:int=0
	var social_days:Array[Dictionary]=[]
	var social_peak_edges:int=0
	var social_hourly_checks:int=0
	var reduced_memory_checks:int=0
	if days>0:
		sim.cognition.maintain_without_motion(sim.creatures,sim.cognition.clock_for(sim))
	for day in range(days):
		if failed:
			break
		for step in range(8640):
			sim.ecology.step(sim,10.0)
			for second in range(10):
				sim.life.step(sim)
			# Ecology/life steps do not advance motion frames. Maintain
			# cognition separately without refreshing sensory evidence.
			sim.cognition.maintain_without_motion(sim.creatures,sim.cognition.clock_for(sim))
			if step%360==359:
				var memory_report:Dictionary=sim.cognition.memory_audit(sim.creatures,sim.cognition.clock_for(sim))
				check(bool(memory_report.valid) and int(memory_report.orphanRecords)==0 and int(memory_report.expiredRecords)==0,"reduced cadence cognition ownership and expiry")
				reduced_memory_checks+=1
				var gate:Dictionary=b.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
				maximum_residual=maxf(maximum_residual,absf(float(gate.residual)))
				check(bool(gate.passed) and not sim.lifecycle_fault and sim.graph_consistent(),"hourly conservation")
				var social_report:Dictionary=social_sample(sim)
				check(bool(social_report.valid),"hourly social graph bounds and finite state")
				social_peak_edges=maxi(social_peak_edges,int(social_report.edges))
				social_hourly_checks+=1
				if boundary=="open":
					check(not sim.creatures.is_empty(),"open world retains living residents")
				if failed:
					break
		if not failed:
			completed_days+=1
			var daily:Dictionary=social_sample(sim)
			daily["day"]=completed_days
			daily["cognitionMemory"]=sim.cognition.memory_audit(sim.creatures,sim.cognition.clock_for(sim))
			social_days.append(daily)
	if not failed:
		var saved:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,scenes),"",true,true))
		var restored=Sim.new()
		check(restored.setup(731,false) and Snapshot.restore(restored,saved),"final checkpoint restoration")
		if not failed:
			var source_memory:Dictionary=sim.cognition.snapshot(sim.creatures)
			var actual_memory:Dictionary=restored.cognition.snapshot(restored.creatures)
			var decoded_memory:Dictionary=sim.cognition.decode_wire_snapshot(saved.cognition)
			var json_difference:String=sim.cognition.snapshot_difference(source_memory,decoded_memory)
			var owner_difference:String=sim.cognition.snapshot_difference(decoded_memory,actual_memory)
			check(json_difference.is_empty(),"cognition checkpoint JSON "+json_difference)
			check(owner_difference.is_empty(),"cognition checkpoint owner "+owner_difference)
			var left:PackedFloat64Array=sim.ecology.habitat.column.packed_spatial()
			var right:PackedFloat64Array=restored.ecology.habitat.column.packed_spatial()
			check(left.size()==right.size(),"spatial checkpoint size")
			for i in range(mini(left.size(),right.size())):
				check(absf(left[i]-right[i])<0.00000001,"spatial checkpoint weight")
	samples.sort()
	var p95:int=samples[int((samples.size()-1)*0.95)] if not samples.is_empty() else -1
	var final_cognition:Dictionary=sim.cognition.stats()
	print("MICRO_ACCEPTANCE "+JSON.stringify({"kind":"headless_regional_full_tick_and_optional_reduced_cadence","backend":sim.native_backend,"boundary":boundary,"initialResidents":start_population,"finalResidents":sim.creatures.size(),"openingSHA256":opening_digest,"orcaPopulationPolicy":sim.cognition.Profiles.orca_population_model({"id":"orca"}),"openingOrcaModels":opening_orca_models,"requestedTicks":ticks,"completedTicks":completed,"ioExportSamples":io_samples,"requestedReducedDays":days,"completedReducedDays":completed_days,"p95Us":p95,"peakGodotMemoryBytes":peak_memory,"maxResidual":maximum_residual,"transportExecuted":received_2d,"cognition":{"enabled":sim.cognition.enabled(),"peakRecords":cognition_peak_records,"peakDecisions":cognition_peak_decisions,"peakPlannerNodes":cognition_peak_nodes,"memoryAuditSamples":cognition_audit_samples,"peakRecordsPerResident":cognition_peak_per_resident,"peakOrphanRecords":cognition_peak_orphans,"peakExpiredRecords":cognition_peak_expired,"completedPlans":final_cognition.completedPlans,"interruptedPlans":final_cognition.interruptedPlans,"objectInspections":final_cognition.objectInspections,"looseObjects":sim.micro_runtime.objects.stats(),"peerPlayPairs":final_cognition.peerPlayPairs,"parentObservations":final_cognition.parentObservations,"parentGuides":final_cognition.parentGuides,"parentFollowSteps":final_cognition.parentFollowSteps,"guidedObservations":final_cognition.guidedObservations,"defeatedHunts":final_cognition.defeatedHunts,"committedRoleReceipts":final_cognition.committedRoleReceipts,"techniquePractice":final_cognition.techniquePractice,"techniqueObservations":final_cognition.techniqueObservations,"techniqueReassignments":final_cognition.techniqueReassignments},"passed":not failed and completed==ticks and completed_days==days,"socialSoak":{"cadence":"reduced_ecology_only","hourlyChecks":social_hourly_checks,"cognitionMemoryChecks":reduced_memory_checks,"peakEdges":social_peak_edges,"daily":social_days,"fullMotionCertified":false},"physicalRenderCertified":false}))
	print("MICRO regional acceptance: ","FAIL" if failed else "PASS")
	quit(1 if failed else 0)
