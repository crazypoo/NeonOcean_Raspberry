extends RefCounted
## Visual-only quality control. Simulation always retains its fixed timestep.
const NAMES:=["low","balanced","high"]
var tier:=2
var automatic:=true
var samples:=0
var seconds:=0.0
var slow_windows:=0
var fast_windows:=0
var fps:=60.0
func sample(delta: float) -> void:
	if delta<=0.0:
		return
	samples+=1
	seconds+=delta
	if seconds<2.0:
		return
	fps=float(samples)/seconds
	samples=0
	seconds=0.0
	observe(fps)
func observe(measured: float) -> void:
	if not automatic:
		return
	var target:=30.0 if tier==0 else 60.0
	slow_windows=slow_windows+1 if measured<target*0.75 else 0
	fast_windows=fast_windows+1 if measured>=target*0.93 else 0
	if slow_windows>=3 and tier>0:
		tier-=1
		slow_windows=0
		fast_windows=0
	elif fast_windows>=8 and tier<2:
		tier+=1
		slow_windows=0
		fast_windows=0
func cycle() -> void:
	if automatic:
		automatic=false
		tier=0
	elif tier<2:
		tier+=1
	else:
		automatic=true
		slow_windows=0
		fast_windows=0
func target_fps() -> int:
	return 30 if tier==0 else 60
func density() -> float:
	return [0.4,0.7,1.0][tier]
func arc_segments() -> int:
	return [12,16,22][tier]
