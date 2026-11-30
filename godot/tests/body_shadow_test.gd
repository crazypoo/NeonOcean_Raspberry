extends SceneTree
const Ledger=preload("res://core/body_shadow_ledger.gd")
const Balance=preload("res://core/ecobalance.gd")
const Eco=preload("res://core/ecosystem_engine.gd")
const Sim=preload("res://core/ocean_simulation.gd")
# Cross-wire contract: the iOS client independently reconciles these fields.
func companion_ledgers_agree(balance,creatures:Array,nutrients:float,waste:float,gate:Dictionary) -> bool:
	var shadow:Dictionary=balance.six_pool_summary(creatures,nutrients,waste)
	var body:Dictionary=balance.body_shadow.summary(balance.structural_total(creatures))
	var five:Dictionary=balance.material.summary(creatures,nutrients,balance.stock_total(),waste)
	var pairs:Array=[
		[gate.opening,shadow.opening],[gate.current,shadow.current],
		[gate.unclassifiedGrowth,shadow.unclassifiedGrowth],
		[gate.unclassifiedShrinkage,shadow.unclassifiedShrinkage],
		[gate.transferMismatch,shadow.transferMismatch],
		[gate.input,float(shadow.input)-float(shadow.unclassifiedGrowth)],
		[shadow.deathExport,float(gate.unclassifiedDeath)+float(gate.explicitDeathExport)],
		[gate.output,float(shadow.output)-float(shadow.unclassifiedShrinkage)-float(gate.unclassifiedDeath)],
		[gate.bodyResidual,body.residual],
		[gate.opening,float(body.opening)+float(five.totalOpening)],
		[gate.current,float(body.current)+float(five.totalCurrent)]]
	for pair in pairs:
		var lhs:float=float(pair[0])
		var rhs:float=float(pair[1])
		if not is_finite(lhs) or not is_finite(rhs) or absf(lhs-rhs)>maxf(1e-8,maxf(absf(lhs),absf(rhs))*1e-12):
			return false
	return true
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
	# Invalid candidate input cannot replace an already validated ledger.
	var malformed:Dictionary=saved.duplicate(true)
	malformed.opening=1e308
	malformed.founders=1e308
	ok=ok and not ledger.restore(malformed,16.0) and ledger.snapshot()==saved
	ok=ok and not ledger.restore(null,NAN) and ledger.snapshot()==saved
	ok=ok and not ledger.restore(saved,-1.0) and ledger.snapshot()==saved
	# A legacy opening establishes exactly the measured current mass.
	var legacy=Ledger.new()
	ok=ok and legacy.restore(null,16.0) and legacy.values.opening==16.0 and legacy.summary(16.0).residual==0.0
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
	ok=ok and is_equal_approx(bal.reserve_import(5000.0,3599.0),0.0) and is_equal_approx(bal.import_used,200.0)
	ok=ok and is_equal_approx(bal.reserve_import(NAN,3600.0),0.0)
	bal.stocks.krill=0.0
	ok=ok and bal.proxy_nutrition({"id":"antarctic_krill"})<0.0
	bal.stocks.krill=100.0
	ok=ok and bal.proxy_nutrition({"id":"antarctic_krill"})>0.0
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
	ok=ok and companion_ledgers_agree(eco.balance,[actual],eco.nutrients,eco.waste_total(),gate)
	ok=ok and gate.passed and absf(float(gate.residual))<0.000001 and eco.balance.structural_mass(actual)>0.35
	# A 0.002 stock imbalance is below the aggregate 0.005 threshold but
	# exceeds the stock-specific 0.001 restore tolerance.
	eco.balance.stocks.phyto+=0.002
	var small_error:Dictionary=eco.balance.six_pool_gate([actual],eco.nutrients,eco.waste_total())
	ok=ok and not small_error.passed and absf(float(small_error.poolChecks.stock.residual)-0.002)<0.000001
	eco.balance.stocks.phyto-=0.002
	# Independent structural tolerance catches small body errors even when
	# the aggregate six-pool tolerance is larger.
	var measured_mass:float=float(actual.structural_mass)
	actual.structural_mass=measured_mass+0.003
	var body_error:Dictionary=eco.balance.six_pool_gate([actual],eco.nutrients,eco.waste_total())
	ok=ok and not body_error.passed and absf(float(body_error.bodyResidual)-0.003)<0.000001
	ok=ok and absf(float(body_error.residual))<float(body_error.tolerance) and absf(float(body_error.bodyResidual))>float(body_error.bodyTolerance)
	actual.structural_mass=measured_mass
	# Inject an unclassified but internally balanced body growth. The old
	# reconciliation can still balance; the strict gate must fail.
	actual.structural_mass=float(actual.structural_mass)+0.2
	eco.balance.body_shadow.add("growth",0.2)
	var bad:Dictionary=eco.balance.six_pool_gate([actual],eco.nutrients,eco.waste_total())
	ok=ok and companion_ledgers_agree(eco.balance,[actual],eco.nutrients,eco.waste_total(),bad)
	ok=ok and not bad.passed and absf(float(bad.unclassifiedGrowth)-0.2)<0.000001 and absf(float(bad.residual)-0.2)<0.000001
	# Actual lifecycle death, not an inferred 65/35 split from cause alone.
	var sim=Sim.new()
	var setup_ok:bool=sim.setup(42,false)
	ok=ok and setup_ok
	if not setup_ok:
		quit(1)
		return
	sim.life.set_mode("natural")
	# Immigrants are entered directly as external body inflow, never as
	# founder mass that must subsequently be subtracted or clamped.
	var founder_before:float=float(sim.ecology.balance.body_shadow.values.founders)
	var immigrant_before:float=float(sim.ecology.balance.body_shadow.values.immigration)
	var immigrant:Dictionary=sim._spawn_individual(sim.bundled_region_specs["neon_fish"],Vector2(600,320),1.0,[],{},0,false,true)
	ok=ok and not immigrant.is_empty()
	if not immigrant.is_empty():
		var immigrant_mass:float=Balance.structural_mass(immigrant)
		ok=ok and immigrant_mass>0.0
		ok=ok and is_equal_approx(float(sim.ecology.balance.body_shadow.values.founders),founder_before)
		ok=ok and is_equal_approx(float(sim.ecology.balance.body_shadow.values.immigration)-immigrant_before,immigrant_mass)
		var arrival_gate:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
		ok=ok and arrival_gate.passed
		# Invalid mixed birth/immigration origin cannot change the ledger.
		var before_invalid_origin:Dictionary=sim.ecology.balance.body_shadow.snapshot()
		var before_invalid_count:int=sim.creatures.size()
		var invalid_origin:Dictionary=sim._register_individual(immigrant.spec,immigrant.pos,1.0,[immigrant.uuid],immigrant.genome,1,true)
		ok=ok and invalid_origin.is_empty() and sim.creatures.size()==before_invalid_count and sim.ecology.balance.body_shadow.snapshot()==before_invalid_origin
	var prey:Dictionary=sim._spawn_individual(sim.bundled_region_specs["neon_fish"],Vector2(640,320),1.0)
	var pred:Dictionary=sim._spawn_individual(sim.bundled_region_specs["shark"],Vector2(660,320),1.0)
	if prey.is_empty() or pred.is_empty():
		ok=false
	else:
		var mass:float=Balance.structural_mass(prey)
		var captured:float=sim.ecology.balance.capture(pred,prey,1.0,sim.ecology)
		sim.life.record_death(sim,prey,"predation",captured)
		sim.creatures.erase(prey)
		ok=ok and is_equal_approx(captured,mass*0.65)
		ok=ok and is_equal_approx(float(sim.ecology.balance.body_shadow.values.carcassTransfer),mass-captured)
		var after_capture:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
		ok=ok and after_capture.passed
		# Injury attributed to predation without an actual consumed body:
		# no missing 65% may be inferred as a boundary output.
		var delayed:Dictionary=sim._spawn_individual(sim.bundled_region_specs["neon_fish"],Vector2(640,320),1.0)
		var previous:float=sim.ecology.balance.body_shadow.values.carcassTransfer
		sim.life.record_death(sim,delayed,"predation")
		sim.creatures.erase(delayed)
		ok=ok and is_equal_approx(float(sim.ecology.balance.body_shadow.values.carcassTransfer)-previous,Balance.structural_mass(delayed))
		var after_delayed:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
		ok=ok and after_delayed.passed
		# Failed parental preflight has no side effects; actual birth uses
		# the existing parental reserve and/or tissue, not outside input.
		var parent:Dictionary=sim._spawn_individual(sim.bundled_region_specs["neon_fish"],Vector2(640,320),1.0)
		var before_parent:float=Balance.structural_mass(parent)
		var before_reserve:float=parent.digest_mass
		var before_body:Dictionary=sim.ecology.balance.body_shadow.snapshot()
		ok=ok and not sim.ecology.balance.fund_birth(sim,[parent.uuid],100000.0)
		ok=ok and is_equal_approx(Balance.structural_mass(parent),before_parent) and is_equal_approx(float(parent.digest_mass),before_reserve) and sim.ecology.balance.body_shadow.snapshot()==before_body
		sim.ecology.balance.feed(parent,1.0,true,sim.ecology)
		var child:Dictionary=sim.spawn_child(parent.spec,parent.pos,[parent.uuid],parent.genome.duplicate(true),1)
		ok=ok and not child.is_empty()
		var after_birth:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
		ok=ok and after_birth.passed
		# Turning off water simulation must not turn off resource-funded growth.
		if not child.is_empty():
			sim.ecology.environment_enabled=false
			child.body_growth_target=1.0
			var before_growth:=Balance.structural_mass(child)
			sim.ecology.balance.feed(child,1.0,true,sim.ecology)
			for i in range(64):
				sim.ecology.balance.digest(child,sim.ecology)
			ok=ok and Balance.structural_mass(child)>before_growth
			var after_disabled:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
			ok=ok and after_disabled.passed
	print("structural shadow ledger: ", "PASS" if ok else "FAIL")
	quit(0 if ok else 1)
