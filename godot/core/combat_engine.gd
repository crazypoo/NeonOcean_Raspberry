extends RefCounted
const Vitals=preload("res://core/vital_state.gd")
const Health=preload("res://core/health_history.gd")
## Arcade encounters. Goals are transient; retreat deadlines live in saved individuals.
const Life=preload("res://core/life_engine.gd")
const FoodWeb=preload("res://core/food_web.gd")
const Rendezvous=preload("res://core/shared_rendezvous.gd")
const LARGE=["whale","humpback","sperm","pilot","orca","shark"]
const WHALES=["whale","humpback","sperm"]
var intensity:int=2
var encounter_clock:float=0.0
var goals:Dictionary={}
var strikes:int=0
var defenses:int=0
var interventions:int=0
func reset() -> void:
	encounter_clock=0.0
	goals.clear()
	strikes=0
	defenses=0
	interventions=0
func clear_goals() -> void:
	goals.clear()
func recovering(c:Dictionary,clock:float) -> bool:
	return float(c.get("combat_recover_until",0.0))>clock
func attack_interval() -> float:
	return [10.0,8.0,5.0,3.5][intensity]
func is_large_encounter(a:Dictionary,b:Dictionary) -> bool:
	return (a.spec.shape in LARGE and b.spec.shape in LARGE) or is_turtle_encounter(a,b)
func is_turtle_encounter(a:Dictionary,b:Dictionary) -> bool:
	return a.spec.id=="orca" and b.spec.shape=="turtle"
func requires_pack(a:Dictionary,b:Dictionary) -> bool:
	return a.spec.id=="orca" and b.spec.shape in WHALES and b.stage!="juvenile"
func power(c:Dictionary) -> float:
	return float(c.spec.scale)*Life.size_factor(c)*maxf(0.2,float(c.health)/100.0)*maxf(0.3,float(c.energy)/100.0)*(0.8+float(c.genome.boldness)*0.4)*float(c.spec.get("combat",{}).get("powerFactor",1.0))
func can_target(a:Dictionary,b:Dictionary,live:Dictionary) -> bool:
	if is_turtle_encounter(a,b):
		return float(a.health)>=40.0 and float(a.energy)>=30.0 and not recovering(b, encounter_clock)
	if a.spec.id!="orca" or not b.spec.shape in LARGE:
		return true
	if a.health<40.0 or a.energy<30.0:
		return false
	if not requires_pack(a,b):
		return true
	for ally in live.values():
		if ally.uuid!=a.uuid and ally.spec.id=="orca" and ally.stage=="adult" and float(ally.energy)>=30.0 and float(ally.health)>=50.0 and float(ally.satiety)<90.0 and ally.pos.distance_squared_to(a.pos)<67600.0:
			if power(a)+power(ally)>=power(b)*0.85:
				return true
	return false
func attack_damage(a:Dictionary,b:Dictionary,team:int) -> float:
	var ratio:=power(a)*sqrt(float(team))/maxf(0.2,power(b))
	if is_turtle_encounter(a,b):
		# Shell reduces the damage of a single encounter; pack multiplier is applied by ecology.
		return clampf(9.0*ratio*[0.0,0.65,1.0,1.3][intensity],3.0,15.0)
	return clampf(20.0*ratio*[0.0,0.65,1.0,1.3][intensity],7.0,38.0)
func goal(c:Dictionary,live:Dictionary,clock:float) -> Dictionary:
	if recovering(c,clock):
		var target:Vector2=c.get("combat_retreat_pos",c.pos)
		return {"pos":target,"action":"combat_retreat" if c.pos.distance_squared_to(target)>1600.0 else "combat_rest"}
	var g:Dictionary=goals.get(c.uuid,{})
	if g.is_empty():
		return {}
	var other:Dictionary=live.get(g.target,{})
	if other.is_empty():
		return {}
	return {"pos":g.get("position",other.pos),"action":g.action}
# Advanced protection must respond to a current viable encounter, not
# merely a species label. Existing legacy combat remains available.
func perceived_threat(sim,defender:Dictionary,attacker:Dictionary,victim:Dictionary,eco) -> bool:
	if sim==null or not sim.cognition.enabled() or not sim.micro_runtime.enabled:
		return true
	if attacker.is_empty() or victim.is_empty() or float(attacker.get("health",0.0))<=0.0 or float(victim.get("health",0.0))<=0.0 or not eco.eligible_encounter(attacker,victim):
		return false
	return sim.cognition.guard_ready(defender) and not sim.habitat_refuges.has(defender.uuid) and sim.micro_runtime.frame_current(sim) and sim.micro_runtime.can_detect(sim,defender,attacker)

func plan(live:Dictionary,eco,sim=null) -> void:
	var orcas:Array[Dictionary]=[]
	for c in live.values():
		if c.spec.id=="orca":
			orcas.append(c)
	for c in live.values():
		var shape:String=c.spec.shape
		if shape not in ["whale","humpback","pilot","sperm","shark"] or c.stage=="juvenile" or recovering(c,eco.clock) or float(c.energy)<28.0 or float(c.health)<35.0:
			continue
		var best:Dictionary={}
		var distance:float=48400.0
		var intended:=Rendezvous.target(c,"defense",eco.clock,live,sim!=null and sim.life.mode=="natural" and eco.predation_enabled and eco.environment_enabled)
		for orca in orcas:
			if recovering(orca,eco.clock) or not eco.runtime_region_pair(c.spec,orca.spec):
				continue
			var victim:Dictionary=live.get(eco.hunt_targets.get(orca.uuid,""),{})
			var direct:bool=not victim.is_empty() and victim.uuid==c.uuid
			var defending_young:bool=not victim.is_empty() and victim.parents.has(c.uuid)
			var group_defense:bool=false
			if c.spec.id=="sperm_whale" and not victim.is_empty() and victim.spec.id=="sperm_whale" and victim.pos.distance_squared_to(c.pos)<40000.0:
				group_defense=true
			var rescue:bool=c.spec.id=="humpback_whale" and not victim.is_empty() and victim.spec.shape in ["seal","whale","humpback","sperm","pilot","shark"]
			var mob:bool=false
			if FoodWeb.DEFENSE.get(c.spec.id,[]).has(orca.spec.id) and c.spec.id=="pilot_whale" and (intensity>=2 or direct):
				for ally in live.values():
					if ally.uuid!=c.uuid and ally.spec.id=="pilot_whale" and float(ally.energy)>30.0 and ally.pos.distance_squared_to(c.pos)<40000.0:
						mob=true
						break
			var d:float=c.pos.distance_squared_to(orca.pos)
			if d>=48400.0:
				continue
			if orca.uuid==intended and not victim.is_empty() and c.sharedRendezvous.get("victim")==victim.uuid:
				d*=Rendezvous.prefer(c,"defense",orca.uuid)
			if d<distance and (direct or defending_young or rescue or mob or group_defense) and perceived_threat(sim,c,orca,victim,eco):
				best=orca
				distance=d
		if not best.is_empty():
			goals[c.uuid]={"target":best.uuid,"action":"intervene" if shape in ["humpback","pilot"] else "defend"}
			if sim!=null and sim.cognition.enabled() and sim.micro_runtime.enabled:
				goals[c.uuid]["protected"]=str(eco.hunt_targets.get(best.uuid,""))
			# Sperm whales converge near an attacked pod member, facing the threat.
			if shape=="sperm":
				var protected_whale:Dictionary=live.get(eco.hunt_targets.get(best.uuid,""),{})
				if not protected_whale.is_empty() and protected_whale.spec.id=="sperm_whale" and protected_whale.uuid!=c.uuid:
					var toward:Vector2=(best.pos-protected_whale.pos).normalized()
					var flank:float=-1.0 if int(c.id)%2==0 else 1.0
					goals[c.uuid].position=protected_whale.pos+toward*25.0+toward.orthogonal()*flank*38.0
	# Authored group defense: respond only to an actual nearby attack on a
	# related juvenile or a conspecific, never search for arbitrary targets.
	for defender in live.values():
		var policy:Dictionary=defender.spec.get("combat",{})
		if not bool(policy.get("defendGroup",false)) or goals.has(defender.uuid) or defender.stage!="adult" or recovering(defender,eco.clock) or float(defender.energy)<30.0 or float(defender.health)<50.0:
			continue
		var best:Dictionary={}
		var distance:float=32400.0
		for attacker_id in eco.hunt_targets:
			var attacker:Dictionary=live.get(attacker_id,{})
			var victim:Dictionary=live.get(eco.hunt_targets[attacker_id],{})
			if attacker.is_empty() or victim.is_empty() or defender.uuid in [attacker.uuid,victim.uuid] or attacker.spec.id==defender.spec.id or victim.spec.id!=defender.spec.id or recovering(attacker,eco.clock):
				continue
			if not eco.runtime_region_pair(defender.spec,attacker.spec) or not eco.runtime_region_pair(defender.spec,victim.spec) or not eco.eats(attacker,victim):
				continue
			if victim.stage!="juvenile" and not bool(defender.spec.school):
				continue
			if victim.stage=="juvenile" and not victim.parents.has(defender.uuid) and not bool(defender.spec.school):
				continue
			if defender.pos.distance_squared_to(victim.pos)>22500.0:
				continue
			var d:float=defender.pos.distance_squared_to(attacker.pos)
			if d<distance and perceived_threat(sim,defender,attacker,victim,eco):
				best=attacker
				distance=d
		if not best.is_empty():
			goals[defender.uuid]={"target":best.uuid,"action":"defend"}
			if sim!=null and sim.cognition.enabled() and sim.micro_runtime.enabled:
				goals[defender.uuid]["protected"]=str(eco.hunt_targets.get(best.uuid,""))
# A remote strike is represented by a committed intent, never by a
# fabricated local predator. Select actual defenders on this owner only.
# This is a bounded protective-interception model, not a remote hit.
func shared_guard_members(victim:Dictionary,live:Dictionary,eco,sim=null) -> Array[Dictionary]:
	var candidates:Array[Dictionary]=[]
	if intensity<=0:
		return candidates
	for c in live.values():
		if c.uuid==victim.uuid or c.stage!="adult" or not c.pos.is_finite() or c.get("protected",false) or c.get("favorite",false) or not str(c.get("companion_name","")).is_empty() or c.get("brooding",false) or c.get("environment_risk",false) or c.get("air_risk",false) or recovering(c,eco.clock) or float(c.get("combat_strike_until",0.0))>eco.clock or float(c.health)<55.0 or float(c.energy)<35.0:
			continue
		if c.action in ["escape","surface","combat_retreat","combat_rest","retreat","pursuit","courtship"] or not eco.runtime_region_pair(c.spec,victim.spec):
			continue
		var rescue:bool=c.spec.id=="humpback_whale" and FoodWeb.DEFENSE.get(c.spec.id,[]).has("orca") and victim.spec.shape=="seal"
		var group_defense:bool=c.spec.id==victim.spec.id and bool(c.spec.get("combat",{}).get("defendGroup",false)) and bool(c.spec.get("school",false))
		if not rescue and not group_defense:
			continue
		var reach:float=clampf(30.0+float(c.spec.scale)*20.0,30.0,95.0)
		if c.pos.distance_squared_to(victim.pos)>reach*reach:
			continue
		if sim!=null and sim.cognition.enabled() and sim.micro_runtime.enabled:
			# A defender may respond to the local prey, not an imaginary
			# remote perception target.
			if not sim.cognition.guard_ready(c) or sim.habitat_refuges.has(c.uuid) or not sim.micro_runtime.frame_current(sim) or not sim.micro_runtime.can_detect(sim,c,victim) or not sim.micro_runtime.allow_contact(c,victim,reach):
				continue
		candidates.append(c)
	candidates.sort_custom(func(a:Dictionary,b:Dictionary)->bool:
		var x:float=power(a)
		var y:float=power(b)
		return x>y or (x==y and str(a.uuid)<str(b.uuid)))
	if candidates.size()>3:
		candidates.resize(3)
	return candidates

func shared_guard_factor(members:Array[Dictionary]) -> float:
	# Preserve nonzero damage and cap the combined reduction at 65%.
	var reduction:float=0.0
	for member in members:
		reduction+=clampf(power(member)*0.18,0.08,0.30)
	return 1.0-minf(0.65,reduction)

func publish_shared_guards(members:Array[Dictionary],closing:Dictionary,clock:float) -> Array[String]:
	# Native has already paid every defender in the same strike transaction.
	var paid:Array[String]=[]
	for member in members:
		member.energy=float(closing[member.uuid])
		member.combat_strike_until=clock+attack_interval()
		paid.append(str(member.uuid))
		defenses+=1
		if member.spec.id=="humpback_whale":
			interventions+=1
	return paid

func commit_shared_guards(sim,members:Array[Dictionary],clock:float) -> Array[String]:
	var paid:Array[String]=[]
	for member in members:
		var before:float=float(member.energy)
		Vitals.adjust(member,Vitals.ENERGY,-5.0,sim.vitals_kernel)
		if not is_equal_approx(float(member.energy),before-5.0):
			sim.lifecycle_fault=true
			return paid
		member.combat_strike_until=clock+attack_interval()
		paid.append(str(member.uuid))
		defenses+=1
		if member.spec.id=="humpback_whale":
			interventions+=1
	return paid

func retreat(c:Dictionary,attacker:Dictionary,clock:float) -> void:
	var delta:Vector2=c.pos-attacker.pos
	if delta.length_squared()<1.0:
		delta=Vector2(1,0)
	var dest:Vector2=c.pos+delta.normalized()*220.0
	dest.x=clampf(dest.x,20.0,1260.0)
	dest.y=clampf(dest.y,float(c.spec.min_y),float(c.spec.max_y))
	c.combat_retreat_pos=dest
	c.combat_recover_until=clock+10.0
func resolve(sim,live:Dictionary,eco) -> void:
	for uid in goals.keys():
		var defender:Dictionary=live.get(uid,{})
		var g:Dictionary=goals[uid]
		var attacker:Dictionary=live.get(g.target,{})
		if defender.is_empty() or attacker.is_empty() or recovering(attacker,eco.clock) or float(defender.get("combat_strike_until",0.0))>eco.clock:
			continue
		if g.has("protected"):
			var victim:Dictionary=live.get(g.protected,{})
			if eco.hunt_targets.get(attacker.uuid,"")!=g.protected or not perceived_threat(sim,defender,attacker,victim,eco):
				goals.erase(uid)
				continue
		var reach:=30.0+float(defender.spec.scale)*20.0
		if g.has("protected") and not sim.micro_runtime.allow_contact(defender,attacker,reach):
			continue
		if defender.pos.distance_squared_to(attacker.pos)>reach*reach:
			continue
		var damage:=clampf(12.0*power(defender)/maxf(0.2,power(attacker))*[0.0,0.65,1.0,1.3][intensity],4.0,22.0)
		var defeated_target:String=str(eco.hunt_targets.get(attacker.uuid,""))
		var health_before:float=float(attacker.health)
		Health.injury(attacker,"combat",damage,0.0 if sim.life.natural_death and not attacker.protected else 1.0,sim.vitals_kernel)
		Vitals.adjust(attacker,Vitals.STRESS,12.0,sim.vitals_kernel)
		Vitals.adjust(defender,Vitals.ENERGY,-5.0,sim.vitals_kernel)
		defender.combat_strike_until=eco.clock+attack_interval()
		retreat(attacker,defender,eco.clock)
		eco.hunt_targets.erase(attacker.uuid)
		eco.pack_targets.erase(attacker.uuid)
		eco.hunt_cooldown[attacker.uuid]=eco.clock+10.0
		if not sim.lifecycle_fault and sim.micro_runtime.enabled:
			sim.cognition.record_defeated_hunt(attacker,defeated_target,health_before,sim.cognition.clock_for(sim),sim.decision_tick)
		goals.erase(uid)
		defenses+=1
		if g.action=="intervene":
			interventions+=1
		eco.social.observe(defender,attacker,"rival",eco.clock,defender.uuid)
		var extra:Dictionary={"target":attacker.uuid}
		var hint:Variant=defender.get("sharedRendezvous")
		if not sim.lifecycle_fault and hint is Dictionary and hint.get("kind")=="defense" and hint.get("victim")==defeated_target:
			var encounter:=Rendezvous.complete(defender,"defense",str(attacker.uuid),eco.clock,live,sim.life.mode=="natural" and eco.predation_enabled and eco.environment_enabled)
			if not encounter.is_empty():
				encounter["sharedOutcome"]="defended"
				extra.merge(encounter)
		sim.life.emit(sim,"creature.eco.defense",defender,"Drive off!" if g.action=="intervene" else "Tail strike!",extra)
		sim.life.emit(sim,"creature.eco.combat_retreat",attacker,"Retreat!",{"target":defender.uuid})
func record_strike(sim,a:Dictionary,b:Dictionary,team:int,clock:float) -> void:
	strikes+=1
	sim.life.emit(sim,"creature.eco.strike",a,"Pack attack!" if team>1 else "Strike!",{"target":b.uuid,"team":team})
	if float(b.health)>0.0 and (is_turtle_encounter(a,b) or float(b.health)<45.0 or float(b.energy)<25.0):
		retreat(b,a,clock)
