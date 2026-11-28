extends RefCounted
## Optional render-only scale hysteresis. Never changes world coordinates or population.
var maximum:=1.0
var elapsed:=0.0
var frames:=0
var low_windows:=0
var high_windows:=0
func sample(delta: float,value: float,target: int,cpu_ms: float) -> float:
	elapsed+=maxf(delta,0.0)
	frames+=1
	if elapsed<2.0:
		return value
	var fps:=float(frames)/elapsed
	elapsed=0.0
	frames=0
	low_windows=low_windows+1 if fps<float(target)*0.96 else 0
	high_windows=high_windows+1 if fps>=float(target)*0.99 and cpu_ms<1000.0/float(target)*0.65 else 0
	if low_windows>=3 and value>0.375:
		low_windows=0
		high_windows=0
		return maxf(0.375,value-0.125)
	if high_windows>=8 and value<maximum:
		low_windows=0
		high_windows=0
		return minf(maximum,value+0.125)
	return value
