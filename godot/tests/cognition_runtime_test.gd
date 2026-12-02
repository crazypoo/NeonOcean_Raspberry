extends SceneTree
const Cog=preload("res://core/cognition_runtime.gd")
const Habitat=preload("res://core/microhabitat_v1.gd")
const Profiles=preload("res://core/cognition_profiles.gd")
const Regions=preload("res://core/region_index.gd")
const Planner=preload("res://core/cognition_planner.gd")
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
var failed:bool=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)
# Use the normal simulation path, not a fabricated action or cognition receipt.
func hidden_air_case() -> void:
	var world=Sim.new()
	check(world.setup(92,false),"hidden respiratory fixture setup")
	world.bootstrap_config={"config":{"biomeId":"arctic_ice"}}
	world.ecology.sync_region(world)
	world.world_ready=true
	world.life.set_mode("natural")
	world.life.time_scale=1
	world.scale_lod_enabled=false
	world.ecology.balance.migration_enabled=false
	world.ecology.predation_enabled=false
	var h=world.ecology.habitat
	var env:Dictionary=h.profile.environment
	world.ecology.temperature=(float(env.temperatureC[0])+float(env.temperatureC[1]))*0.5
	world.ecology.salinity=(float(env.salinityPSU[0])+float(env.salinityPSU[1]))*0.5
	world.ecology.oxygen=90.0
	var seal:Dictionary=world._spawn_individual(world.population_definitions()["ringed_seal"],Vector2(-400.0,300.0),1.0)
	check(not seal.is_empty(),"hidden respiratory founder")
	if seal.is_empty():
		return
	seal.air_seconds=h.breath_limit(seal.spec)*0.75
	seal.protected=true
	var opening:Vector2=seal.pos
	check(opening.x< -250.0 and h.needs_air(seal),"hidden and urgent before tick")
	# Match the current epoch so the test cannot pass merely because begin_tick clears stale scene plans.
	world.cognition._scene_epoch=world.micro_runtime.scene_epoch()
	world.cognition._plans[str(seal.uuid)]={"position":opening+Vector2(36.0,0.0),"until":5.0}
	world.tick()
	check(not world.lifecycle_fault and seal.action=="surface","hidden urgent animal surfaces on first tick")
	check(float(seal.offscreen_dt)==0.0,"hidden urgent animal does not defer movement")
	check(not world.cognition._plans.has(str(seal.uuid)),"respiratory priority cancels pending discretionary plan")
	check(world.cognition.stats().interruptedPlans==1,"actual emergency cancellation, not scene invalidation")
	check(world.cognition.stats().completedPlans==0,"no speculative arrival credit")

# Retained MICRO routes must not overwrite an authoritative refuge.
# Run the actual simulation tick with a controlled refuge request.
func refuge_priority_case() -> void:
	var world=Sim.new()
	check(world.setup(92,false),"refuge fixture setup")
	world.bootstrap_config={"config":{"biomeId":"arctic_ice"}}
	world.ecology.sync_region(world)
	world.world_ready=true
	world.life.set_mode("natural")
	world.life.time_scale=1
	world.scale_lod_enabled=false
	world.ecology.environment_enabled=true
	world.ecology.predation_enabled=false
	world.ecology.balance.migration_enabled=false
	var h=world.ecology.habitat
	var env:Dictionary=h.profile.environment
	world.ecology.temperature=(float(env.temperatureC[0])+float(env.temperatureC[1]))*0.5
	world.ecology.salinity=(float(env.salinityPSU[0])+float(env.salinityPSU[1]))*0.5
	world.ecology.oxygen=90.0
	var seal:Dictionary=world._spawn_individual(world.population_definitions()["ringed_seal"],Vector2(500.0,300.0),1.0)
	check(not seal.is_empty(),"refuge founder")
	if seal.is_empty():
		return
	seal.air_seconds=0.0
	seal.energy=95.0
	seal.satiety=95.0
	seal.health=95.0
	seal.vel=Vector2.ZERO
	seal.protected=true
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"refuge_fixture","decorations":[]})
	var uid:String=str(seal.uuid)
	var opening:Vector2=seal.pos
	world.habitat_refuges[uid]=opening.y-70.0
	world.micro_runtime._routes[uid]={"waypoints":[opening+Vector2(0,50)],"expires":180}
	world.cognition._scene_epoch=world.micro_runtime.scene_epoch()
	world.cognition._plans[uid]={"position":opening+Vector2(0,50),"until":5.0}
	check(not h.needs_air(seal),"refuge is independent of respiratory emergency")
	world.tick()
	check(not world.lifecycle_fault and world.habitat_refuges.has(uid),"active refuge survives first motion tick")
	check(float(seal.pos.y)<opening.y,"refuge moves toward safer depth rather than opposing route")
	check(world.micro_runtime._routes.has(uid),"refuge bypasses rather than consumes discretionary route")
	check(not world.cognition._plans.has(uid) and world.cognition.stats().interruptedPlans==1,"refuge cancels retained cognition plan")
	check(world.cognition.stats().completedPlans==0 and world.cognition.stats().records==0,"refuge is not discretionary arrival or visit evidence")

# The real neighbor solver detects a viable predator; an existing combat
# goal must not replace the escape vector or generate cognition receipts.
func predator_escape_priority_case() -> void:
	var world=Sim.new()
	check(world.setup(93,false),"escape fixture setup")
	world.world_ready=true
	world.life.set_mode("pet")
	world.scale_lod_enabled=false
	world.ecology.environment_enabled=true
	world.ecology.predation_enabled=true
	world.ecology.combat.intensity=2
	var defs:Dictionary=world.population_definitions()
	var shark:Dictionary=world._spawn_individual(defs["shark"],Vector2(500,300),1.0)
	var orca:Dictionary=world._spawn_individual(defs["orca"],Vector2(550,300),-1.0)
	check(not shark.is_empty() and not orca.is_empty(),"escape founders")
	if shark.is_empty() or orca.is_empty():
		return
	for c in [shark,orca]:
		c.stage="adult"
		c.health=95.0
		c.energy=95.0
		c.vel=Vector2.ZERO
		c.protected=true
	shark.satiety=100.0
	orca.satiety=20.0
	check(world.ecology.eligible_encounter(orca,shark),"viable orca threat")
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"escape_fixture","decorations":[]})
	var uid:String=str(shark.uuid)
	var opening:Vector2=shark.pos
	world.ecology.combat.goals[uid]={"target":orca.uuid,"action":"defend"}
	world.cognition._scene_epoch=world.micro_runtime.scene_epoch()
	world.cognition._plans[uid]={"position":opening+Vector2(30,0),"until":5.0}
	world.tick()
	check(not world.lifecycle_fault and shark.action=="escape","detected predator escape outranks old combat goal")
	check(float(shark.pos.x)<opening.x,"escape moves away from actual predator")
	check(not world.cognition._plans.has(uid) and world.cognition.stats().interruptedPlans==1,"predator escape cancels retained cognition plan")
	check(world.cognition.stats().completedPlans==0,"escape cannot complete discretionary plan")

# Two actual simulation owner instances, with overlapping resident IDs to
# ensure an accidental shared dictionary cannot hide behind UUID uniqueness.
func world_memory_isolation_case() -> void:
	var first=Sim.new()
	var second=Sim.new()
	var resident:Dictionary={"uuid":"shared_fixture","stage":"adult","spec":{"id":"orca","shape":"orca"}}
	var outsider:Dictionary=resident.duplicate(true)
	outsider.uuid="foreign_fixture"
	var p:Vector2=Vector2(500,300)
	var region:int=Regions.cell(p)
	check(first.cognition.record(resident,"danger",p,10.0,1),"first world receipt")
	check(second.cognition.strength(resident.uuid,"danger",region,10.0)==0.0,"same UUID does not share cognition owners")
	check(second.cognition.record(resident,"food",p,10.0,1),"second world receipt")
	var before:Dictionary=second.cognition.snapshot([resident])
	var foreign:Dictionary=first.cognition.snapshot([resident])
	check(not second.cognition.restore(foreign,[outsider],10.0,1),"foreign roster rejected")
	check(second.cognition.snapshot([resident])==before,"foreign restore preserves destination owner")
	first.cognition.clear()
	check(second.cognition.snapshot([resident])==before,"world teardown cannot clear another owner")
	var detached:Dictionary=second.cognition.snapshot([resident])
	detached.rows.clear()
	check(second.cognition.snapshot([resident])==before,"detached snapshot mutation cannot edit owner")

# Focused social-owner scenario; no claim of a multi-day live ecosystem.
func social_repair_and_rejoin_case() -> void:
	var world=Sim.new()
	var spec:Dictionary={"id":"orca","shape":"orca","school":true,"social":{"organization":{"groupStyle":"pod","groupRadius":150.0}}}
	var a:Dictionary={"uuid":"alpha","spec":spec,"stage":"adult","health":95.0,"energy":90.0,"genome":{"boldness":0.5},"parents":[],"partner_uuid":"","pos":Vector2(500,300)}
	var b:Dictionary={"uuid":"beta","spec":spec,"stage":"adult","health":85.0,"energy":80.0,"genome":{"boldness":0.5},"parents":[],"partner_uuid":"","pos":Vector2(530,300)}
	world.creatures.append(a)
	world.creatures.append(b)
	var roster:Dictionary={a.uuid:a,b.uuid:b}
	var social=world.ecology.social
	social.observe(a,b,"rival",1.0)
	social.observe(a,b,"school",2.0)
	var before:Dictionary=social.relationship(a,b)
	check(is_equal_approx(float(before.rivalry),9.5),"ordinary proximity retains slow repair")
	social.observe_committed_cooperation(a,b,3.0)
	var repaired:Dictionary=social.relationship(a,b)
	check(is_equal_approx(float(repaired.rivalry),7.5) and float(repaired.affinity)>float(before.affinity),"completed cooperation repairs prior conflict")
	social.observe_committed_cooperation(a,b,3.0)
	check(social.relationship(a,b)==repaired,"same-time cooperation cannot double credit repair")
	social.observe_committed_cooperation(a,b,2.0)
	check(social.relationship(a,b)==repaired,"stale cooperation cannot edit relationship")
	check(world.cognition.record(a,"visit",a.pos,1.0,1),"leader memory")
	var region:int=Regions.cell(a.pos)
	social.plan_groups(roster,world.ecology)
	check(social.group_targets.get(b.uuid)==a.uuid,"group forms by existing owner")
	check(world.cognition.group_knowledge(world,b.uuid,"visit",region).membersSampled==2,"group projection includes both residents")
	b.pos=Vector2(900,300)
	social.plan_groups(roster,world.ecology)
	check(not social.group_targets.has(b.uuid),"group splits at range")
	check(world.cognition.group_knowledge(world,b.uuid,"visit",region).membersSampled==1,"split has no remote knowledge projection")
	check(world.cognition.strength(b.uuid,"visit",region,3.0)==0.0,"no memory copied by membership")
	b.pos=Vector2(530,300)
	social.plan_groups(roster,world.ecology)
	check(social.group_targets.get(b.uuid)==a.uuid,"same UUID rejoins")
	check(social.relationship(a,b)==repaired,"split and rejoin preserve relationship")
	check(world.cognition.group_knowledge(world,b.uuid,"visit",region).membersSampled==2,"rejoin restores derived projection")

# Exercise the real defensive-strike owner; not a fabricated danger receipt.
func defeated_hunt_case() -> void:
	var world=Sim.new()
	check(world.setup(42,false),"defeated hunt fixture setup")
	world.life.set_mode("pet")
	world.world_ready=true
	var defs:Dictionary=world.population_definitions()
	var attacker:Dictionary=world._spawn_individual(defs["orca"],Vector2(500,300),1.0)
	var defender:Dictionary=world._spawn_individual(defs["humpback_whale"],Vector2(510,300),-1.0)
	check(not attacker.is_empty() and not defender.is_empty(),"defeated hunt founders")
	if attacker.is_empty() or defender.is_empty():
		return
	world.micro_runtime.enabled=true
	world.elapsed=3.0
	world.ecology.clock=3.0
	var live:Dictionary={}
	live[attacker.uuid]=attacker
	live[defender.uuid]=defender
	world.ecology.hunt_targets[attacker.uuid]=defender.uuid
	world.ecology.combat.goals[defender.uuid]={"target":attacker.uuid,"action":"defend"}
	var before:float=float(attacker.health)
	var point:Vector2=attacker.pos
	var initial_cost:float=world.cognition.hunt_cost(attacker,{"pos":point},100.0,3.0)
	world.ecology.combat.resolve(world,live,world.ecology)
	check(not world.lifecycle_fault and float(attacker.health)<before and not world.ecology.hunt_targets.has(attacker.uuid),"real defensive strike terminates hunt")
	check(world.ecology.combat.recovering(attacker,3.0),"actual retreat committed")
	check(world.cognition.stats().defeatedHunts==1,"defeated hunt learned exactly once")
	check(world.cognition.strength(attacker.uuid,"danger",Regions.cell(point),3.0)>0.0,"defeated hunt creates regional risk")
	var risk_target:Dictionary={"pos":point}
	check(world.cognition.hunt_cost(attacker,risk_target,100.0,3.0)>initial_cost,"actual failure increases later hunt cost")
	check(not world.cognition.record_defeated_hunt(attacker,defender.uuid,before,3.0,world.decision_tick),"duplicate defeat cannot reinforce")
	check(not world.cognition.record_defeated_hunt(attacker,"",before,6.0,world.decision_tick+1),"no active hunt no failure receipt")
	check(not world.cognition.record_defeated_hunt(attacker,defender.uuid,float(attacker.health),6.0,world.decision_tick+1),"no damage no danger credit")

# Controlled current-frame perception plus actual accepted food receipt.
# This is observation learning, not intentional parental instruction.
func witnessed_food_case() -> void:
	var world=Sim.new()
	check(world.setup(42,false),"witness fixture setup")
	var spec:Dictionary=world.population_definitions()["orca"]
	var teacher:Dictionary=world._spawn_individual(spec,Vector2(500,300),1.0)
	var child:Dictionary=world._spawn_individual(spec,Vector2(480,300),1.0)
	var unseen:Dictionary=world._spawn_individual(spec,Vector2(520,300),1.0)
	check(not teacher.is_empty() and not child.is_empty() and not unseen.is_empty(),"witness founders")
	if teacher.is_empty() or child.is_empty() or unseen.is_empty():
		return
	# Controlled relationship fixture; do not mutate authoritative lineage.
	teacher.stage="adult"
	for learner in [child,unseen]:
		learner.stage="juvenile"
		learner.parents=[teacher.uuid]
		learner.vel=Vector2.RIGHT
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"observation_fixture","decorations":[]})
	world.micro_runtime._background=Color.WHITE
	world.ecology.light=1.0
	world.elapsed=3.0
	world.decision_tick=1
	world.micro_runtime.begin_tick(world)
	world.cognition.begin_tick(world)
	var live:Dictionary={}
	for c in world.creatures:
		live[c.uuid]=c
	check(world.micro_runtime.frame_current(world) and world.micro_runtime.can_detect(world,child,teacher),"visible current demonstrator")
	check(not world.micro_runtime.can_detect(world,unseen,teacher),"behind learner is not a visual demonstration")
	var technique:String="orca_mammal_intercept"
	world.cognition.observe_committed(world,teacher,live,technique)
	check(world.cognition.stats().parentObservations==0 and world.cognition.stats().techniqueObservations==0,"no observation without accepted food")
	check(world.cognition.record(teacher,"food",teacher.pos,3.0,1),"accepted demonstrator food")
	# Controlled technique evidence; real capture integration is exercised separately.
	check(world.cognition.record(teacher,technique,teacher.pos,3.0,1),"accepted demonstrator technique")
	world.cognition.observe_committed(world,teacher,live,technique)
	check(world.cognition.technique_strength(child.uuid,technique,3.0)>0.0 and world.cognition.technique_strength(unseen.uuid,technique,3.0)==0.0,"only visible offspring learns demonstrated technique")
	check(world.cognition.stats().techniqueObservations==1,"one accepted technique observation")
	check(world.cognition.strength(child.uuid,"observed",Regions.cell(child.pos),3.0)>0.0,"visible offspring learns")
	check(world.cognition.strength(unseen.uuid,"observed",Regions.cell(unseen.pos),3.0)==0.0,"unseen offspring cannot learn")
	check(world.cognition.stats().parentObservations==1,"one actual parent observation")
	world.cognition.observe_committed(world,teacher,live,technique)
	check(world.cognition.stats().parentObservations==1 and world.cognition.stats().techniqueObservations==1,"duplicate demonstration cannot reinforce")
	world.elapsed=6.0
	world.decision_tick=2
	world.micro_runtime.begin_tick(world)
	world.cognition.begin_tick(world)
	world.cognition.observe_committed(world,teacher,live,technique)
	check(world.cognition.stats().parentObservations==1 and world.cognition.stats().techniqueObservations==1,"old food and technique receipts cannot be replayed")

# Check the real world owner cleanup, including the bounded grace interval.
func memory_cleanup_case() -> void:
	var world=Sim.new()
	var spec:Dictionary={"id":"orca","shape":"orca"}
	var resident:Dictionary={"uuid":"resident","stage":"adult","spec":spec}
	var removed:Dictionary={"uuid":"removed","stage":"adult","spec":spec}
	var p:Vector2=Vector2(500,300)
	world.creatures.append(resident)
	world.cognition.record(resident,"food",p,1.0,1)
	world.cognition.record(removed,"visit",p,1.0,1)
	var audit:Dictionary=world.cognition.memory_audit(world.creatures,400.0)
	check(audit.valid and audit.countedRecords==2 and audit.orphanRecords==1 and audit.expiredRecords==2,"audit detects pending expiration and orphan cleanup")
	world.elapsed=400.0
	world.decision_tick=30
	world.cognition.begin_tick(world)
	audit=world.cognition.memory_audit(world.creatures,400.0)
	check(audit.valid and audit.countedRecords==0 and audit.orphanRecords==0 and audit.expiredRecords==0,"scheduled cleanup releases expired and orphan memory")
	check(world.cognition.stats().records==0,"cleanup counter matches canonical records")

# Owner cleanup is idempotent, including reverse references from live peers.
func cognition_removal_case() -> void:
	var cognition=Cog.new()
	var a:Dictionary={"uuid":"removed","stage":"adult","spec":{"id":"orca","shape":"orca"}}
	var b:Dictionary={"uuid":"remaining","stage":"juvenile","spec":a.spec}
	var p:Vector2=Vector2(500,300)
	check(cognition.record(a,"danger",p,1.0,1) and cognition.record(b,"food",p,1.0,1),"removal fixture memory")
	cognition._plans[b.uuid]={"kind":"parent_guide","peer":a.uuid,"until":6.0}
	cognition._guided_feed_links[b.uuid]={"teacher":a.uuid,"region":Regions.cell(p),"until":11.0}
	cognition._role_motion[b.uuid]={"target":a.uuid,"leader":b.uuid,"role":"attack","at":1.0}
	cognition._guide_previous[a.uuid]={"peer":b.uuid,"tick":1,"position":p}
	cognition.forget_resident(a.uuid)
	var state:Dictionary=cognition.snapshot([b])
	var revision:int=cognition.stats().revision
	check(cognition.stats().records==1 and cognition.stats().residents==1,"removed owner releases only own records")
	check(cognition._plans.is_empty() and cognition._guided_feed_links.is_empty() and cognition._role_motion.is_empty() and cognition._guide_previous.is_empty(),"removed identity invalidates all dependent transient receipts")
	cognition.forget_resident(a.uuid)
	check(cognition.stats().records==1 and cognition.stats().revision==revision and cognition.snapshot([b])==state,"duplicate removal does not change surviving memory")
	var before:Dictionary=cognition.stats()
	cognition.maintain_without_motion([b],400.0)
	var audit:Dictionary=cognition.memory_audit([b],400.0)
	check(audit.valid and audit.countedRecords==0 and audit.expiredRecords==0 and audit.orphanRecords==0,"reduced cadence expires memory without advancing a motion frame")
	check(cognition.stats().decisions==before.decisions and cognition.stats().socialChecks==before.socialChecks and cognition.stats().parentObservations==before.parentObservations,"maintenance cannot generate perception or learning receipts")

func guard_priority_case() -> void:
	var world=Sim.new()
	var spec:Dictionary={"id":"humpback_whale","shape":"humpback","social":{"organization":{"careMode":"both","careRadius":150.0}}}
	var parent:Dictionary={"uuid":"parent","spec":spec,"stage":"adult","health":95.0,"energy":80.0,"action":"courtship","pos":Vector2(500,300),"personality":{"parental_care":0.8}}
	var young:Dictionary={"uuid":"young","spec":spec,"stage":"juvenile","health":95.0,"parents":["parent"],"pos":Vector2(530,300)}
	var threat:Dictionary={"uuid":"threat","spec":{"id":"orca","shape":"orca"},"health":90.0,"pos":Vector2(550,300)}
	var live:Dictionary={"parent":parent,"young":young,"threat":threat}
	world.micro_runtime.enabled=true
	world.ecology.predation_enabled=true
	world.ecology.guard_targets["parent"]="young"
	world.ecology.hunt_targets["threat"]="young"
	check(Cog.guard_ready(parent),"healthy parent can interrupt discretionary activity")
	check(world.ecology.active_guard(world,parent,live).get("action")=="guard","active threatened offspring guard")
	parent.air_risk=true
	check(world.ecology.active_guard(world,parent,live).is_empty(),"guard cannot override respiratory risk")
	parent.air_risk=false
	parent.energy=20.0
	check(world.ecology.active_guard(world,parent,live).is_empty(),"exhaustion cancels guard")
	parent.energy=80.0
	world.ecology.hunt_targets.clear()
	check(world.ecology.active_guard(world,parent,live).is_empty(),"stale threat cannot retain guard")

# Controlled group-defense integration uses the canonical combat planner
# and current MICRO frame, including cancellation before contact.
func group_defense_case() -> void:
	var world=Sim.new()
	check(world.setup(42,false),"group defense setup")
	world.life.set_mode("pet")
	world.world_ready=true
	var defs:Dictionary=world.population_definitions()
	var attacker:Dictionary=world._spawn_individual(defs["orca"],Vector2(530,300),-1.0)
	var defender:Dictionary=world._spawn_individual(defs["sperm_whale"],Vector2(510,300),1.0)
	var victim:Dictionary=world._spawn_individual(defs["sperm_whale"],Vector2(490,300),1.0)
	check(not attacker.is_empty() and not defender.is_empty() and not victim.is_empty(),"group defense founders")
	if attacker.is_empty() or defender.is_empty() or victim.is_empty():
		return
	defender.stage="adult"
	defender.action="cruise"
	defender.vel=Vector2.RIGHT
	victim.stage="juvenile"
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"group_defense_fixture","decorations":[]})
	world.micro_runtime._background=Color.WHITE
	world.ecology.light=1.0
	world.elapsed=3.0
	world.ecology.clock=3.0
	world.decision_tick=1
	world.micro_runtime.begin_tick(world)
	world.cognition.begin_tick(world)
	var live:Dictionary={}
	for c in world.creatures:
		live[c.uuid]=c
	var combat=world.ecology.combat
	world.ecology.hunt_targets[attacker.uuid]=victim.uuid
	check(world.micro_runtime.visual_confidence(world,defender,attacker)>=0.0,"defender perceives active threat")
	combat.plan(live,world.ecology,world)
	check(combat.goals.get(defender.uuid,{}).get("protected")==victim.uuid,"pod protection ties to actual threatened member")
	var before:float=float(attacker.health)
	world.ecology.hunt_targets.clear()
	combat.resolve(world,live,world.ecology)
	check(float(attacker.health)==before and not combat.goals.has(defender.uuid),"ended threat cannot cause protective strike")
	world.ecology.hunt_targets[attacker.uuid]=victim.uuid
	combat.clear_goals()
	defender.air_risk=true
	combat.plan(live,world.ecology,world)
	check(not combat.goals.has(defender.uuid),"respiratory need prevents discretionary defense")
	defender.air_risk=false
	combat.clear_goals()
	combat.plan(live,world.ecology,world)
	combat.resolve(world,live,world.ecology)
	check(combat.defenses==1 and float(attacker.health)<before and not world.ecology.hunt_targets.has(attacker.uuid),"local group defense resolves through actual combat owner")

# Controlled live decision path with identical conditions but distinct
# individual histories. It does not assert an uncontrolled long-term result.
func individual_decision_case() -> void:
	var world=Sim.new()
	check(world.setup(42,false),"individual decision setup")
	world.life.set_mode("pet")
	world.world_ready=true
	var spec:Dictionary=world.population_definitions()["neon_fish"]
	var opening:Vector2=Vector2(480,360)
	var a:Dictionary=world._spawn_individual(spec,opening,1.0)
	var b:Dictionary=world._spawn_individual(spec,opening,1.0)
	check(not a.is_empty() and not b.is_empty(),"individual decision founders")
	if a.is_empty() or b.is_empty():
		return
	for c in [a,b]:
		c.pos=opening
		c.health=100.0
		c.energy=100.0
		c.stress=0.0
		c.satiety=100.0
		c.action="cruise"
		c.resting=false
		c.environment_risk=false
		c.air_risk=false
		c.stage="adult"
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"individual_fixture","decorations":[]})
	world.ecology.environment_enabled=true
	world.ecology.oxygen=100.0
	world.elapsed=20.0
	world.decision_tick=30
	# Reinforce one local danger memory until it outweighs even the maximum
	# individual curiosity. The other resident has no danger receipt.
	for i in range(7):
		check(world.cognition.record(a,"danger",opening,float(i*3),i+1),"individual danger receipt")
	world.micro_runtime.begin_tick(world)
	world.cognition.begin_tick(world)
	var band:Vector2=world.ecology.habitat.activity_band(spec)
	check(opening.y>=band.x and opening.y<=band.y,"fixture activity band")
	var first:Dictionary=world.cognition.goal(world,a,0,30)
	var second:Dictionary=world.cognition.goal(world,b,30,30)
	check(first.is_empty() and not second.is_empty(),"different individual experience changes actual local decision")
	if not second.is_empty():
		var trace:Dictionary=second.components
		var total:float=float(trace.noveltyTerm)+float(trace.riskTerm)+float(trace.foodTerm)+float(trace.observedTerm)+float(trace.habitTerm)+float(trace.pathTerm)+float(trace.bonusTerm)-float(trace.energyCost)
		check(is_equal_approx(total,float(second.score)),"trace accounts for every selected utility term")
		trace.finalUtility=-999.0
		var retained:Dictionary=world.cognition.goal(world,b,30,30)
		check(not retained.is_empty() and retained.get("retained",false) and float(retained.components.finalUtility)!=-999.0,"retained trace detached from caller mutation")

# Matched replay of the bounded planner and additive scoring, with explicit
# logical clock. Production wall-clock fallback remains unchanged.
func matched_utility_replay_case() -> void:
	var original=Cog.new()
	var restored=Cog.new()
	var resident:Dictionary={"uuid":"matched_replay","stage":"adult","spec":{"id":"orca","shape":"orca"}}
	var p:Vector2=Vector2(500,300)
	var region:int=Regions.cell(p)
	check(original.record(resident,"danger",p,1.0,1),"matched danger opening")
	check(original.record(resident,"food",p,1.0,1),"matched food opening")
	var opening:Dictionary=original.snapshot([resident])
	check(restored.restore(opening,[resident],1.0,1),"matched memory restore")
	var fixed:Callable=func() -> int:
		return 100
	for step in range(2,12):
		var now:float=float(step*3)
		var distance:float=12.0+float(step)
		var left:Dictionary=Planner.inspect_plan(distance,Planner.MAX_NODES,Planner.DEFAULT_BUDGET_USEC,fixed)
		var right:Dictionary=Planner.inspect_plan(distance,Planner.MAX_NODES,Planner.DEFAULT_BUDGET_USEC,fixed)
		check(not left.is_empty() and left==right,"matched bounded symbolic plan")
		if left.is_empty() or right.is_empty():
			return
		var trace_a:Dictionary=original.exploration_components(resident.uuid,resident,region,now,float(left.cost))
		var trace_b:Dictionary=restored.exploration_components(resident.uuid,resident,region,now,float(right.cost))
		check(trace_a==trace_b,"matched exact utility components at step "+str(step))
		check(original.record(resident,"visit",p,now,step)==restored.record(resident,"visit",p,now,step),"matched memory reinforcement")
		check(original.snapshot([resident])==restored.snapshot([resident]),"matched memory state")

# Controlled real owner pair receipt, not a spontaneous full-tick play run.
func reciprocal_play_case() -> void:
	var world=Sim.new()
	check(world.setup(42,false),"reciprocal play setup")
	var spec:Dictionary=world.population_definitions()["dolphin"]
	var a:Dictionary=world._spawn_individual(spec,Vector2(500,300),1.0)
	var b:Dictionary=world._spawn_individual(spec,Vector2(560,300),-1.0)
	check(not a.is_empty() and not b.is_empty(),"reciprocal play founders")
	if a.is_empty() or b.is_empty():
		return
	for c in [a,b]:
		c.stage="juvenile"
		c.health=95.0
		c.energy=95.0
		c.satiety=95.0
		c.stress=5.0
		c.action="cruise"
		c.resting=false
		c.environment_risk=false
		c.air_risk=false
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"play_pair_fixture","decorations":[]})
	world.live[a.uuid]=a
	world.live[b.uuid]=b
	var start_a:Vector2=a.pos
	var start_b:Vector2=b.pos
	var end_a:Vector2=start_a+Vector2(2,0)
	var end_b:Vector2=start_b-Vector2(2,0)
	var intent_a:Dictionary={"kind":"peer_play","position":start_a+Vector2(12,0),"peer":b.uuid}
	var intent_b:Dictionary={"kind":"peer_play","position":start_b-Vector2(12,0),"peer":a.uuid}
	world.elapsed=3.0
	world.ecology.clock=3.0
	world.decision_tick=1
	world.cognition.begin_tick(world)
	a.pos=end_a
	world.cognition.publish_play_motion(a,intent_a,start_a,end_a)
	world.cognition.finish_play(world)
	check(world.cognition.stats().records==0,"one-sided motion cannot reinforce either member")
	b.pos=end_b
	world.cognition.publish_play_motion(a,intent_a,start_a,end_a)
	world.cognition.publish_play_motion(b,intent_b,start_b,end_b)
	world.cognition.finish_play(world)
	check(world.cognition.stats().peerPlayPairs==1 and world.cognition.stats().records==2,"reciprocal current positions reinforce both participants")
	var before:Dictionary=world.cognition.snapshot(world.creatures)
	world.cognition.publish_play_motion(a,intent_a,start_a,end_a)
	world.cognition.publish_play_motion(b,intent_b,start_b,end_b)
	world.cognition.finish_play(world)
	check(world.cognition.snapshot(world.creatures)==before,"same-tick pair replay is rejected")
	world.elapsed=6.0
	world.ecology.clock=6.0
	world.decision_tick=2
	world.cognition.begin_tick(world)
	check(world.cognition.record(a,"team",end_a,6.0,2),"asymmetric duplicate fixture")
	before=world.cognition.snapshot(world.creatures)
	world.cognition.publish_play_motion(a,intent_a,start_a,end_a)
	world.cognition.publish_play_motion(b,intent_b,start_b,end_b)
	world.cognition.finish_play(world)
	check(world.cognition.snapshot(world.creatures)==before and world.cognition.stats().peerPlayPairs==1,"one duplicate preflight prevents partial reinforcement")
	world.elapsed=9.0
	world.ecology.clock=9.0
	world.decision_tick=3
	world.cognition.begin_tick(world)
	world.cognition.publish_play_motion(a,intent_a,start_a,end_a)
	world.cognition.publish_play_motion(b,intent_b,start_b,end_b)
	b.pos=end_b+Vector2(0,1)
	world.cognition.finish_play(world)
	check(world.cognition.snapshot(world.creatures)==before,"mismatched final canonical position rejects both receipts")

# Controlled familiar juvenile cohort, but no play intent or motion is
# injected. The normal tick independently chooses and commits both actions.
func autonomous_play_tick_case() -> void:
	var world=Sim.new()
	check(world.setup(95,false),"autonomous play setup")
	world.life.set_mode("pet")
	world.life.breeding_enabled=false
	world.world_ready=true
	world.scale_lod_enabled=false
	world.ecology.environment_enabled=true
	world.ecology.predation_enabled=false
	world.ecology.territory_enabled=false
	world.ecology.oxygen=100.0
	world.ecology.light=1.0
	var spec:Dictionary=world.population_definitions()["dolphin"]
	var a:Dictionary=world._spawn_individual(spec,Vector2(500,240),1.0)
	var b:Dictionary=world._spawn_individual(spec,Vector2(540,240),-1.0)
	check(not a.is_empty() and not b.is_empty(),"autonomous play founders")
	if a.is_empty() or b.is_empty():
		return
	for c in [a,b]:
		c.stage="juvenile"
		c.health=100.0
		c.energy=100.0
		c.satiety=100.0
		c.stress=0.0
		c.resting=false
		c.environment_risk=false
		c.air_risk=false
		c.air_seconds=0.0
		c.action="cruise"
		c.phase=3.0
		c.protected=true
	a.vel=Vector2(15,0)
	b.vel=Vector2(-15,0)
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"autonomous_play_fixture","decorations":[]})
	world.micro_runtime._background=Color.BLACK
	world.elapsed=3.0
	for i in range(8):
		world.ecology.social.observe(a,b,"school",0.0)
	check(float(world.ecology.social.relationship(a,b).familiarity)>=10.0,"familiarity established through social owner")
	world.cognition._scene_epoch=world.micro_runtime.scene_epoch()
	for c in [a,b]:
		world.cognition._plans[c.uuid]={"position":c.pos+Vector2(0,30),"kind":"explore","until":8.0,"score":0.1,"components":{}}
	check(world.cognition.social_migration_window(a,0,0) and world.cognition.social_migration_window(b,1,0),"shared migration/play window")
	world.tick()
	check(not world.lifecycle_fault and world.cognition.stats().peerPlayPairs==1,"actual tick independently selects and commits reciprocal play")
	for c in [a,b]:
		check(world.cognition.strength(c.uuid,"team",Regions.cell(c.pos),world.cognition.clock_for(world))>0.0,"actual reciprocal motion reinforces each resident")
	check(world.cognition.stats().interruptedPlans>=2,"common play window reopens both ordinary retained exploration plans")
	check(world.cognition.memory_audit(world.creatures,world.cognition.clock_for(world)).valid,"canonical play memory invariant")

# Explicit guidance is optional; it must not fabricate a food observation.
func parent_guidance_case() -> void:
	var world=Sim.new()
	check(world.setup(42,false),"parent guidance setup")
	world.life.set_mode("pet")
	world.life.breeding_enabled=false
	var spec:Dictionary=world.population_definitions()["orca"]
	var parent:Dictionary=world._spawn_individual(spec,Vector2(600,300),1.0)
	if parent.is_empty():
		check(false,"guidance parent registration")
		return
	var child:Dictionary=world._spawn_individual(spec,Vector2(650,300),1.0,[parent.uuid],{},1)
	check(not parent.is_empty() and not child.is_empty(),"guidance founders")
	if parent.is_empty() or child.is_empty():
		return
	parent.stage="adult"
	parent.health=95.0
	parent.energy=90.0
	parent.stress=5.0
	parent.personality.parental_care=0.9
	parent.vel=Vector2.RIGHT
	check(child.stage=="juvenile" and child.parents.has(parent.uuid),"guidance child has real biological age and lineage")
	child.health=95.0
	child.energy=90.0
	child.action="follow"
	child.parents=[parent.uuid]
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"guide_fixture","decorations":[]})
	world.micro_runtime._background=Color.BLACK
	world.ecology.light=1.0
	world.elapsed=3.0
	world.decision_tick=30
	world.micro_runtime.begin_tick(world)
	world.cognition.begin_tick(world)
	check(Cog.guidance_ready(parent,child),"eligible parent and nearby offspring")
	check(world.cognition.guidance_candidate(world,parent,Vector2(0,720),2.0,0,30).is_empty(),"no fabricated feeding region")
	check(world.cognition.record(parent,"food",Vector2(660,300),3.0,30),"prior feeding region receipt")
	var candidate:Dictionary=world.cognition.guidance_candidate(world,parent,Vector2(0,720),2.0,0,30)
	check(candidate.get("kind")=="parent_guide" and candidate.get("peer")==child.uuid,"parent chooses local guidance toward remembered food")
	if not candidate.is_empty():
		check(Vector2(candidate.position).x>float(parent.pos.x),"guidance progresses toward remembered region")
	check(world.cognition.stats().parentObservations==0 and world.cognition.strength(child.uuid,"observed",Regions.cell(child.pos),3.0)==0.0,"guidance alone cannot teach food knowledge")
	child.air_risk=true
	check(not Cog.guidance_ready(parent,child),"urgent learner cannot join guidance")
	child.air_risk=false
	child.parents=[]
	check(not Cog.guidance_ready(parent,child),"unrelated resident cannot be guided as offspring")
	# Controlled previous-frame actual motion receipt and voluntary response.
	# This fixture is not a spontaneous multi-tick feeding demonstration.
	world.life.set_mode("pet")
	world.ecology.environment_enabled=true
	world.ecology.oxygen=100.0
	world.world_ready=true
	parent.pos=Vector2(600,300)
	parent.vel=Vector2.LEFT
	parent.action="cruise"
	parent.resting=false
	parent.air_risk=false
	parent.environment_risk=false
	child.pos=Vector2(550,300)
	child.vel=Vector2.RIGHT
	child.parents=[parent.uuid]
	child.stress=5.0
	child.resting=false
	child.environment_risk=false
	child.air_risk=false
	world.live[parent.uuid]=parent
	world.live[child.uuid]=child
	world.elapsed=4.0
	world.decision_tick=31
	world.micro_runtime.begin_tick(world)
	world.cognition.begin_tick(world)
	var selected:Dictionary=world.cognition.guidance_candidate(world,parent,Vector2(0,720),world.micro_runtime.radius(parent),0,31)
	check(not selected.is_empty(),"parent perceives child before guiding; ready=%s field=%s parent=%s child=%s" % [Cog.guidance_ready(parent,child),world.micro_runtime.field(world,parent.pos),parent.pos,child.pos])
	if selected.is_empty():
		return
	var before_checks:int=world.cognition.stats().socialChecks
	check(world.cognition.guide_follow_goal(world,child).is_empty(),"selection alone cannot request follower motion")
	check(world.cognition.stats().socialChecks==before_checks,"no prior receipt preserves shared social quota")
	var opening:Vector2=parent.pos
	parent.pos=opening+(Vector2(selected.position)-opening).normalized()*2.0
	world.cognition.publish_guide_motion(parent,selected,opening,parent.pos)
	check(world.cognition._guide_motion.is_empty(),"unselected candidate cannot publish guide receipt")
	# Controlled fixture explicitly admits the selected plan before commit.
	world.cognition._plans[parent.uuid]={"kind":"parent_guide","position":selected.position,"peer":selected.peer,"foodRegion":selected.foodRegion,"until":9.0}
	world.cognition.publish_guide_motion(parent,selected,opening,parent.pos)
	check(world.cognition.guide_follow_goal(world,child).is_empty(),"same-tick parent motion is not prior-frame evidence")
	world.elapsed=4.033333333333
	world.decision_tick=32
	world.micro_runtime.begin_tick(world)
	world.cognition.begin_tick(world)
	child.air_risk=true
	check(world.cognition.guide_follow_goal(world,child).is_empty(),"urgent breathing blocks child response")
	child.air_risk=false
	var response:Dictionary=world.cognition.guide_follow_goal(world,child)
	check(response.get("kind")=="guide_follow" and response.get("peer")==parent.uuid,"child responds to actual prior-frame parent movement")
	if not response.is_empty():
		var before:Vector2=child.pos
		child.action="follow"
		child.pos=before+(Vector2(response.position)-before).normalized()*2.0
		world.cognition.publish_guide_motion(child,response,before,child.pos)
		world.cognition.publish_guide_motion(child,response,before,child.pos)
		check(world.cognition.stats().parentFollowSteps==1,"child movement receipt credited once")
	check(world.cognition.stats().parentObservations==0 and world.cognition.strength(child.uuid,"observed",Regions.cell(child.pos),world.elapsed)==0.0,"following alone cannot create observed food memory")
	world.elapsed=4.066666666666
	world.decision_tick=33
	world.micro_runtime.begin_tick(world)
	world.cognition.begin_tick(world)
	check(world.cognition.guide_follow_goal(world,child).is_empty(),"prior guide movement expires after one response frame")
	# Preserve only the bounded follow receipt, then use actual food
	# consumption (not direct observation/food-record injection).
	world.life.breeding_enabled=false
	world.ecology.predation_enabled=false
	world.ecology.territory_enabled=false
	world.scale_lod_enabled=false
	parent.pos=Vector2(660,300)
	child.pos=Vector2(630,300)
	parent.vel=Vector2.RIGHT
	child.vel=Vector2.RIGHT
	parent.action="cruise"
	child.action="cruise"
	parent.air_seconds=0.0
	child.air_seconds=0.0
	parent.satiety=85.0
	child.satiety=100.0
	parent.protected=true
	child.protected=true
	world.elapsed=6.0
	world.foods.append({"pos":parent.pos,"kind":"meat","age":0.0,"speed":25.0,"used":false})
	var satiety_before:float=float(parent.satiety)
	world.tick()
	check(not world.lifecycle_fault and world.foods.is_empty() and float(parent.satiety)>satiety_before,"canonical feeding consumes pellet and credits parent")
	check(world.cognition.stats().parentObservations==1 and world.cognition.stats().guidedObservations==1,"actual feeding after matching follow credits one guided observation")
	check(world.cognition.strength(child.uuid,"observed",Regions.cell(child.pos),world.cognition.clock_for(world))>0.0,"child has independent observed food memory")
	check(not world.cognition._guided_feed_links.has(str(child.uuid)),"matching teaching link consumed once")
	world.elapsed=9.0
	parent.satiety=85.0
	child.satiety=100.0
	child.vel=Vector2(parent.pos)-Vector2(child.pos)
	world.foods.append({"pos":parent.pos,"kind":"meat","age":0.0,"speed":25.0,"used":false})
	world.tick()
	check(world.cognition.stats().guidedObservations==1,"later feeding cannot reuse consumed guide link")
	# Isolated expiration fixture: a transient link is not durable memory.
	world.cognition._guided_feed_links[str(child.uuid)]={"teacher":str(parent.uuid),"region":Regions.cell(parent.pos),"until":world.elapsed+1.0}
	world.elapsed+=2.0
	world.cognition.begin_tick(world)
	check(not world.cognition._guided_feed_links.has(str(child.uuid)),"expired teaching link cannot be replayed")
	check(world.cognition.stats().guidedObservations==1,"expiration cannot fabricate an observation")

# Explicit diagnostic comparisons, never infer identity from a world name.
func orca_ecotype_case() -> void:
	var had_override:bool=OS.has_environment("NEONOCEAN_ORCA_ECOTYPE")
	var previous:String=OS.get_environment("NEONOCEAN_ORCA_ECOTYPE")
	var orca:Dictionary={"uuid":"orca_policy_fixture","stage":"adult","spec":{"id":"orca","shape":"orca"}}
	var salmon:Dictionary={"spec":{"id":"chum_salmon","shape":"fish"},"pos":Vector2(500,300)}
	var seal:Dictionary={"spec":{"id":"ringed_seal","shape":"seal"},"pos":Vector2(500,300)}
	var shark:Dictionary={"spec":{"id":"shark","shape":"shark"},"pos":Vector2(500,300)}
	var cognition=Cog.new()
	OS.unset_environment("NEONOCEAN_ORCA_ECOTYPE")
	check(Profiles.orca_population_model(orca.spec)=="unspecified" and cognition.hunt_cost(orca,salmon,100.0,1.0)==100.0,"default generic orca cost unchanged")
	OS.set_environment("NEONOCEAN_ORCA_ECOTYPE","north_pacific_resident")
	check(cognition.hunt_cost(orca,salmon,100.0,1.0)<cognition.hunt_cost(orca,seal,100.0,1.0),"resident policy prefers fish at equal distance")
	OS.set_environment("NEONOCEAN_ORCA_ECOTYPE","north_pacific_transient")
	check(cognition.hunt_cost(orca,seal,100.0,1.0)<cognition.hunt_cost(orca,salmon,100.0,1.0),"transient policy prefers marine mammals")
	OS.set_environment("NEONOCEAN_ORCA_ECOTYPE","north_pacific_offshore")
	check(cognition.hunt_cost(orca,shark,100.0,1.0)<cognition.hunt_cost(orca,salmon,100.0,1.0) and cognition.hunt_cost(orca,salmon,100.0,1.0)<cognition.hunt_cost(orca,seal,100.0,1.0),"offshore policy prefers sharks and fish")
	check(Profiles.orca_population_model({"id":"dolphin","shape":"dolphin"})=="not_configured","override does not classify other species")
	OS.set_environment("NEONOCEAN_ORCA_ECOTYPE","invalid")
	check(Profiles.orca_population_model(orca.spec)=="unspecified" and cognition.hunt_cost(orca,salmon,100.0,1.0)==100.0,"invalid policy falls back to generic behavior")
	if had_override:
		OS.set_environment("NEONOCEAN_ORCA_ECOTYPE",previous)
	else:
		OS.unset_environment("NEONOCEAN_ORCA_ECOTYPE")

# A durable scenario label is distinct from a diagnostic process override.
func durable_orca_population_case() -> void:
	var had_founder:bool=OS.has_environment("NEONOCEAN_ORCA_FOUNDER_MODEL")
	var old_founder:String=OS.get_environment("NEONOCEAN_ORCA_FOUNDER_MODEL")
	var had_diagnostic:bool=OS.has_environment("NEONOCEAN_ORCA_ECOTYPE")
	var old_diagnostic:String=OS.get_environment("NEONOCEAN_ORCA_ECOTYPE")
	var world=Sim.new()
	check(world.setup(42,false),"durable population setup")
	world.world_ready=true
	var spec:Dictionary=world.population_definitions()["orca"]
	OS.set_environment("NEONOCEAN_ORCA_FOUNDER_MODEL","north_pacific_resident")
	var a:Dictionary=world._spawn_individual(spec,Vector2(500,300),1.0)
	OS.set_environment("NEONOCEAN_ORCA_FOUNDER_MODEL","north_pacific_transient")
	var b:Dictionary=world._spawn_individual(spec,Vector2(550,300),-1.0)
	OS.unset_environment("NEONOCEAN_ORCA_FOUNDER_MODEL")
	OS.set_environment("NEONOCEAN_ORCA_ECOTYPE","north_pacific_offshore")
	check(not a.is_empty() and not b.is_empty(),"durable population founders")
	if not a.is_empty() and not b.is_empty():
		check(Profiles.resident_population_model(a)=="north_pacific_resident" and Profiles.resident_population_model(b)=="north_pacific_transient","explicit labels override diagnostic environment")
		check(Profiles.initial_population_model(spec,[a.uuid,b.uuid],world.creatures,"north_pacific_offshore")=="unspecified","conflicting parent labels stay unspecified")
		check(Profiles.initial_population_model(spec,[a.uuid,"missing"],world.creatures,"north_pacific_offshore")=="unspecified","missing parent cannot invent strategy")
		var second:Dictionary=a.duplicate(true)
		second.uuid="same_model_parent"
		check(not Profiles.compatible_population_team(a,b) and Profiles.compatible_population_team(a,second),"explicitly conflicting population strategies do not share advanced hunt")
		check(Profiles.initial_population_model(spec,[a.uuid,second.uuid],[a,second],"north_pacific_offshore")=="north_pacific_resident","explicit parent consensus propagates scenario label")
		var scenes=Scenes.new()
		scenes.start(world)
		var wire:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(world,scenes),"",true,true))
		var restored=Sim.new()
		check(restored.setup(42,false) and Snapshot.restore(restored,wire),"durable population snapshot restore")
		var labels:Dictionary={}
		for c in restored.creatures:
			labels[c.uuid]=Profiles.resident_population_model(c)
		check(labels.get(a.uuid)=="north_pacific_resident" and labels.get(b.uuid)=="north_pacific_transient","different labels survive restart")
		var invalid:Dictionary=wire.duplicate(true)
		invalid.world.creatures[0][Profiles.ORCA_FIELD]="unknown"
		check(not Snapshot.restore(restored,invalid),"invalid population model rejected")
		var legacy:Dictionary=wire.duplicate(true)
		for c in legacy.world.creatures:
			c.erase(Profiles.ORCA_FIELD)
		OS.unset_environment("NEONOCEAN_ORCA_ECOTYPE")
		check(Snapshot.restore(restored,legacy),"legacy population snapshot accepted")
		for c in restored.creatures:
			check(Profiles.resident_population_model(c)=="unspecified","legacy resident not assigned an invented identity")
	if had_founder:
		OS.set_environment("NEONOCEAN_ORCA_FOUNDER_MODEL",old_founder)
	else:
		OS.unset_environment("NEONOCEAN_ORCA_FOUNDER_MODEL")
	if had_diagnostic:
		OS.set_environment("NEONOCEAN_ORCA_ECOTYPE",old_diagnostic)
	else:
		OS.unset_environment("NEONOCEAN_ORCA_ECOTYPE")

# Exercise the actual hunt planner and capture resolver with controlled role motion receipts.
# Pet-mode encounter is deliberately nonlethal; no claim of a natural kill.
func cooperative_capture_case() -> void:
	var world=Sim.new()
	check(world.setup(42,false),"cooperative capture setup")
	world.life.set_mode("pet")
	world.world_ready=true
	var defs:Dictionary=world.population_definitions()
	var a:Dictionary=world._spawn_individual(defs["orca"],Vector2(505,300),1.0)
	var b:Dictionary=world._spawn_individual(defs["orca"],Vector2(490,310),1.0)
	var prey:Dictionary=world._spawn_individual(defs["seal"],Vector2(525,310),-1.0)
	check(not a.is_empty() and not b.is_empty() and not prey.is_empty(),"cooperative capture founders")
	if a.is_empty() or b.is_empty() or prey.is_empty():
		return
	for c in [a,b]:
		c.stage="adult"
		c.action="pursuit"
		c.energy=90.0
		c.health=95.0
		c.satiety=20.0
		c.vel=Vector2.RIGHT
		c.stress=5.0
		c.resting=false
		c.air_risk=false
		c.environment_risk=false
	prey.health=95.0
	prey.satiety=100.0
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"capture_fixture","decorations":[]})
	world.micro_runtime._background=Color.WHITE
	world.ecology.light=1.0
	world.elapsed=3.0
	world.ecology.clock=3.0
	world.decision_tick=1
	world.micro_runtime.begin_tick(world)
	world.cognition.begin_tick(world)
	var live:Dictionary={}
	for c in world.creatures:
		live[c.uuid]=c
	var eco=world.ecology
	var positions:Array[Vector2]=[]
	for c in world.creatures:
		positions.append(c.pos)
	eco.grid.rebuild(positions)
	eco.plan_hunts(world,live)
	check(eco.hunt_targets.get(a.uuid)==prey.uuid and eco.hunt_targets.get(b.uuid)==prey.uuid and eco.pack_targets.has(a.uuid) and eco.pack_targets.has(b.uuid),"canonical planner admits both orcas and same prey")
	if not eco.pack_targets.has(a.uuid) or not eco.pack_targets.has(b.uuid):
		return
	for c in [a,b]:
		var assignment:Dictionary=eco.pack_targets[c.uuid].duplicate()
		assignment.merge({"target":prey.uuid,"position":Cog.role_position(c,prey,str(assignment.role),float(assignment.flank))})
		var before:Vector2=c.pos
		c.pos=before+(Vector2(assignment.position)-before).normalized()*2.0
		check(world.cognition.publish_role_motion(c,assignment,before,c.pos,3.0),"committed role progress")
	var before_health:float=float(prey.health)
	var before_captures:int=eco.captures
	var before_teams:int=eco.cooperative_captures
	eco.resolve_hunts(world,live)
	check(not world.lifecycle_fault and eco.captures==before_captures+1 and eco.cooperative_captures==before_teams+1,"one actual cooperative capture")
	check(float(prey.health)<before_health and float(prey.health)>0.0,"nonlethal prey injury committed")
	check(world.cognition.stats().committedRoleReceipts==2,"actual capture consumes both matching role receipts")
	check(world.cognition.stats().techniquePractice==2,"actual successful capture reinforces both committed techniques")
	var team:Array[Dictionary]=[a,b]
	var initial:Dictionary=Cog.rotating_roles(team,prey,3.0)
	var later:Dictionary=Cog.rotating_roles(team,prey,8.0)
	check(initial!=later,"next role window rotates baseline")
	for c in team:
		var kind:String=Cog.technique_kind(prey,str(eco.pack_targets[c.uuid].role))
		check(world.cognition.technique_strength(c.uuid,kind,3.0)>0.0,"actual capture member learns prey-specific role")
	check(world.cognition.learned_roles(team,prey,8.0,8.0)==initial,"learned techniques alter later role assignment")
	check(world.cognition.stats().techniqueReassignments>=1,"learned role change counted")
	var restored=Cog.new()
	var wire:Dictionary=JSON.parse_string(JSON.stringify(world.cognition.wire_snapshot(world.creatures,3.0),"",true,true))
	check(restored.restore(wire,world.creatures,3.0,1),"technique wire restoration")
	check(restored.snapshot(world.creatures)==world.cognition.snapshot(world.creatures) and restored.learned_roles(team,prey,8.0,8.0)==initial,"restored learned strategy identical")
	check(not restored.record(prey,"orca_mammal_attack",prey.pos,6.0,2),"non-orca cannot own technique")
	for c in [a,b]:
		check(world.cognition.strength(c.uuid,"food",Regions.cell(c.pos),3.0)>0.0,"capture participant learns food")
		check(world.cognition.strength(c.uuid,"team",Regions.cell(c.pos),3.0)>0.0,"capture participant learns cooperation")
	check(world.cognition.strength(prey.uuid,"danger",Regions.cell(prey.pos),3.0)>0.0,"surviving prey learns danger")
	var memory:Dictionary=world.cognition.snapshot(world.creatures)
	eco.resolve_hunts(world,live)
	check(eco.captures==before_captures+1 and world.cognition.snapshot(world.creatures)==memory,"consumed hunt cannot double settle or reinforce")

# Isolated cognition owner saturation, NOT a 1000-resident simulation.
# Thirty days of controlled memory-owner maintenance, not a live ecology
# or a physical 80/200-resident soak. Use the same wire/receipt/prune paths
# as the runtime. No synthetic movement, perception or learning credit.
func memory_lifecycle_30_day_case() -> void:
	var owner=Cog.new()
	var roster:Array[Dictionary]=[]
	var point:Vector2=Vector2(500,300)
	var region:int=Regions.cell(point)
	var spec:Dictionary={"id":"orca","shape":"orca"}
	for i in range(80):
		roster.append({"uuid":"memory_soak_"+str(i),"stage":"adult","spec":spec})
	var tick:int=0
	for day in range(30):
		var start:float=float(day)*86410.0
		# Repeated local danger experiences consolidate; food location never
		# receives the long retention window, even at the same count.
		for repetition in range(3):
			tick+=1
			for resident in roster:
				var at:float=start+float(repetition)*3.0
				check(owner.record(resident,"danger",point,at,tick),"daily consolidated receipt")
				check(owner.record(resident,"food",point,at,tick),"daily short receipt")
		var now:float=start+6.0
		var initial:Dictionary=owner.memory_audit(roster,now)
		check(initial.valid and initial.countedRecords==160 and initial.maxPerResident==2,"daily bounded opening")
		var restored=Cog.new()
		var wire:Dictionary=JSON.parse_string(JSON.stringify(owner.wire_snapshot(roster,now),"",true,true))
		check(restored.restore(wire,roster,now,tick),"daily V2 wire restore")
		check(Cog.snapshot_difference(owner.snapshot(roster),restored.snapshot(roster)).is_empty(),"daily exact owner restore")
		var before:Dictionary=owner.stats()
		# At 301 seconds after the latest receipt, only food expires.
		now+=301.0
		owner.maintain_without_motion(roster,now)
		var audit:Dictionary=owner.memory_audit(roster,now)
		check(audit.valid and audit.countedRecords==80 and audit.orphanRecords==0 and audit.expiredRecords==0,"short retention expiry")
		for resident in roster:
			var uid:String=str(resident.uuid)
			check(owner.strength(uid,"food",region,now)==0.0 and owner.strength(uid,"danger",region,now)>0.0,"food expires before consolidated danger")
		# Explicit removal and replacement do not transfer any memory.
		var removed:Dictionary=roster.pop_front()
		owner.forget_resident(str(removed.uuid))
		var replacement:Dictionary={"uuid":"memory_soak_replacement_"+str(day),"stage":"adult","spec":spec}
		roster.append(replacement)
		check(owner.strength(str(replacement.uuid),"danger",region,now)==0.0,"replacement has no inherited memory")
		audit=owner.memory_audit(roster,now)
		check(audit.valid and audit.countedRecords==79 and audit.orphanRecords==0,"daily owner churn")
		for hour in range(1,24):
			now=start+float(hour)*3600.0+6.0
			owner.maintain_without_motion(roster,now)
			audit=owner.memory_audit(roster,now)
			check(audit.valid and audit.countedRecords==79 and audit.orphanRecords==0 and audit.expiredRecords==0,"hourly long memory ownership")
		now=start+86407.0
		owner.maintain_without_motion(roster,now)
		audit=owner.memory_audit(roster,now)
		check(audit.valid and audit.countedRecords==0 and audit.expiredRecords==0 and owner.stats().residents==0,"daily consolidated expiry")
		var after:Dictionary=owner.stats()
		check(after.decisions==before.decisions and after.socialChecks==before.socialChecks and after.parentObservations==before.parentObservations and after.committedRoleReceipts==before.committedRoleReceipts,"maintenance does not create behavior receipts")
	print("COGNITION memory owner 30-day controlled lifecycle: ","FAIL" if failed else "PASS")

func memory_saturation_case() -> void:
	var world=Sim.new()
	var spec:Dictionary={"id":"neon_fish","shape":"fish"}
	var all_accepted:bool=true
	for i in range(Cog.MAX_RESIDENTS):
		var resident:Dictionary={"uuid":"saturation_"+str(i),"stage":"adult","spec":spec}
		world.creatures.append(resident)
		for j in range(Cog.MAX_RECORDS+1):
			all_accepted=world.cognition.record(resident,"visit",Regions.bounds(j).get_center(),float(j+1),j+1) and all_accepted
	check(all_accepted,"owner accepts bounded per-resident replacement")
	var audit:Dictionary=world.cognition.memory_audit(world.creatures,10.0)
	check(audit.valid and audit.countedRecords==Cog.MAX_RESIDENTS*Cog.MAX_RECORDS and audit.maxPerResident==Cog.MAX_RECORDS,"synthetic owner saturation respects both caps")
	var extra:Dictionary={"uuid":"overflow_owner","stage":"adult","spec":spec}
	check(not world.cognition.record(extra,"visit",Regions.bounds(0).get_center(),10.0,10),"resident capacity rejects new owner without eviction of other residents")
	var original:Dictionary=world.cognition.snapshot(world.creatures)
	var row:Dictionary=world.cognition._memory["saturation_0"].values()[0]
	var old_count:int=int(row.count)
	row.count=256
	check(not world.cognition.memory_audit(world.creatures,10.0).valid,"audit detects invalid count")
	row.count=old_count
	check(world.cognition.snapshot(world.creatures)==original,"audit does not mutate memory")
	world.elapsed=400.0
	world.decision_tick=30
	world.cognition.begin_tick(world)
	audit=world.cognition.memory_audit(world.creatures,400.0)
	check(audit.valid and audit.countedRecords==0 and world.cognition.stats().residents==0,"scheduled expiration releases all synthetic owner slots")
	world.creatures.clear()
	world.creatures.append(extra)
	check(world.cognition.record(extra,"visit",Regions.bounds(0).get_center(),401.0,31),"new resident admitted after cleanup")
	check(world.cognition.memory_audit(world.creatures,401.0).valid,"post-cleanup owner invariant")

# Controlled habitat and initial state, but the real planner chooses the
# inspection and the real tick path commits it. No injected plan or motion.
func octopus_inspection_tick_case() -> void:
	var world=Sim.new()
	check(world.setup(94,false),"octopus inspection setup")
	world.world_ready=true
	world.life.set_mode("pet")
	world.life.breeding_enabled=false
	world.scale_lod_enabled=false
	world.ecology.environment_enabled=true
	world.ecology.predation_enabled=false
	world.ecology.territory_enabled=false
	world.ecology.oxygen=100.0
	world.ecology.light=1.0
	var spec:Dictionary=world.population_definitions()["common_octopus"]
	var animal:Dictionary=world._spawn_individual(spec,Vector2(500,590),1.0)
	check(not animal.is_empty(),"octopus inspection founder")
	if animal.is_empty():
		return
	animal.stage="adult"
	animal.health=100.0
	animal.energy=100.0
	animal.satiety=100.0
	animal.stress=0.0
	animal.resting=false
	animal.air_risk=false
	animal.environment_risk=false
	animal.vel=Vector2(8,0)
	animal.protected=true
	var opening:Vector2=animal.pos
	var body:float=world.micro_runtime.radius(animal)
	var center:Vector2=opening+Vector2(24.0+body+4.0+9.0,0)
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"octopus_tick","decorations":[{"id":"shell","kind":"shell","x":center.x/1280.0,"y":center.y/720.0,"radius":0.0}]})
	var candidate:Dictionary=Cog.object_candidate(world.micro_runtime.layout,opening,Vector2.RIGHT,body,world.ecology.habitat.activity_band(spec),0)
	check(candidate.get("kind")=="object_inspect","real scene geometry admits inspection")
	if candidate.is_empty():
		return
	for tick in range(1,61):
		if Cog.decision_due(animal,0,tick):
			check(tick%15!=0,"inspection admission does not coincide with ordinary MICRO cadence")
	var uid:String=str(animal.uuid)
	# The actual tick uses the current decision_tick before incrementing it.
	world.tick()
	world.tick()
	check(world.cognition.retains_inspection(uid) or world.cognition.stats().objectInspections>0,"formal goal path selects visible nearby inspection")
	for frame in range(89):
		world.tick()
		if world.cognition.stats().objectInspections>0 or world.lifecycle_fault:
			break
	check(not world.lifecycle_fault and world.cognition.stats().objectInspections>0,"selected inspection arrives through actual motion")
	# Continue the normal decision and physiology path with no injected plans.
	for frame in range(180):
		if world.lifecycle_fault:
			break
		world.tick()
		if frame%30==29:
			check(world.cognition.memory_audit(world.creatures,world.cognition.clock_for(world)).valid,"continued independent exploration respects memory invariants")
	check(not world.lifecycle_fault and not world.creatures.is_empty(),"continued exploration remains in actual world")
	check(world.micro_runtime.layout.features[0].center.is_equal_approx(center),"inspection never changes immutable scene object")

# Isolated object-owner transaction checks, separate from live tick.
func loose_object_transaction_case() -> void:
	var owner=preload("res://core/cognition_objects.gd").new()
	var layout:Dictionary=Habitat.geometry({"id":"loose_fixture","decorations":[{"id":"shell","kind":"shell","x":0.4,"y":0.82,"radius":0.0}]})
	var geometry:Dictionary=layout.duplicate(true)
	owner.configure(layout)
	check(owner.stats().objects==1,"one distinct loose prop")
	if owner.projection().is_empty():
		return
	var initial:Vector2=owner.projection()[0].position
	var a:Dictionary={"uuid":"a","spec":{"id":"common_octopus"},"pos":initial-Vector2(24,0),"action":"cruise","health":100.0,"energy":100.0,"satiety":100.0,"stress":0.0}
	var b:Dictionary=a.duplicate(true)
	b.uuid="b"
	var candidate:Dictionary=owner.candidate(layout,a,Vector2.RIGHT,8.0,Vector2(550,700),1)
	check(candidate.get("kind")=="object_grab","grasp approach candidate")
	if candidate.is_empty():
		return
	var opening:Vector2=a.pos
	owner.commit(layout,a,candidate,opening,candidate.position,8.0,1,true)
	check(owner.stats().grabs==0,"reject fabricated closing position")
	a.pos=candidate.position
	owner.commit(layout,a,candidate,opening,a.pos,8.0,1,false)
	check(owner.stats().grabs==0,"approach without accepted arrival does not grasp")
	owner.commit(layout,a,candidate,opening,a.pos,8.0,1,true)
	check(owner.holds("a") and owner.stats().grabs==1,"canonical arrival claims prop")
	b.pos=a.pos
	owner.commit(layout,b,candidate,opening,b.pos,8.0,1,true)
	check(not owner.holds("b") and owner.stats().grabs==1,"exclusive claim")
	var carry:Dictionary=owner.carry_goal(layout,a,8.0,Vector2(550,700),2)
	check(carry.get("kind")=="object_carry","bounded carry candidate")
	if carry.is_empty():
		return
	opening=a.pos
	a.pos=opening+Vector2(2,0)
	owner.commit(layout,a,carry,opening,a.pos,8.0,2,false)
	check(owner.stats().carrySteps==1 and owner.projection()[0].position.is_equal_approx(initial+Vector2(2,0)),"actual motion translates prop")
	var detached:Array[Dictionary]=owner.projection()
	detached[0].position=Vector2.ZERO
	check(owner.projection()[0].position!=Vector2.ZERO,"detached rendering projection")
	var before:Vector2=owner.projection()[0].position
	a.action="escape"
	owner.commit(layout,a,carry,a.pos,a.pos,8.0,3,false)
	check(not owner.holds("a") and owner.stats().releases==1 and owner.projection()[0].position==before,"emergency releases without teleport")
	owner.release("a",3)
	check(owner.stats().releases==1 and owner.candidate(layout,b,Vector2.RIGHT,8.0,Vector2(550,700),3).is_empty(),"release idempotent and cooldown enforced")
	check(layout==geometry,"immutable habitat features unchanged")
	owner.configure(layout)
	check(owner.stats().held==0 and owner.stats().grabs==0 and owner.projection()[0].position==initial,"scene reinitialization resets transient props")

# Controlled scene, actual planner and motion. No injected grasp or carry.
func loose_object_tick_case() -> void:
	var world=Sim.new()
	check(world.setup(96,false),"loose prop world setup")
	world.world_ready=true
	world.life.set_mode("pet")
	world.life.breeding_enabled=false
	world.scale_lod_enabled=false
	world.ecology.environment_enabled=true
	world.ecology.predation_enabled=false
	world.ecology.territory_enabled=false
	world.ecology.oxygen=100.0
	world.ecology.light=1.0
	var spec:Dictionary=world.population_definitions()["common_octopus"]
	var animal:Dictionary=world._spawn_individual(spec,Vector2(500,590),1.0)
	check(not animal.is_empty(),"loose prop founder")
	if animal.is_empty():
		return
	animal.stage="adult"
	animal.health=100.0
	animal.energy=100.0
	animal.satiety=100.0
	animal.stress=0.0
	animal.resting=false
	animal.air_risk=false
	animal.environment_risk=false
	animal.vel=Vector2(8,0)
	animal.protected=true
	var body:float=world.micro_runtime.radius(animal)
	var center:Vector2=animal.pos+Vector2(body+4.0+12.0-36.0,0)
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"loose_tick","decorations":[{"id":"shell","kind":"shell","x":center.x/1280.0,"y":center.y/720.0,"radius":0.0}]})
	world.micro_runtime.objects.configure(world.micro_runtime.layout)
	var props:Array[Dictionary]=world.micro_runtime.objects.projection()
	check(props.size()==1,"scene loose prop created")
	if props.is_empty():
		return
	var initial:Vector2=props[0].position
	for frame in range(180):
		world.tick()
		if world.lifecycle_fault or world.micro_runtime.objects.stats().carrySteps>0:
			break
	check(not world.lifecycle_fault and world.micro_runtime.objects.stats().grabs>0 and world.micro_runtime.objects.stats().carrySteps>0,"actual tick grasp and carry")
	check(world.micro_runtime.objects.projection()[0].position.distance_to(initial)>0.001,"actual prop translation")
	check(world.micro_runtime.layout.features[0].center.is_equal_approx(center),"actual tick leaves fixed decoration unchanged")
	world.life.set_mode("view")
	world.tick()
	check(world.micro_runtime.objects.stats().held==0,"view mode releases held objects")

# Controlled prior experience and pellet availability, but uninterrupted
# normal simulation ticks: no injected guide plan, motion or follower link.
func autonomous_parent_teaching_case() -> void:
	var world=Sim.new()
	check(world.setup(97,false),"autonomous teaching setup")
	world.world_ready=true
	world.life.set_mode("pet")
	world.life.breeding_enabled=false
	world.scale_lod_enabled=false
	world.ecology.environment_enabled=true
	world.ecology.predation_enabled=false
	world.ecology.territory_enabled=false
	world.ecology.oxygen=100.0
	world.ecology.light=1.0
	var spec:Dictionary=world.population_definitions()["orca"]
	var parent:Dictionary=world._spawn_individual(spec,Vector2(620,180),-1.0)
	if parent.is_empty():
		check(false,"autonomous teaching parent registration")
		return
	# Register a real juvenile with lineage and physiological age, rather
	# than editing the stage of an adult founder (life tick reverses that).
	var child:Dictionary=world._spawn_individual(spec,Vector2(570,180),1.0,[parent.uuid],{},1)
	check(not parent.is_empty() and not child.is_empty(),"teaching founders")
	if parent.is_empty() or child.is_empty():
		return
	for c in [parent,child]:
		c.health=100.0
		c.energy=100.0
		c.stress=0.0
		c.resting=false
		c.air_risk=false
		c.environment_risk=false
		c.air_seconds=0.0
		c.action="cruise"
		c.phase=3.0
		c.protected=true
	parent.stage="adult"
	parent.satiety=85.0
	parent.personality.parental_care=1.0
	parent.vel=Vector2(-0.1,0)
	check(child.stage=="juvenile" and child.parents.has(parent.uuid),"canonical juvenile registration")
	child.satiety=100.0
	child.vel=Vector2(1,0)
	world.elapsed=3.0
	world.micro_runtime.enabled=true
	world.micro_runtime.layout=Habitat.geometry({"id":"autonomous_teaching","decorations":[]})
	world.micro_runtime._background=Color.BLACK
	var parent_open:Vector2=parent.pos
	var child_open:Vector2=child.pos
	var food_point:Vector2=Vector2(650,parent.pos.y)
	var region:int=Regions.cell(food_point)
	check(region!=Regions.cell(parent.pos),"remembered region differs from opening")
	check(world.cognition.record(parent,"food",food_point,0.0,0),"controlled prior experience")
	var consumed_before:int=world.consumed
	var max_guides:int=0
	var max_follow:int=0
	var supplied:bool=false
	for frame in range(300):
		world.tick()
		if world.lifecycle_fault:
			break
		var stats:Dictionary=world.cognition.stats()
		max_guides=maxi(max_guides,int(stats.parentGuides))
		max_follow=maxi(max_follow,int(stats.parentFollowSteps))
		if not supplied and stats.parentGuides>0 and stats.parentFollowSteps>0 and Regions.cell(parent.pos)==region:
			check(stats.guidedObservations==0 and stats.parentObservations==0,"following did not fabricate learning")
			# Environmental stimulus only; do not teleport either animal.
			world.foods.append({"pos":food_point,"kind":"meat","age":0.0,"speed":25.0,"used":false})
			supplied=true
		if stats.guidedObservations>0:
			break
	if not supplied or world.cognition.stats().guidedObservations!=1:
		print("COGNITION guide diagnostic: ",JSON.stringify({"tick":world.decision_tick,"guides":max_guides,"follows":max_follow,"supplied":supplied,"parentPos":str(parent.pos),"childPos":str(child.pos),"parentStage":parent.stage,"childStage":child.stage,"parentAction":parent.action,"childAction":child.action,"parentEnergy":parent.energy,"parentSatiety":parent.satiety,"parentStress":parent.stress,"childStress":child.stress,"parentAir":parent.air_risk,"childAir":child.air_risk,"parentRisk":parent.environment_risk,"childRisk":child.environment_risk,"plan":world.cognition._plans.get(parent.uuid,{}),"stats":world.cognition.stats()}))
	check(not world.lifecycle_fault and supplied,"autonomous parent reached remembered region with actual follower")
	check(parent.pos.distance_to(parent_open)>5.0 and child.pos.distance_to(child_open)>0.01,"both moved through canonical ticks")
	check(world.consumed==consumed_before+1 and world.cognition.stats().guidedObservations==1,"real food settlement completes one guided observation")
	check(world.cognition.strength(child.uuid,"observed",Regions.cell(child.pos),world.cognition.clock_for(world))>0.0,"offspring acquired own observed memory")
	check(world.cognition.memory_audit(world.creatures,world.cognition.clock_for(world)).valid,"autonomous teaching preserves memory limits")

# Remote visual projections may share a UUID with a resident, but never
# acquire its memory owner, publish foreign cognition fields, or enter saves.
func visitor_cognition_isolation_case() -> void:
	var world=Sim.new()
	check(world.setup(42),"visitor cognition fixture setup")
	if world.creatures.is_empty():
		check(false,"visitor fixture requires resident")
		return
	var scenes=Scenes.new()
	scenes.start(world)
	var local:Dictionary={}
	for resident in world.creatures:
		if world.cognition.can_record(resident,"food",resident.pos,world.cognition.clock_for(world),world.decision_tick):
			local=resident
			break
	check(not local.is_empty(),"visitor fixture requires cognition-eligible resident")
	if local.is_empty():
		return
	var uid:String=str(local.uuid)
	var now:float=world.cognition.clock_for(world)
	check(world.cognition.record(local,"food",local.pos,now,world.decision_tick),"local visitor-collision memory")
	var before:Dictionary=world.cognition.snapshot(world.creatures)
	var saved:Dictionary=Snapshot.capture(world,scenes)
	var remote:Dictionary={"uuid":uid,"species":str(local.spec.id),"position":Vector2(12,12),"cognition":before.duplicate(true),"memory":{"food:4":1},"orca_population_model":"north_pacific_offshore"}
	check(world.visitor_capacity.configure_scoped("fixture",1),"visitor scope")
	check(world.visitor_capacity.admit_scoped("fixture",1,"remote","session",1,[remote],0),"visitor matching local UUID admitted only as projection")
	var projections:Array[Dictionary]=world.visitor_capacity.projections()
	check(projections.size()==1,"one remote projection")
	if projections.size()==1:
		check(projections[0].size()==4 and not projections[0].has("cognition") and not projections[0].has("memory") and not projections[0].has("orca_population_model"),"visitor strips cognitive fields")
		projections[0]["cognition"]=before
		check(not world.visitor_capacity.projections()[0].has("cognition"),"visitor projection detached")
	check(world.cognition.snapshot(world.creatures)==before,"visitor cannot modify local UUID memory")
	var after:Dictionary=Snapshot.capture(world,scenes)
	check(Cog.snapshot_difference(Cog.decode_wire_snapshot(saved.cognition),Cog.decode_wire_snapshot(after.cognition)).is_empty(),"visitor omitted from persisted cognition")
	check(saved.world.creatures==after.world.creatures,"visitor not persisted as resident")
	world.visitor_capacity.disconnect_peer("remote")
	check(world.visitor_capacity.count()==0 and world.cognition.snapshot(world.creatures)==before,"visitor disconnect preserves local memory")
	world.visitor_capacity.clear()

func _initialize() -> void:
	OS.unset_environment("NEONOCEAN_COGNITION")
	var cognition=Cog.new()
	var adult:Dictionary={"uuid":"a","stage":"adult","spec":{"id":"orca","shape":"orca"}}
	var young:Dictionary={"uuid":"b","stage":"juvenile","spec":{"id":"orca","shape":"orca"}}
	var point:Vector2=Vector2(500,300)
	var region:int=Regions.cell(point)
	check(cognition.enabled(),"default on")
	check(Cog.confidence_cost(1.0)==1.0 and Cog.confidence_cost(0.2)>Cog.confidence_cost(0.8),"weak visual evidence increases hunt cost")
	check(is_inf(Cog.confidence_cost(-1.0)) and is_inf(Cog.confidence_cost(NAN)),"invalid evidence cannot admit a hunt")
	var plan:Dictionary=Planner.inspect_plan(36.0)
	check(not plan.is_empty() and plan.steps==["approach","inspect"] and int(plan.expanded)<=Planner.MAX_NODES,"bounded two-action GOAP")
	check(Planner.inspect_plan(36.0,1).is_empty(),"node exhaustion safe fallback")
	var stable_clock:Callable=func() -> int:
		return 100
	check(Planner.inspect_plan(36.0,Planner.MAX_NODES,Planner.DEFAULT_BUDGET_USEC,stable_clock).steps==["approach","inspect"],"injected clock preserves bounded search")
	var clock_step:Array[int]=[0]
	var advancing_clock:Callable=func() -> int:
		clock_step[0]+=100
		return clock_step[0]
	check(Planner.inspect_plan(36.0,Planner.MAX_NODES,450,advancing_clock).is_empty(),"wall-clock deadline during action expansion returns no intent")
	check(clock_step[0]>=500,"deadline fixture advances after search admission")
	check(Planner.inspect_plan(36.0,Planner.MAX_NODES,0,stable_clock).is_empty(),"zero wall-clock budget rejected")
	check(Profiles.for_spec(adult.spec).populationModel==Profiles.orca_population_model(adult.spec),"explicit population policy only")
	check(not Profiles.for_spec({"id":"octopus","shape":"octopus"}).cooperation,"independent octopus")
	check(Profiles.for_spec({"id":"common_octopus","shape":"octopus"}).objectInspection,"octopus object inspection allowed")
	check(Cog.inspection_visibility({"lightIndex":0.4,"turbidityProxy":1.3}),"normalized visibility")
	check(Cog.discretionary_energy_cost(55.0,36.0)>Cog.discretionary_energy_cost(95.0,36.0),"scarce reserve penalizes discretionary travel")
	check(Cog.discretionary_energy_cost(70.0,36.0)>Cog.discretionary_energy_cost(70.0,12.0),"shorter discretionary route costs less")
	check(Cog.discretionary_energy_cost(70.0,0.0)==0.0,"ordinary steering fallback has zero additional cost")
	check(is_inf(Cog.discretionary_energy_cost(70.0,-1.0)),"invalid distance cannot win utility")
	check(not Cog.inspection_visibility({"lightIndex":0.1,"turbidityProxy":1.3}) and not Cog.inspection_visibility({"lightIndex":0.4,"turbidityProxy":1.9}),"dim or turbid object inspection denied")
	check(not Profiles.for_spec({"id":"orca","shape":"orca"}).objectInspection,"no unsupported object interaction")
	check(Profiles.for_spec({"id":"dolphin","shape":"dolphin"}).cognitionSources.has("dolphin_play"),"play evidence distinct from implementation")
	var calf:Dictionary={"uuid":"calf","spec":{"id":"dolphin","shape":"dolphin"},"stage":"juvenile","health":95.0,"energy":90.0,"satiety":95.0,"stress":5.0,"action":"cruise"}
	check(Cog.play_ready(calf),"eligible juvenile peer play model")
	check(Cog.decision_due(calf,1,30) and Cog.decision_due(calf,2,30),"shared opportunity for independently chosen reciprocal motion")
	calf.energy=40.0
	check(not Cog.play_ready(calf),"play cannot override energy")
	calf.energy=90.0
	calf.stage="adult"
	check(not Cog.play_ready(calf),"calf evidence scope")
	calf.stage="juvenile"
	var play:Dictionary={"kind":"peer_play","position":point+Vector2(12,0),"peer":"other"}
	cognition.publish_play_motion(calf,play,point,point)
	check(cognition._play_motion.is_empty(),"no play receipt from blocked motion")
	cognition.publish_play_motion(calf,play,point,point+Vector2(2,0))
	check(cognition._play_motion.size()==1 and cognition.stats().peerPlayPairs==0,"one-sided motion not mutual play")
	cognition._play_motion.clear()
	check(Profiles.for_spec(adult.spec).parentDemonstration and not Profiles.for_spec({"id":"octopus","shape":"octopus"}).parentDemonstration,"parent demonstration scoped")
	var feature_layout:Dictionary=Habitat.geometry({"id":"object_fixture","decorations":[{"id":"shell","kind":"shell","x":0.5,"y":0.5,"radius":0.0}]})
	var observer:Vector2=Vector2(570,360)
	var inspect:Dictionary=Cog.object_candidate(feature_layout,observer,Vector2.RIGHT,2.0,Vector2(0,720),0)
	check(not inspect.is_empty() and inspect.get("kind")=="object_inspect","bounded nonliving inspection candidate")
	if not inspect.is_empty():
		check(Cog.inspection_target_valid(feature_layout,str(inspect.featureId),inspect.position,2.0),"retained inspection preserves feature identity and stand-off")
		check(not Cog.inspection_target_valid(feature_layout,"missing",inspect.position,2.0),"removed inspection feature invalidates intent")
		check(not Cog.inspection_target_valid(feature_layout,str(inspect.featureId),Vector2(inspect.position)+Vector2(10,0),2.0),"changed stand-off invalidates intent")
	check(Cog.object_candidate(feature_layout,observer,Vector2.LEFT,2.0,Vector2(0,720),0).is_empty(),"no inspection behind observer")
	check(Cog.object_candidate(feature_layout,observer,Vector2.RIGHT,50.0,Vector2(0,720),0).is_empty(),"body clearance and standoff")
	var habits=Cog.new()
	var unvisited:float=habits.exploration_score("a",adult,region,1.0,1.0)
	for j in range(3):
		habits.record(adult,"visit",point,1.0+3.0*j,j+1)
	check(habits.exploration_score("a",adult,region,7.0,1.0)<unvisited,"habituation reduces novelty")
	habits.record(adult,"danger",point,10.0,4)
	check(habits.exploration_score("a",adult,region,10.0,1.0)<habits.exploration_score("a",adult,region,7.0,1.0),"danger outweighs familiarity")
	var light_plan:Dictionary=Cog.inspection_policy(Profiles.for_spec({"id":"neon_fish","shape":"fish"}),36.0)
	check(not light_plan.is_empty() and light_plan.expanded==0,"ordinary fish bypass GOAP")
	check(Cog.partner_score({"affinity":50,"familiarity":50,"rivalry":0},70.0)>Cog.partner_score({"affinity":0,"familiarity":0,"rivalry":60},70.0),"UUID relationship preference")
	var fit:Dictionary={"health":80.0,"energy":70.0,"stress":10.0,"action":"pursuit"}
	check(Cog.hunt_ready(fit),"eligible team role")
	fit.energy=20.0
	check(not Cog.hunt_ready(fit),"fatigue withdraws")
	fit.energy=70.0
	fit.action="nursery"
	check(not Cog.hunt_ready(fit),"nursery outranks hunt")
	check(Profiles.for_spec(adult.spec).cognitionSources.has("orca"),"cognition source is distinct from sensory evidence")
	var target:Dictionary={"spec":{"id":"seal","shape":"seal"},"pos":Vector2(550,300),"vel":Vector2.RIGHT}
	check(Cog.role(0,target)=="attack" and Cog.role(1,target)=="intercept" and Cog.role(2,target)=="drive","distinct role model")
	var willing:Dictionary={"uuid":"willing","health":95.0,"energy":85.0,"stress":10.0,"action":"cruise"}
	var other_member:Dictionary=willing.duplicate(true)
	other_member.uuid="other"
	check(Cog.accepts_invitation(willing,{"affinity":30.0,"familiarity":30.0},2500.0,2500.0),"local cooperative invitation accepted")
	check(not Cog.accepts_invitation(willing,{"rivalry":80.0},2500.0,2500.0),"rivalry refuses invitation")
	check(not Cog.accepts_invitation(willing,{},20000.0,100.0),"better own prey refuses detour")
	check(Cog.accepts_invitation(willing,{},2500.0,INF),"eligible ally without own prey can join")
	var rotation_team:Array[Dictionary]=[willing,other_member]
	var first_roles:Dictionary=Cog.rotating_roles(rotation_team,target,0.0)
	var later_roles:Dictionary=Cog.rotating_roles(rotation_team,target,8.0)
	check(first_roles.size()==2 and first_roles==Cog.rotating_roles(rotation_team,target,7.0),"stable role window")
	check(first_roles.get("other")=="attack" and later_roles.get("willing")=="attack","active attack role rotates")
	rotation_team.reverse()
	check(first_roles==Cog.rotating_roles(rotation_team,target,0.0),"rotation independent of input order")
	willing.energy=20.0
	check(not Cog.accepts_invitation(willing,{},100.0,INF) and Cog.rotating_roles(rotation_team,target,8.0).is_empty(),"fatigue prevents invitation and rotation")
	check(Cog.role_position(adult,target,"drive",22.0)!=Cog.role_position(adult,target,"intercept",22.0),"role-specific steering")
	var mover:Dictionary=adult.duplicate(true)
	mover.action="pursuit"
	var assignment:Dictionary={"role":"drive","leader":"b","target":"prey","position":Vector2(550,300)}
	var pack:Dictionary={"a":{"role":"drive","leader":"b"}}
	check(not cognition.publish_role_motion(mover,assignment,point,point,1.0),"blocked motion not a role receipt")
	check(cognition.publish_role_motion(mover,assignment,point,point+Vector2(5,0),1.0),"committed role movement")
	check(cognition.committed_roles([mover],pack,"other",1.0).drive==0,"different prey cannot reuse role")
	check(cognition.committed_roles([mover],pack,"prey",1.0).drive==1,"matched actual role contribution")
	check(cognition.committed_roles([mover],pack,"prey",1.0).drive==0,"role receipt consumed once")
	var intention=Cog.new()
	var actor:Dictionary=adult.duplicate(true)
	actor.action="cruise"
	var destination:Vector2=point+Vector2(10,0)
	var selected:Dictionary={"position":destination}
	intention._plans["a"]={"position":destination,"until":5.0}
	check(not intention.publish_intent(actor,selected,point,point,1.0,1) and intention.stats().interruptedPlans==1,"blocked intent cancelled without experience")
	intention._plans["a"]={"position":destination,"until":5.0}
	actor.action="escape"
	check(not intention.publish_intent(actor,selected,point,destination,2.0,2) and intention.stats().records==0,"emergency cancels plan")
	actor.action="cruise"
	intention._plans["a"]={"position":destination,"until":5.0}
	check(intention.publish_intent(actor,selected,point,destination,3.0,3) and intention.stats().completedPlans==1 and intention.stats().records==1,"committed arrival learns")
	check(not intention.publish_intent(actor,selected,point,destination,3.0,3) and intention.stats().completedPlans==1,"completed intention consumed once")
	var all_specs:Array=JSON.parse_string(FileAccess.get_file_as_string("res://data/species.json"))
	for spec in all_specs:
		var cfg:Dictionary=Profiles.for_spec(spec)
		check(cfg.version==1 and cfg.evidence=="game_approximation" and cfg.speciesId==spec.id,"versioned catalogue cognitive policy "+str(spec.id))
		var evidence:Dictionary=Profiles.evidence_for_spec(spec)
		check(evidence.speciesId==spec.id and evidence.classification==cfg.classification and evidence.modelEvidence=="game_approximation" and evidence.numericCalibration=="not_empirical" and not evidence.independentReview,"honest scientific scope "+str(spec.id))
		check(evidence.sourceScopes.size()==cfg.cognitionSources.size(),"all references scoped "+str(spec.id))
		for source_id in cfg.cognitionSources:
			check(Profiles.SOURCES.has(source_id) and evidence.sourceScopes.has(source_id),"reference resolved "+str(spec.id))
			check(evidence.sourceScopes.get(source_id) in ["same_species_limited_context","taxonomic_analogy","taxonomic_review_context"],"valid evidence scope "+str(spec.id))
			if evidence.sourceScopes.get(source_id)=="same_species_limited_context":
				check([["orca","orca"],["humpback_whale","humpback"],["sperm_whale","sperm_whale_culture"]].has([spec.id,source_id]),"same species source not extrapolated "+str(spec.id))
		check((evidence.reviewStatus=="no_specific_source")==cfg.cognitionSources.is_empty(),"missing evidence stated "+str(spec.id))
	check(Profiles.source_scopes("blue_whale",["humpback"]).humpback=="taxonomic_analogy","humpback research not generalized as blue whale research")
	check(Profiles.source_scopes("dolphin",["dolphin","dolphin_play","dolphin_cooperation"]).dolphin=="taxonomic_analogy","generic dolphin identity not treated as verified Tursiops")
	check(Profiles.source_scopes("common_octopus",["octopus"]).octopus=="taxonomic_analogy","generic octopus identity not treated as verified Octopus vulgaris")
	check(Profiles.source_scopes("sperm_whale",["sperm_whale_culture"]).sperm_whale_culture=="same_species_limited_context","sperm whale source is species context, not simulated behavior proof")
	check(Profiles.for_spec({"id":"marine_diatoms","shape":"phyto"}).tier=="response_only","non-neural response")
	check(cognition.record(adult,"food",point,1.0,1),"actual receipt")
	check(not cognition.record(adult,"food",point,1.0,1),"duplicate receipt")
	check(not cognition.record(adult,"food",point,4.0,1),"same tick cannot reinforce later")
	check(cognition.record(young,"food",point,1.0,1),"juvenile receipt")
	check(cognition.strength("a","food",region,1.0)>cognition.strength("b","food",region,1.0),"age learning factor")
	for i in range(20):
		cognition.record(adult,"visit",Vector2(-620.0+float(i%8)*320.0,20.0+float(floori(float(i)/8.0))*240.0),2.0+float(i),i+2)
	check(cognition.summary(adult).recordCount<=8,"bounded records")
	var state:Dictionary=cognition.snapshot([adult,young])
	var restored=Cog.new()
	check(restored.restore(state,[adult,young],30.0) and restored.snapshot([adult,young])==state,"experience round trip")
	var wire:Dictionary=JSON.parse_string(JSON.stringify(cognition.wire_snapshot([adult,young],30.0),"",true,true))
	var decoded_wire:Dictionary=Cog.decode_wire_snapshot(wire)
	var wire_diff:String=Cog.snapshot_difference(state,decoded_wire)
	check(wire_diff.is_empty(),"lossless JSON memory precision "+wire_diff)
	var wire_owner=Cog.new()
	check(wire_owner.restore(wire,[adult,young],30.0),"JSON memory restore")
	var decoded_diff:String=Cog.snapshot_difference(decoded_wire,wire_owner.snapshot([adult,young]))
	check(decoded_diff.is_empty(),"decoded values exact "+decoded_diff)
	var fractional=Cog.new()
	check(fractional.record(adult,"visit",point,70.0/30.0,70),"fractional receipt")
	var fraction_source:Dictionary=fractional.snapshot([adult])
	var fraction_wire:Dictionary=fractional.wire_snapshot([adult],70.0/30.0)
	for i in range(20):
		fraction_wire=JSON.parse_string(JSON.stringify(fraction_wire,"",true,true))
	check(Cog.snapshot_difference(fraction_source,Cog.decode_wire_snapshot(fraction_wire)).is_empty(),"fractional binary64 repeated JSON exact")
	var fraction_owner=Cog.new()
	check(fraction_owner.restore(fraction_wire,[adult],70.0/30.0,70),"fractional restore")
	var fraction_key:String=str(fraction_wire.rows.a.keys()[0])
	var corrupt:Dictionary=fraction_wire.duplicate(true)
	corrupt.rows.a[fraction_key].at="ffffffffffffffff"
	check(not fraction_owner.restore(corrupt,[adult],70.0/30.0,70),"nonfinite encoded timestamp rejected")
	corrupt=fraction_wire.duplicate(true)
	corrupt.rows.a[fraction_key].at=Cog.encode_f64(3.0)
	check(not fraction_owner.restore(corrupt,[adult],70.0/30.0,70),"future timestamp rejected")
	corrupt=fraction_wire.duplicate(true)
	corrupt.rows.a[fraction_key].tick="071"
	check(not fraction_owner.restore(corrupt,[adult],70.0/30.0,70),"noncanonical tick rejected")
	corrupt=fraction_wire.duplicate(true)
	corrupt.version=3
	check(not fraction_owner.restore(corrupt,[adult],70.0/30.0,70),"unknown snapshot version rejected")
	check(fraction_owner.snapshot([adult])==fraction_source,"invalid wire cannot change owner")
	check(fraction_owner.restore(fraction_source,[adult],70.0/30.0,70),"legacy V1 numeric snapshot retained")
	var modified:Dictionary=state.duplicate(true)
	var first_key:String=str(modified.rows.a.keys()[0])
	modified.rows.a[first_key].strength=float(modified.rows.a[first_key].strength)*0.99
	check(not Cog.snapshot_difference(state,modified,true).is_empty(),"strength change rejected")
	modified=state.duplicate(true)
	modified.rows.a[first_key].at=float(modified.rows.a[first_key].at)+0.01
	check(not Cog.snapshot_difference(state,modified,true).is_empty(),"timestamp change rejected")
	modified=state.duplicate(true)
	modified.rows.a[first_key].count=int(modified.rows.a[first_key].count)+1
	check(Cog.snapshot_difference(state,modified,true)=="count","integer change rejected")
	modified=state.duplicate(true)
	modified.rows.a.erase(first_key)
	check(Cog.snapshot_difference(state,modified,true)=="record_count","missing record rejected")
	var malformed:Dictionary=state.duplicate(true)
	malformed.rows["unknown"]={}
	check(not restored.restore(malformed,[adult,young],30.0) and restored.snapshot([adult,young])==state,"atomic invalid restore")
	check(not restored.restore(state,[adult,young],30.0,0),"future receipt tick rejected")
	check(restored.restore(null,[adult,young],30.0) and restored.stats().records==0,"legacy empty")
	check(cognition.strength("b","food",region,400.0)==0.0,"expired memory")
	var learning=Cog.new()
	for kind in ["visit","food","danger","team","observed"]:
		for i in range(3):
			check(learning.record(adult,kind,point,10.0+float(i)*3.0,i+10),"consolidation "+kind)
	check(learning.strength("a","food",region,500.0)==0.0,"food does not become stale long-term target")
	check(learning.strength("a","danger",region,3600.0)>0.0,"repeated danger persists")
	check(learning.hunt_cost(adult,{"pos":point},100.0,3600.0)>100.0,"danger experience raises perceived hunt cost")
	check(learning.strength("a","observed",region,90000.0)==0.0,"consolidated experience still expires")
	check(not learning.record(adult,"danger",point,17.0,13),"rapid duplicate reinforcement rejected")
	check(not learning.record(adult,"danger",point,30.0,11),"older tick rejected")
	check(learning.record(adult,"danger",point,90000.0,14),"expired memory restarts")
	check(int(learning.snapshot([adult]).rows.a["danger:"+str(region)].count)==1,"no reinforcement after expiry")
	check(not Profiles.for_spec({"id":"narwhal","shape":"whale"}).cooperation,"no uniform odontocete tactics")
	var pressure=Cog.new()
	var cohort:Array[Dictionary]=[]
	for i in range(200):
		var resident:Dictionary={"uuid":"pressure_"+str(i),"stage":"adult","spec":{"id":"neon_fish","shape":"fish"}}
		cohort.append(resident)
		for j in range(24):
			pressure.record(resident,"visit",Vector2(-620.0+float(j%8)*320.0,20.0+float(floori(float(j)/8.0))*240.0),float(j+1),j+1)
	check(pressure.stats().records==1600 and pressure.stats().residents==200,"synthetic 200-identity bounded memory, not live residents")
	var pressure_state:Dictionary=pressure.snapshot(cohort)
	check(pressure.restore(pressure_state,cohort,25.0,24) and pressure.stats().records==1600,"pressure snapshot restore")
	var sim=Sim.new()
	check(sim.setup(42),"setup")
	var scenes=Scenes.new()
	scenes.start(sim)
	var opening_clock:float=sim.life.clock
	for i in range(120):
		sim.tick()
		if (i+1)%30==0:
			check(sim.life.accumulator==0.0 and sim.life.age_credit==0.0 and sim.life.reproduction_credit==0.0,"settled 30Hz boundary "+str(i+1))
			check(sim.life.clock==opening_clock+float(floori(float(i+1)/30.0)),"exact life step count "+str(i+1))
	check(sim.cognition.stats().records<=sim.creatures.size()*8 and sim.cognition.stats().decisions<=16,"live budget")
	# Use the same full-precision serializer as persistence.gd. A value
	# immediately below 1.0 must not round into an invalid partial clock.
	var captured:Dictionary=Snapshot.capture(sim,scenes)
	var raw:Dictionary=JSON.parse_string(JSON.stringify(captured,"",true,true))
	check(raw.life.accumulator==0.0 and captured.life.accumulator==0.0,"production serializer preserves settled clock")
	var copy=Sim.new()
	var diagnostic:Dictionary={}
	check(copy.setup(42,false),"restore target setup")
	var restored_live:bool=Snapshot.restore(copy,raw,diagnostic)
	check(restored_live,"live snapshot "+str(diagnostic.get("reason","")))
	if restored_live:
		var source_memory:Dictionary=sim.cognition.snapshot(sim.creatures)
		var decoded_memory:Dictionary=Cog.decode_wire_snapshot(raw.cognition)
		var actual_memory:Dictionary=copy.cognition.snapshot(copy.creatures)
		var json_difference:String=Cog.snapshot_difference(source_memory,decoded_memory)
		var owner_difference:String=Cog.snapshot_difference(decoded_memory,actual_memory)
		check(json_difference.is_empty(),"persisted JSON precision "+json_difference)
		check(owner_difference.is_empty(),"persisted owner "+owner_difference)
		var persisted_count:int=0
		for records in decoded_memory.rows.values():
			persisted_count+=records.size()
		check(int(copy.cognition.stats().records)==persisted_count,"persisted owner record count")
		var before:Dictionary=copy.cognition.snapshot(copy.creatures)
		var invalid_clock:Dictionary=raw.duplicate(true)
		invalid_clock.life.accumulator=1.0
		check(not Snapshot.restore(copy,invalid_clock,diagnostic) and diagnostic.get("reason")=="life_clock_12","strict restore rejects uncommitted whole second")
		check(copy.cognition.snapshot(copy.creatures)==before,"invalid clock cannot overwrite live world")
		var bad:Dictionary=raw.duplicate(true)
		bad.cognition.rows["unknown"]={}
		check(not Snapshot.restore(copy,bad,diagnostic) and str(diagnostic.get("reason","")).begins_with("cognition_"),"precise rejection at cognition boundary")
		check(copy.cognition.snapshot(copy.creatures)==before,"failed candidate cannot overwrite live cognition")
		var old:Dictionary=raw.duplicate(true)
		old.erase("cognition")
		check(Snapshot.restore(copy,old,diagnostic) and copy.cognition.stats().records==0,"legacy snapshot does not inherit memory")
	hidden_air_case()
	refuge_priority_case()
	predator_escape_priority_case()
	world_memory_isolation_case()
	visitor_cognition_isolation_case()
	social_repair_and_rejoin_case()
	defeated_hunt_case()
	witnessed_food_case()
	memory_cleanup_case()
	cognition_removal_case()
	memory_saturation_case()
	memory_lifecycle_30_day_case()
	octopus_inspection_tick_case()
	loose_object_transaction_case()
	loose_object_tick_case()
	guard_priority_case()
	group_defense_case()
	individual_decision_case()
	matched_utility_replay_case()
	reciprocal_play_case()
	autonomous_play_tick_case()
	parent_guidance_case()
	autonomous_parent_teaching_case()
	orca_ecotype_case()
	durable_orca_population_case()
	cooperative_capture_case()
	OS.set_environment("NEONOCEAN_COGNITION","0")
	check(not cognition.enabled() and not cognition.record(adult,"food",point,50.0,50),"explicit diagnostic opt-out")
	OS.unset_environment("NEONOCEAN_COGNITION")
	print("COGNITION runtime: ","FAIL" if failed else "PASS")
	quit(1 if failed else 0)
