extends SceneTree
## Offline release check. No scene startup, tick, autosave or live database.
const Sim=preload("res://core/ocean_simulation.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Cog=preload("res://core/cognition_runtime.gd")
const Profiles=preload("res://core/cognition_profiles.gd")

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
	if expected.is_empty() or not Cog.snapshot_difference(expected,actual).is_empty():
		reject("restored memory differs")
		return
	if section is Dictionary and section.get("version")==2:
		var wire:Dictionary=sim.cognition.wire_snapshot(sim.creatures,float(Cog.decode_f64(section.clock)))
		if wire!=section:
			reject("exact v2 wire differs")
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
	print("COGNITION OTA restore: PASS")
	quit(0)
