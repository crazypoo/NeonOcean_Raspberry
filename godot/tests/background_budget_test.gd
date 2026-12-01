extends SceneTree
const Budget=preload("res://core/background_budget.gd")
func _initialize() -> void:
	var b=Budget.new()
	b.refill(0,true)
	b.refill(100000,true)
	var ok:bool=b.permits(5000) and not b.permits(3999)
	b.charge(8000,5000)
	ok=ok and b.overrun_count==1 and not b.permits(12000) and b.credit_us<0
	b.refill(350000,true)
	ok=ok and b.permits(12000) and not b.permits(4000)
	b.refill(400000,false)
	ok=ok and b.credit_us==0 and not b.permits(12000)
	b.refill(390000,true)
	ok=ok and b.credit_us==0
	b.estimate_us=15000.0
	b.credit_us=b.max_credit_us
	ok=ok and b.permit_probe(10000000,12000) and not b.permit_probe(10000001,12000)
	var estimate: float = b.estimate_us
	b.charge_maintenance(2500)
	ok=ok and b.maintenance_us==2500 and b.estimate_us==estimate
	ok=ok and not b.permit_retirement_capture(20000000,0,true,true,9999999)
	ok=ok and not b.permit_retirement_capture(20000000,0,true,false,10000000)
	ok=ok and not b.permit_retirement_capture(20000000,0,false,true,10000000)
	ok=ok and b.permit_retirement_capture(20000000,0,true,true,10000000)
	ok=ok and not b.permit_retirement_capture(20000001,0,true,true,10000000)
	ok=ok and b.forced_retirement_captures==1
	if ok: print("BACKGROUND budget: PASS")
	quit(0 if ok else 1)
