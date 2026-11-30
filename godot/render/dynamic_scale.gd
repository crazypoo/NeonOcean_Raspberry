extends RefCounted
## Optional render-only scale hysteresis. Never changes world coordinates or population.
var maximum:=1.0
var elapsed:=0.0
var frames:=0
var low_windows:=0
var high_windows:=0
var cpu_total_ms:=0.0
var last_target:=0
func reset() -> void:
	elapsed=0.0
	frames=0
	low_windows=0
	high_windows=0
	cpu_total_ms=0.0
	last_target=0
func sample(delta: float,value: float,target: int,cpu_ms: float) -> float:
	if target<=0 or not is_finite(delta) or delta<=0.0 or not is_finite(cpu_ms) or cpu_ms<0.0:
		return value
	if last_target!=target:
		reset()
		last_target=target
	elapsed+=delta
	frames+=1
	cpu_total_ms+=cpu_ms
	if elapsed<2.0:
		return value
	var fps:=float(frames)/elapsed
	var average_cpu_ms:=cpu_total_ms/float(frames)
	elapsed=0.0
	frames=0
	cpu_total_ms=0.0
	low_windows=low_windows+1 if fps<float(target)*0.96 else 0
	high_windows=high_windows+1 if fps>=float(target)*0.99 and average_cpu_ms<1000.0/float(target)*0.65 else 0
	if low_windows>=3 and value>0.375:
		low_windows=0
		high_windows=0
		return maxf(0.375,value-0.125)
	if high_windows>=8 and value<maximum:
		low_windows=0
		high_windows=0
		return minf(maximum,value+0.125)
	return value
