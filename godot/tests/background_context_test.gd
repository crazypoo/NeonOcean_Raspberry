extends SceneTree
const Context=preload("res://core/background_context.gd")
const Scheduler=preload("res://core/background_scheduler.gd")
var failed:=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)
func _initialize() -> void:
	var catalog=preload("res://core/bundled_species_catalog.gd")
	var shared:Dictionary=catalog.load_shared()
	var again:Dictionary=catalog.load_shared()
	check(not shared.is_empty() and shared.is_read_only() and is_same(shared,again),"shared immutable catalog")
	for spec in shared.values():
		check(spec.is_read_only() and spec.food.is_read_only(),"recursive catalog freeze")
	var detached:Dictionary=catalog.detached()
	check(not is_same(shared,detached) and not is_same(shared["neon_fish"],detached["neon_fish"]),"detached compatibility catalog")
	var a=Context.new()
	var b=Context.new()
	var reference=Context.new()
	if not a.open("a",731) or not b.open("b",913) or not reference.open("reference",731):
		quit(1)
		return
	var scheduler=Scheduler.new()
	scheduler.cpu_budget_us=10000000
	check(scheduler.register(a) and scheduler.register(b) and not scheduler.register(a),"registration")
	check(a.sim!=b.sim and a.sim.life!=b.sim.life and a.sim.ecology!=b.sim.ecology and a.sim.rng!=b.sim.rng,"mutable context isolation")
	if a.sim.native_motion.active():
		check(a.sim.native_motion.kernel!=b.sim.native_motion.kernel,"native kernel ownership")
	scheduler.step(0)
	for i in range(1,121):
		scheduler.step(i*33334)
		reference.accrue(0.033334,true)
		reference.advance_one()
	check(a.completed==120 and b.completed==120,"fixed tick fairness")
	check(a.sim.rng.state==reference.sim.rng.state and a.sim.life.rng.state==reference.sim.life.rng.state,"interleaved RNG parity")
	check(a.sim.life.clock==reference.sim.life.clock and a.sim.creatures.size()==reference.sim.creatures.size(),"life parity")
	var before:int=b.completed
	scheduler.step(121*33334,true)
	check(b.completed==before and b.status=="limited" and b.paused_seconds>0,"pressure isolation")
	scheduler.step(122*33334)
	check(b.completed==before+1,"resume from limit")
	check(scheduler.sleep_world("b"),"fixture sleep")
	var clock:float=b.sim.elapsed
	scheduler.step(123*33334)
	check(b.sim.elapsed==clock,"sleep freezes life")
	check(scheduler.resume_world("b"),"resume")
	scheduler.step(124*33334)
	check(b.sim.elapsed>clock,"resume advances once")
	check(scheduler.select("b") and scheduler.foreground=="b" and a.role=="background","role fence")
	check(b.sim.background_steering_interval==0,"foreground restores reference cadence")
	var sample:Dictionary={"uuid":"test","health":100.0,"satiety":100.0,"action":"cruise"}
	var profile:Dictionary={"breather":false}
	a.sim.configure_background_steering(4)
	a.sim.life.set_mode("natural")
	check(a.sim.background_decision_stride(sample,profile,false)==4,"noncritical cached steering")
	sample.health=60.0
	check(a.sim.background_decision_stride(sample,profile,false)==1,"urgent health full steering")
	check(a.sim.background_decision_stride(sample,profile,true)==1,"predation full steering")
	# Retirement stops mutations immediately; test-only context needs no disk.
	a.debt=0.5
	var opening_paused:float=a.paused_seconds
	var opening_ticks:int=a.completed
	a.request_retirement()
	a.request_retirement()
	check(a.retirement_pending and a.debt==0.0 and is_equal_approx(a.paused_seconds-opening_paused,0.5),"retirement debt settled once")
	check(not a.advance_one() and a.completed==opening_ticks,"retiring owner cannot tick")
	check(a.poll_retirement(true),"fixture retirement")
	check(scheduler.release("a") and not scheduler.contexts.has("a"),"release")
	b.debt=0.25
	var paused:float=b.paused_seconds
	b.request_retirement(100)
	b.request_retirement(200)
	check(b.retirement_started_us==100 and b.debt==0.0 and is_equal_approx(b.paused_seconds-paused,0.25),"retirement idempotent debt fence")
	check(not b.advance_one() and b.poll_retirement(false),"retirement freezes fixture")
	print("BACKGROUND_CONTEXT "+JSON.stringify({"a":a.summary(),"b":b.summary(),"reference":reference.summary(),"passed":not failed,"productionCertified":false}))
	if not failed: print("BACKGROUND context isolation: PASS")
	quit(1 if failed else 0)
