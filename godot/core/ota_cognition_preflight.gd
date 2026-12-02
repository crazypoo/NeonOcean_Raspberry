extends SceneTree
## Offline release check. No scene startup, tick, autosave or live database.
const Sim=preload("res://core/ocean_simulation.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Cog=preload("res://core/cognition_runtime.gd")
const Profiles=preload("res://core/cognition_profiles.gd")
const Scenes=preload("res://core/scene_engine.gd")

# Compare the exact transport from the actual adopted candidate state.
# Optional legacy decimal-only records are not promoted to exact claims.
func hereditary_roundtrip(sim,data:Dictionary) -> bool:
	var required:bool=data.get("adaptation")!=null
	for c in data.world.creatures:
		required=required or c.has("genomeF64")
	for row in data.life.lineage.values():
		required=required or row.has("genomeF64")
	for row in data.life.broods:
		required=required or row.has("geneticsVersion") or row.has("genome_aF64") or row.has("genome_bF64")
	if not required:
		return true
	var actual:Dictionary=Snapshot.capture(sim,Scenes.new())
	var residents:Dictionary={}
	for c in actual.world.creatures:
		residents[str(c.uuid)]=c
	for c in data.world.creatures:
		if c.has("genomeF64"):
			var target:Dictionary=residents.get(str(c.uuid),{})
			if target.get("genomeF64")!=c.genomeF64 or target.get("genome",{}).get("mutated")!=c.genome.get("mutated"):
				return false
	for uid in data.life.lineage:
		var source:Dictionary=data.life.lineage[uid]
		if source.has("genomeF64"):
			var target:Dictionary=actual.life.lineage.get(uid,{})
			if target.get("genomeF64")!=source.genomeF64 or target.get("genome",{}).get("mutated")!=source.genome.get("mutated"):
				return false
	if actual.life.broods.size()!=data.life.broods.size():
		return false
	for i in range(data.life.broods.size()):
		var source:Dictionary=data.life.broods[i]
		var target:Dictionary=actual.life.broods[i]
		for field in ["genome_aF64","genome_bF64","geneticsVersion","parents","generation","count","remaining_biological"]:
			if not source.has(field):
				continue
			if field in ["geneticsVersion","generation","count","remaining_biological"]:
				var before:Variant=source[field]
				var after:Variant=target.get(field)
				if not (before is int or before is float) or not (after is int or after is float) or not is_finite(float(before)) or not is_finite(float(after)) or float(before)!=float(after):
					push_error("ADAPTATION OTA exact brood number mismatch: "+field)
					return false
			elif target.get(field)!=source[field]:
				push_error("ADAPTATION OTA exact brood field mismatch: "+field)
				return false
		for key in ["genome_a","genome_b"]:
			if source.has(key+"F64") and target.get(key,{}).get("mutated")!=source.get(key,{}).get("mutated"):
				return false
	var section:Variant=data.get("adaptation")
	if section is Dictionary and section.get("version")==2:
		var restored:Variant=actual.get("adaptation")
		# Version is an integral protocol number, while the JSON parser
		# may represent it as FLOAT. Every exact row value is a string.
		if not restored is Dictionary or float(restored.get("version",0))!=float(section.version) or restored.get("rows")!=section.rows:
			push_error("ADAPTATION OTA exact adaptation envelope mismatch")
			return false
	return sim.graph_consistent() and not sim.lifecycle_fault

func reject(reason:String) -> void:
	push_error("COGNITION OTA restore: "+reason)
	quit(1)

func _initialize() -> void:
	var args:PackedStringArray=OS.get_cmdline_user_args()
	if args.size()!=1:
		reject("expected one detached snapshot")
		return
	var file:=FileAccess.open(args[0],FileAccess.READ)
	if file==null or file.get_length()>16*1024*1024:
		reject("snapshot unavailable or oversized")
		return
	var data:Variant=JSON.parse_string(file.get_as_text())
	file.close()
	if not data is Dictionary:
		reject("invalid snapshot")
		return
	var sim=Sim.new()
	if not sim.setup(42,false):
		reject("simulation setup")
		return
	var diagnostic:Dictionary={}
	if not Snapshot.restore(sim,data,diagnostic):
		reject("candidate restore rejected: "+str(diagnostic.get("reason","unknown")))
		return
	var section:Variant=data.get("cognition")
	var expected:Dictionary={"version":1,"rows":{}}
	if section is Dictionary:
		expected=Cog.decode_wire_snapshot(section) if section.get("version")==2 else section
	var actual:Dictionary=sim.cognition.snapshot(sim.creatures)
	if expected.is_empty():
		reject("decoded memory schema")
		return
	var difference:String=Cog.snapshot_difference(expected,actual)
	if not difference.is_empty():
		reject("restored memory differs: "+difference)
		return
	if section is Dictionary and section.get("version")==2:
		var wire:Dictionary=sim.cognition.wire_snapshot(sim.creatures,float(Cog.decode_f64(section.clock)))
		# JSON parses numeric region/count/version as floats, while restore
		# normalizes them to ints. Dictionary equality is not a wire
		# contract. Identity, shape and numeric fields were checked above;
		# compare the three exact encoded strings independently.
		if wire.get("version")!=section.version or wire.clock!=section.clock:
			reject("exact v2 envelope differs")
			return
		for uid in section.rows:
			for key in section.rows[uid]:
				var source:Dictionary=section.rows[uid][key]
				var target:Dictionary=wire.rows[uid][key]
				for field in ["at","strength","tick"]:
					if not source[field] is String or not target[field] is String or source[field]!=target[field]:
						reject("exact v2 field differs: "+field)
						return
	var labels:Dictionary={}
	for row in data.world.creatures:
		if row.has(Profiles.ORCA_FIELD):
			labels[str(row.uuid)]=row[Profiles.ORCA_FIELD]
	for c in sim.creatures:
		if c.has(Profiles.ORCA_FIELD):
			if labels.get(str(c.uuid))!=c[Profiles.ORCA_FIELD]:
				reject("population strategy changed")
				return
			labels.erase(str(c.uuid))
	if not labels.is_empty():
		reject("population strategy missing")
		return
	if not hereditary_roundtrip(sim,data):
		reject("hereditary or adaptation exact state differs")
		return
	print("ADAPTATION OTA restore: PASS")
	print("COGNITION OTA restore: PASS")
	quit(0)
