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
	# Exercise an internal transfer from digest to tissue in the two ledgers.
	var bal=Balance.new()
	bal.reset()
	var creature:Dictionary={"spec":{"id":"neon_fish","shape":"fish"},"stage":"juvenile","genome":{"size":1.0},"structural_mass":0.35,"body_growth_target":1.0,"digest":0.0,"digest_mass":0.0,"gut_waste":0.0}
	bal.body_shadow.add("founders",0.35)
	bal.feed(creature,1.0,true)
	var before:float=bal.structural_mass(creature)
	var gained:float=bal.body_growth(creature,0.4,null)
	ok=ok and gained>0.0 and is_equal_approx(bal.structural_mass(creature)-before,gained)
	ok=ok and is_equal_approx(float(bal.body_shadow.values.digestFunding),gained)
	print("structural shadow ledger: ", "PASS" if ok else "FAIL")
	quit(0 if ok else 1)
