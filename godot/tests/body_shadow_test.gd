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
	ok=ok and is_equal_approx(bal.reserve_import(3500.0,0.0),3500.0)
	ok=ok and is_equal_approx(bal.reserve_import(200.0,10.0),100.0)
	ok=ok and is_equal_approx(bal.reserve_import(1.0,100.0),0.0)
	ok=ok and is_equal_approx(bal.reserve_import(200.0,3600.0),200.0)
	# Exercise the actual digest path (not manually calling body_growth);
	# independent five-pool and body residuals must both be zero.
	var eco=Eco.new()
	eco.reset()
	eco.balance.set_flags(20)
	ok=ok and eco.balance.flags()==20 and eco.balance.boundary_mode(eco)=="semi_open" and not eco.balance.migration_enabled
	eco.balance.set_flags(4)
	ok=ok and eco.balance.boundary_mode(eco)=="closed"
	eco.balance.set_flags(5)
	ok=ok and eco.balance.boundary_mode(eco)=="open"
	var actual:Dictionary={"spec":{"id":"neon_fish","shape":"fish"},"stage":"juvenile","genome":{"size":1.0},"structural_mass":0.35,"body_growth_target":1.0,"digest":0.0,"digest_mass":0.0,"gut_waste":0.0,"pos":Vector2(640,320),"uuid":"fixture"}
	eco.balance.body_shadow.add("founders",0.35)
	eco.balance.feed(actual,1.0,true,eco)
	for i in range(64):
		eco.balance.digest(actual,eco)
	var gate:Dictionary=eco.balance.six_pool_gate([actual],eco.nutrients,eco.waste_total())
	ok=ok and gate.passed and absf(float(gate.residual))<0.000001 and eco.balance.structural_mass(actual)>0.35
	# Inject an unclassified but internally balanced body growth. The old
	# reconciliation can still balance; the strict gate must fail.
	actual.structural_mass=float(actual.structural_mass)+0.2
	eco.balance.body_shadow.add("growth",0.2)
	var bad:Dictionary=eco.balance.six_pool_gate([actual],eco.nutrients,eco.waste_total())
	ok=ok and not bad.passed and absf(float(bad.unclassifiedGrowth)-0.2)<0.000001 and absf(float(bad.residual)-0.2)<0.000001
	print("structural shadow ledger: ", "PASS" if ok else "FAIL")
	quit(0 if ok else 1)
