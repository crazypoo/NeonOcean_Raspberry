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
	if ok: print("BACKGROUND budget: PASS")
	quit(0 if ok else 1)
