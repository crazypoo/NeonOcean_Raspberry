extends RefCounted
## Soft token bucket; a full scientific tick is indivisible.
## Charge measured CPU incl. maintenance, never enlarge dt to meet a target.
var credit_us:float=0.0
var estimate_us:float=4000.0
var rate_us:float=60000.0
var max_credit_us:float=30000.0
var last_us:int=-1
var overrun_count:int=0
var measured_us:int=0

func refill(now:int,allowed:bool) -> void:
	if last_us<0:
		last_us=now
		return
	if now<last_us:
		credit_us=0.0
		return
	var delta:=minf(float(now-last_us)/1000000.0,0.25)
	last_us=now
	if not allowed:
		credit_us=0.0
		return
	credit_us=minf(max_credit_us,credit_us+delta*rate_us)

func permits(spare_us:int) -> bool:
	return spare_us>=ceili(estimate_us) and credit_us>=estimate_us

func charge(cost_us:int,spare_us:int) -> void:
	var cost:=maxi(cost_us,1)
	measured_us+=cost
	credit_us=maxf(-max_credit_us,credit_us-float(cost))
	estimate_us=clampf(maxf(float(cost),estimate_us*0.90),500.0,1000000.0)
	if cost>spare_us:
		overrun_count+=1
