extends SceneTree
const Ledger=preload("res://core/body_shadow_ledger.gd")
const Balance=preload("res://core/ecobalance.gd")
const Eco=preload("res://core/ecosystem_engine.gd")
func _initialize() -> void:
	var ledger=Ledger.new()
	ledger.reset(10.0)
	ledger.add("founders",5.0)
	ledger.add("births",2.0)
	ledger.add("growth",1.0)
	ledger.add("shrinkage",0.5)
	ledger.add("immigration",3.0)
	ledger.add("deaths",4.0)
	ledger.add("removals",1.5)
	var ok:bool=is_equal_approx(float(ledger.summary(15.0).residual),0.0)
	var saved:Dictionary=ledger.snapshot()
	ok=ok and ledger.restore(saved,15.0) and ledger.restore(saved,16.0) and is_equal_approx(float(ledger.summary(16.0).residual),1.0)
	ok=ok and Eco.scarcity_factor(1)<Eco.scarcity_factor(5)
	ok=ok and Balance.proxy_stock({"id":"antarctic_krill"})=="krill"
	ok=ok and Balance.proxy_stock({"id":"unknown_custom"})==""
	print("structural shadow ledger: ", "PASS" if ok else "FAIL")
	quit(0 if ok else 1)
