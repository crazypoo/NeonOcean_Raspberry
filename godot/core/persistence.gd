extends RefCounted
const Snapshot=preload("res://core/world_snapshot.gd")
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
func start(simulation,scene_engine) -> bool:
	sim=simulation
	scenes=scene_engine
	root=OS.get_environment("NEONOCEAN_WORLD_ROOT")
	if root.is_empty():
		return true
	root=ProjectSettings.globalize_path(root)
	repo=ProjectSettings.globalize_path("res://").path_join("..").simplify_path()
	if OS.has_environment("NEONOCEAN_PYTHON"):
		python=OS.get_environment("NEONOCEAN_PYTHON")
	if DirAccess.make_dir_recursive_absolute(root)!=OK:
		return false
	enabled=true
	var file_path:=root.path_join("load.json")
	if not invoke("load",file_path):
		failed=true
		return false
	var raw=JSON.parse_string(FileAccess.get_file_as_string(file_path))
	DirAccess.remove_absolute(file_path)
	if not raw is Dictionary:
		return false
	if raw.is_empty():
		return true
	if not Snapshot.restore(sim,raw.data):
		failed=true
		return false
	restored=true
	recovered=bool(raw.recovered)
	last_saved=float(raw.savedAt)
	# Preserve saved configuration when the same persisted scene is selected.
	scenes.last_key=str(raw.data.scene.get("key",""))
	scenes.refresh()
	offline_steps=Snapshot.compensate(sim,Time.get_unix_time_from_system()-last_saved,OS.get_environment("NEONOCEAN_OFFLINE_LIFE")=="1")
	return true
func invoke(op: String,file_path: String) -> bool:
	var output: Array=[]
	var status:=OS.execute(python,["-c","import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('services.world_store',run_name='__main__')",repo,"--root",root,op,file_path],output,true)
	if status!=0:
		push_warning("NeonOcean world store "+op+" failed")
		return false
	return true
func save() -> bool:
	if not enabled or failed:
		return false
	var file_path:=root.path_join("pending.json")
	var file:=FileAccess.open(file_path,FileAccess.WRITE)
	if file==null:
		return false
	file.store_string(JSON.stringify(Snapshot.capture(sim,scenes)))
	file.close()
	var ok:=invoke("save",file_path)
	DirAccess.remove_absolute(file_path)
	if ok:
		last_saved=Time.get_unix_time_from_system()
	return ok
func poll(delta: float) -> void:
	if not enabled:
		return
	timer+=delta
	if timer>=30.0:
		timer=0.0
		save()
