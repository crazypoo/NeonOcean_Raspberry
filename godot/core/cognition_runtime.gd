extends RefCounted
## Single per-world owner of bounded experience only. No resource, life,
## relationship, target identity, RNG, or movement transaction is owned here.
const Profiles=preload("res://core/cognition_profiles.gd")
const Regions=preload("res://core/region_index.gd")
const Micro=preload("res://core/microhabitat_v1.gd")
const Planner=preload("res://core/cognition_planner.gd")
const MAX_RESIDENTS:int=1000
const MAX_RECORDS:int=8
const MAX_DECISIONS:int=16
const MAX_CANDIDATES:int=5
const MAX_SOCIAL_OBSERVATIONS:int=16
const MAX_TICK:int=9007199254740990
const TTL:float=300.0
const LONG_TTL:float=86400.0
const REINFORCEMENT_THRESHOLD:int=3
const MIN_REINFORCEMENT_GAP:float=2.0
const TECHNIQUES:Array[String]=["orca_fish_attack","orca_fish_drive","orca_fish_intercept","orca_mammal_attack","orca_mammal_drive","orca_mammal_intercept","orca_shark_attack","orca_shark_drive","orca_shark_intercept"]
const KINDS:Array[String]=["visit","food","danger","team","observed","orca_fish_attack","orca_fish_drive","orca_fish_intercept","orca_mammal_attack","orca_mammal_drive","orca_mammal_intercept","orca_shark_attack","orca_shark_drive","orca_shark_intercept"]
var _technique_practice:int=0
var _technique_observations:int=0
var _technique_reassignments:int=0
var _memory:Dictionary={}
var _plans:Dictionary={}
var _role_motion:Dictionary={}
var _scene_epoch:int=-1
var _role_commits:int=0
var _tick:int=0
var _clock:float=0.0
var _remaining:int=MAX_DECISIONS
var _evaluated:int=0
var _fallbacks:int=0
var _social_remaining:int=MAX_SOCIAL_OBSERVATIONS
var _planner_nodes:int=0
var _plan_completed:int=0
var _plan_interrupted:int=0
var _object_inspections:int=0
var _play_motion:Dictionary={}
var _play_pairs:int=0
var _parent_observations:int=0
var _parent_guides:int=0
var _guide_previous:Dictionary={}
var _guide_motion:Dictionary={}
var _guide_follow_receipts:Dictionary={}
var _parent_follow_steps:int=0
var _guided_feed_links:Dictionary={}
var _guided_observations:int=0
const GUIDE_FEED_WINDOW:float=10.0
var _defeated_hunts:int=0
const MAX_PLAY_CHECKS:int=4
const MAX_OBJECT_CHECKS:int=8
var _record_count:int=0
var _revision:int=0

func enabled() -> bool:
	return OS.get_environment("NEONOCEAN_COGNITION")!="0"

func clear() -> void:
	_memory.clear()
	_plans.clear()
	_role_motion.clear()
	_scene_epoch=-1
	_role_commits=0
	_tick=0
	_clock=0.0
	_revision=0
	_record_count=0
	_remaining=MAX_DECISIONS
	_evaluated=0
	_fallbacks=0
	_social_remaining=MAX_SOCIAL_OBSERVATIONS
	_planner_nodes=0
	_plan_completed=0
	_plan_interrupted=0
	_object_inspections=0
	_play_motion.clear()
	_play_pairs=0
	_parent_observations=0
	_parent_guides=0
	_guide_previous.clear()
	_guide_motion.clear()
	_guide_follow_receipts.clear()
	_parent_follow_steps=0
	_guided_feed_links.clear()
	_guided_observations=0
	_defeated_hunts=0
	_technique_practice=0
	_technique_observations=0
	_technique_reassignments=0

static func clock_for(sim) -> float:
	return maxf(float(sim.elapsed),float(sim.ecology.clock))

func begin_tick(sim) -> void:
	_tick=int(sim.decision_tick)
	_guide_previous=_guide_motion
	_guide_motion={}
	_guide_follow_receipts.clear()
	_play_motion.clear()
	_clock=clock_for(sim)
	_remaining=MAX_DECISIONS
	_evaluated=0
	_fallbacks=0
	_social_remaining=MAX_SOCIAL_OBSERVATIONS
	_planner_nodes=0
	var epoch:int=sim.micro_runtime.scene_epoch()
	if epoch!=_scene_epoch:
		_plans.clear()
		_role_motion.clear()
		_scene_epoch=epoch
		_guide_previous.clear()
		_guided_feed_links.clear()
	if not enabled():
		_plans.clear()
		_role_motion.clear()
		_guide_previous.clear()
		_guided_feed_links.clear()
		return
	# Bounded transient links only. No persisted lesson or private memory copy.
	for uid in _guided_feed_links.keys():
		if _clock>float(_guided_feed_links[uid].until):
			_guided_feed_links.erase(uid)
	if _tick%30==0:
		prune_expired(sim.creatures,_clock)

# Use only after the existing lifecycle owner commits removal/death.
# No changes to lineage, population, resource or social ownership.
func forget_resident(uid:String) -> void:
	if _memory.has(uid):
		_record_count-=int(_memory[uid].size())
		_memory.erase(uid)
		_revision+=1
	interrupt(uid)
	for owner in _plans.keys():
		if str(_plans[owner].get("peer",""))==uid:
			interrupt(str(owner))
	for table in [_guide_previous,_guide_motion,_play_motion,_guided_feed_links,_role_motion]:
		for owner in table.keys():
			var receipt:Dictionary=table[owner]
			if owner==uid or str(receipt.get("peer",""))==uid or str(receipt.get("teacher",""))==uid or str(receipt.get("target",""))==uid or str(receipt.get("leader",""))==uid:
				table.erase(owner)
	_guide_follow_receipts.erase(uid)

func prune_expired(creatures:Array,now:float) -> void:
	if not number(now,0.0,1.0e12):
		return
	var live:Dictionary={}
	for c in creatures:
		live[str(c.uuid)]=true
	for uid in _memory.keys():
		if not live.has(uid):
			forget_resident(str(uid))
			continue
		var records:Dictionary=_memory[uid]
		for key in records.keys():
			if now-float(records[key].at)>retention(records[key]):
				records.erase(key)
				_record_count-=1
				_revision+=1
		if records.is_empty():
			_memory.erase(uid)
	for uid in _plans.keys():
		var plan:Dictionary=_plans[uid]
		var peer:String=str(plan.get("peer",""))
		if not live.has(uid) or (not peer.is_empty() and not live.has(peer)) or float(plan.until)<now:
			interrupt(str(uid))
	for uid in _role_motion.keys():
		var receipt:Dictionary=_role_motion[uid]
		if not live.has(uid) or not live.has(str(receipt.target)) or not live.has(str(receipt.leader)) or now-float(receipt.at)>1.0:
			_role_motion.erase(uid)
	for uid in _guided_feed_links.keys():
		var link:Dictionary=_guided_feed_links[uid]
		if not live.has(uid) or not live.has(str(link.teacher)) or now>float(link.until):
			_guided_feed_links.erase(uid)

# Explicit diagnostic reduced-cadence boundary. No new perception frame,
# no decision quota refresh and no synthetic movement/learning receipts.
func maintain_without_motion(creatures:Array,now:float) -> void:
	_plans.clear()
	_role_motion.clear()
	_guide_previous.clear()
	_guide_motion.clear()
	_guide_follow_receipts.clear()
	_guided_feed_links.clear()
	_play_motion.clear()
	prune_expired(creatures,now)

static func number(v:Variant,lo:float,hi:float) -> bool:
	return (v is int or v is float) and is_finite(float(v)) and float(v)>=lo and float(v)<=hi

# Consolidated summary remains in the original eight-record budget and
# schema. Food location is always short-lived; repeated experiences in
# other categories can persist for up to a simulated day.
static func retention(row:Dictionary) -> float:
	if str(row.get("kind",""))!="food" and int(row.get("count",0))>=REINFORCEMENT_THRESHOLD:
		return LONG_TTL
	return TTL

static func effective_strength(row:Dictionary,now:float) -> float:
	if row.is_empty() or now<float(row.at):
		return 0.0
	return float(row.strength)*clampf(1.0-(now-float(row.at))/retention(row),0.0,1.0)

static func key_for(kind:String,region:int) -> String:
	return kind+":"+str(region)

# One committed receipt per kind/region/tick. No learning from speculative plans.
func can_record(c:Dictionary,kind:String,p:Vector2,now:float,tick:int) -> bool:
	if not enabled() or not KINDS.has(kind) or not number(now,0.0,1.0e12) or tick<0 or tick>MAX_TICK or not Micro.in_world(p):
		return false
	var uid:String=str(c.get("uuid",""))
	if uid.is_empty() or uid.length()>64 or Profiles.for_spec(c.spec).tier=="response_only" or (kind in TECHNIQUES and c.spec.get("id","")!="orca"):
		return false
	if not _memory.has(uid) and _memory.size()>=MAX_RESIDENTS:
		return false
	var region:int=Regions.cell(p)
	var key:String=key_for(kind,region)
	var records:Dictionary=_memory.get(uid,{})
	var previous:Dictionary=records.get(key,{})
	if not previous.is_empty() and (tick<=int(previous.tick) or now-float(previous.at)<MIN_REINFORCEMENT_GAP):
		return false
	return true

func record(c:Dictionary,kind:String,p:Vector2,now:float,tick:int) -> bool:
	if not can_record(c,kind,p,now,tick):
		return false
	var uid:String=str(c.uuid)
	var region:int=Regions.cell(p)
	var key:String=key_for(kind,region)
	var records:Dictionary=_memory.get(uid,{})
	var previous:Dictionary=records.get(key,{})
	if previous.is_empty() and records.size()>=MAX_RECORDS:
		var oldest:String=""
		var stamp:float=INF
		for existing in records:
			# Prefer expired/weak short memories over consolidated experience.
			var priority:float=effective_strength(records[existing],now)*1000.0+minf(1.0,float(records[existing].count)/255.0)
			if priority<stamp or (priority==stamp and (oldest.is_empty() or str(existing)<oldest)):
				oldest=str(existing)
				stamp=priority
		records.erase(oldest)
		_record_count-=1
	var age_factor:float=0.5 if c.get("stage","")=="juvenile" else 1.0
	var prior:float=effective_strength(previous,now)
	var count:int=1 if prior<=0.0 else mini(255,int(previous.get("count",0))+1)
	records[key]={"kind":kind,"region":region,"at":now,"tick":tick,"count":count,"strength":clampf(prior+0.15*age_factor,0.0,1.0)}
	if previous.is_empty():
		_record_count+=1
	_memory[uid]=records
	_revision+=1
	return true

func strength(uid:String,kind:String,region:int,now:float) -> float:
	var records:Dictionary=_memory.get(uid,{})
	var row:Dictionary=records.get(key_for(kind,region),{})
	return effective_strength(row,now)

# Read-only stable individual difference, separate from inherited genome.
static func curiosity(c:Dictionary) -> float:
	return 0.25+float(posmod(hash(str(c.get("uuid",""))),501))/1000.0

# Only offer safe discretionary cruise adjustments. The existing MICRO
# planner, vital priorities, habitat bounds and native movement fence win.
# Lightweight models use a direct local candidate, never a general search.
static func inspection_policy(profile:Dictionary,distance:float) -> Dictionary:
	if not is_finite(distance) or distance<0.0 or not bool(profile.get("exploration",false)):
		return {}
	if profile.get("tier") in ["advanced","independent","social"]:
		return Planner.inspect_plan(distance)
	return {"steps":["approach","inspect"],"cost":distance/36.0+0.1,"expanded":0}

# Select at most one currently visible, non-living surface for inspection.
# This is a 2D approach-and-inspect proxy, not manipulation of an object.
# Fixed rocks/shells remain authoritative immutable scene features.
static func object_candidate(layout:Dictionary,p:Vector2,heading:Vector2,body:float,band:Vector2,rotation:int) -> Dictionary:
	var features:Array=layout.get("features",[])
	if features.is_empty() or not p.is_finite() or not heading.is_finite() or not is_finite(body) or body<0.0:
		return {}
	var direction:Vector2=heading.normalized() if heading.length_squared()>0.01 else Vector2.RIGHT
	var start:int=posmod(rotation,features.size())
	for i in range(mini(MAX_OBJECT_CHECKS,features.size())):
		var feature:Dictionary=features[(start+i)%features.size()]
		if feature.kind not in ["rock","shell"]:
			continue
		var center:Vector2=feature.center
		var delta:Vector2=center-p
		var distance:float=delta.length()
		if distance<=0.01 or distance>96.0 or direction.dot(delta/distance)<0.0:
			continue
		var stand_off:float=float(feature.footprint)+body+4.0
		var target:Vector2=center-delta/distance*stand_off
		if distance<=stand_off+6.0 or p.distance_to(target)>60.0 or target.y<band.x or target.y>band.y or not Micro.in_world(target) or not Micro.reachable(layout,p,target,body):
			continue
		return {"position":target,"kind":"object_inspect","featureId":str(feature.id)}
	return {}

# Check identity and the original stand-off geometry after scene edits.
# This remains inspection of a fixed feature, not a movable physical object.
static func inspection_target_valid(layout:Dictionary,feature_id:String,target:Vector2,body:float) -> bool:
	if feature_id.is_empty() or not target.is_finite() or not is_finite(body) or body<0.0:
		return false
	for feature in layout.get("features",[]):
		if str(feature.id)!=feature_id:
			continue
		if feature.kind not in ["rock","shell"]:
			return false
		var expected:float=float(feature.footprint)+body+4.0
		return absf(Vector2(feature.center).distance_to(target)-expected)<=0.1
	return false

# Bounded habits favour familiar *safe* regions after consolidation, while
# novelty declines with repeated visits. No habit can override risk fences.
func exploration_components(uid:String,c:Dictionary,region:int,now:float,cost:float,object_bonus:float=0.0) -> Dictionary:
	var familiarity:float=strength(uid,"visit",region,now)
	var risk:float=strength(uid,"danger",region,now)
	var food:float=strength(uid,"food",region,now)
	var observed:float=strength(uid,"observed",region,now)
	var memory:Dictionary=_memory.get(uid,{}).get(key_for("visit",region),{})
	var habit:float=familiarity if int(memory.get("count",0))>=REINFORCEMENT_THRESHOLD else 0.0
	var curiosity_value:float=curiosity(c)
	var caution:float=1.0-curiosity_value
	var novelty_term:float=curiosity_value*(1.0-familiarity)
	var risk_term:float=-0.8*risk
	var food_term:float=0.1*food
	var observed_term:float=0.08*observed
	var habit_term:float=0.2*caution*habit
	var path_term:float=-0.10*cost
	var bonus_term:float=object_bonus*(1.0-familiarity)
	return {"curiosity":curiosity_value,"novelty":1.0-familiarity,"risk":risk,"food":food,"observed":observed,"cost":cost,"noveltyTerm":novelty_term,"riskTerm":risk_term,"foodTerm":food_term,"observedTerm":observed_term,"habitTerm":habit_term,"pathTerm":path_term,"bonusTerm":bonus_term,"utility":novelty_term+risk_term+food_term+observed_term+habit_term+path_term+bonus_term}

func exploration_score(uid:String,c:Dictionary,region:int,now:float,cost:float,object_bonus:float=0.0) -> float:
	return float(exploration_components(uid,c,region,now,cost,object_bonus).utility)

# Discretionary movement spends an estimated utility cost, not actual energy.
# Rest/ordinary steering is the zero incremental-cost alternative. The
# authoritative life/vitals owner remains responsible for physical debits.
static func discretionary_energy_cost(energy:float,distance:float) -> float:
	if not is_finite(energy) or not is_finite(distance) or distance<0.0:
		return INF
	var reserve:float=clampf((energy-55.0)/45.0,0.0,1.0)
	return clampf(distance/36.0,0.0,2.0)*lerpf(0.24,0.02,reserve)

static func inspection_visibility(sample:Dictionary) -> bool:
	# MICRO light is normalized 0..1; turbidity is an index 1..2.
	return not sample.is_empty() and float(sample.get("lightIndex",0.0))>=0.2 and float(sample.get("turbidityProxy",2.0))<=1.6

static func play_ready(c:Dictionary) -> bool:
	return bool(Profiles.for_spec(c.spec).peerPlay) and c.get("stage","")=="juvenile" and float(c.get("health",0.0))>=85.0 and float(c.get("energy",0.0))>=75.0 and float(c.get("satiety",0.0))>=80.0 and float(c.get("stress",100.0))<=20.0 and not bool(c.get("resting",false)) and not bool(c.get("environment_risk",false)) and not bool(c.get("air_risk",false)) and c.get("action","")=="cruise"

# Local optional peer-play intent, derived from actual visible familiar
# juvenile conspecifics. Neither participant is forced into the other's plan.
func peer_candidate(sim,c:Dictionary,band:Vector2,body:float,index:int,tick:int) -> Dictionary:
	if not play_ready(c) or sim.creatures.is_empty():
		return {}
	var p:Vector2=c.pos
	var count:int=mini(MAX_PLAY_CHECKS,sim.creatures.size())
	var offset:int=posmod(index+floori(float(tick)/30.0),sim.creatures.size())
	for i in range(count):
		if _social_remaining<=0:
			break
		_social_remaining-=1
		var peer:Dictionary=sim.creatures[(offset+i)%sim.creatures.size()]
		if peer.uuid==c.uuid or peer.spec.id!=c.spec.id or not play_ready(peer) or sim.habitat_refuges.has(peer.uuid):
			continue
		var delta:Vector2=Vector2(peer.pos)-p
		var distance:float=delta.length()
		var separation:float=body+sim.micro_runtime.radius(peer)+8.0
		if distance<separation or distance>90.0:
			continue
		var edge:Dictionary=sim.ecology.social.relationship(c,peer)
		if float(edge.get("familiarity",0.0))<10.0 or float(edge.get("rivalry",0.0))>20.0:
			continue
		var confidence:float=sim.micro_runtime.visual_confidence(sim,c,peer)
		if confidence<0.0:
			continue
		var direction:Vector2=delta/distance
		var target:Vector2=p+direction*minf(12.0,(distance-separation)*0.4)+direction.orthogonal()*12.0
		if target.y<band.x or target.y>band.y or not Micro.reachable(sim.micro_runtime.layout,p,target,body) or target.distance_to(peer.pos)<separation:
			continue
		return {"position":target,"kind":"peer_play","peer":str(peer.uuid),"confidence":confidence}
	return {}

# Called only after both canonical movements have been committed in one
# tick. Matching reciprocal intents are required, no speculative learning.
func publish_play_motion(c:Dictionary,selected:Dictionary,opening:Vector2,closing:Vector2) -> void:
	if not enabled() or selected.get("kind")!="peer_play" or not play_ready(c) or selected.get("peer","")==c.uuid or str(selected.get("peer","")).is_empty():
		return
	var target:Vector2=selected.position
	if not opening.is_finite() or not closing.is_finite() or opening.distance_to(target)-closing.distance_to(target)<=0.001:
		return
	if _play_motion.size()<MAX_DECISIONS:
		_play_motion[str(c.uuid)]={"peer":str(selected.peer),"position":closing,"tick":_tick}

func finish_play(sim) -> void:
	if not enabled() or _play_motion.is_empty():
		return
	# Iterate only the bounded receipts; existing live map is not a second owner.
	for uid in _play_motion:
		var other:String=str(_play_motion[uid].peer)
		if uid>=other or not _play_motion.has(other) or str(_play_motion[other].peer)!=uid:
			continue
		var a:Dictionary=sim.live.get(uid,{})
		var b:Dictionary=sim.live.get(other,{})
		if a.is_empty() or b.is_empty() or a.spec.id!=b.spec.id or not play_ready(a) or not play_ready(b) or Vector2(a.pos).distance_to(b.pos)>100.0 or Micro.blocked(sim.micro_runtime.layout,a.pos,b.pos):
			continue
		if int(_play_motion[uid].tick)!=int(sim.decision_tick) or int(_play_motion[other].tick)!=int(sim.decision_tick) or a.pos!=_play_motion[uid].position or b.pos!=_play_motion[other].position:
			continue
		# Reinforce existing team experience only on newly accepted receipts.
		var now:float=clock_for(sim)
		var tick:int=int(sim.decision_tick)
		# Preflight both sides before either write. Distinct UUIDs cannot
		# evict one another's records; account for two new owners together.
		var new_owners:int=int(not _memory.has(uid))+int(not _memory.has(other))
		if _memory.size()+new_owners>MAX_RESIDENTS or not can_record(a,"team",a.pos,now,tick) or not can_record(b,"team",b.pos,now,tick):
			continue
		var fresh_a:bool=record(a,"team",a.pos,now,tick)
		var fresh_b:bool=record(b,"team",b.pos,now,tick)
		if fresh_a and fresh_b:
			_play_pairs+=1
			sim.ecology.social.observe_committed_cooperation(a,b,float(sim.ecology.clock))
	_play_motion.clear()

# Deliberate, optional parental guidance proxy. A parent can lead a
# nearby offspring toward a recently successful feeding region. No food
# is created and no learning is credited without actual feeding receipts.
static func guidance_ready(parent:Dictionary,child:Dictionary) -> bool:
	return not child.is_empty() and bool(Profiles.for_spec(parent.spec).parentDemonstration) and parent.get("stage","") in ["adult","elder"] and child.get("stage","")=="juvenile" and child.spec.id==parent.spec.id and child.get("parents",[]).has(parent.uuid) and float(parent.get("personality",{}).get("parental_care",0.0))>=0.5 and float(parent.get("energy",0.0))>=75.0 and float(parent.get("health",0.0))>=85.0 and float(parent.get("stress",100.0))<=20.0 and not bool(parent.get("resting",false)) and not bool(parent.get("air_risk",false)) and not bool(parent.get("environment_risk",false)) and not bool(child.get("resting",false)) and float(child.get("stress",100.0))<=35.0 and float(child.get("health",0.0))>=75.0 and float(child.get("energy",0.0))>=50.0 and not bool(child.get("air_risk",false)) and not bool(child.get("environment_risk",false)) and child.get("action","") in ["cruise","follow"] and parent.pos.distance_to(child.pos)>=20.0 and parent.pos.distance_to(child.pos)<=90.0

func guidance_candidate(sim,parent:Dictionary,band:Vector2,body:float,index:int,tick:int) -> Dictionary:
	if parent.get("stage","") not in ["adult","elder"] or float(parent.get("personality",{}).get("parental_care",0.0))<0.5 or sim.creatures.is_empty():
		return {}
	var records:Dictionary=_memory.get(str(parent.uuid),{})
	var best_region:int=-1
	var best_strength:float=0.0
	var p:Vector2=parent.pos
	for row in records.values():
		if row.kind!="food" or int(row.region)==Regions.cell(p):
			continue
		var strength_value:float=effective_strength(row,_clock)
		if strength_value<0.05 or strength_value<best_strength or (strength_value==best_strength and best_region>=0 and int(row.region)>=best_region):
			continue
		var center:Vector2=Regions.bounds(int(row.region)).get_center()
		if p.distance_to(center)>240.0 or strength(str(parent.uuid),"danger",int(row.region),_clock)>0.1:
			continue
		best_region=int(row.region)
		best_strength=strength_value
	if best_region<0:
		return {}
	# Aim just inside the remembered cell, rather than diving toward its
	# center regardless of the current depth. This still uses region-level
	# memory only, not the location of unseen food.
	var bounds:Rect2=Regions.bounds(best_region)
	var entry:Vector2=Vector2(clampf(p.x,bounds.position.x+10.0,bounds.end.x-10.0),clampf(p.y,bounds.position.y+10.0,bounds.end.y-10.0))
	var point:Vector2=p+(entry-p).limit_length(36.0)
	if point.y<band.x or point.y>band.y or not Micro.reachable(sim.micro_runtime.layout,p,point,body):
		return {}
	for i in range(mini(MAX_PLAY_CHECKS,sim.creatures.size())):
		if _social_remaining<=0:
			break
		_social_remaining-=1
		var child:Dictionary=sim.creatures[posmod(index+floori(float(tick)/30.0)+i,sim.creatures.size())]
		if not guidance_ready(parent,child) or sim.habitat_refuges.has(child.uuid) or sim.habitat_refuges.has(parent.uuid):
			continue
		var confidence:float=sim.micro_runtime.visual_confidence(sim,parent,child)
		if confidence>=0.0:
			return {"position":point,"kind":"parent_guide","peer":str(child.uuid),"confidence":confidence,"foodRegion":best_region}
	return {}

# The child reacts only to a previous-tick actual guide movement, never
# to the parent's private food memory or an uncommitted selected plan.
func guide_follow_goal(sim,child:Dictionary) -> Dictionary:
	# No prior-frame guide means no possible response. Preserve the shared
	# social quota for actual observation/play candidates in ordinary ticks.
	if _guide_previous.is_empty():
		return {}
	if not enabled() or not sim.micro_runtime.enabled or not sim.micro_runtime.frame_current(sim) or sim.life.mode=="view" or not sim.ecology.environment_enabled or _remaining<=0 or _social_remaining<=0 or child.get("stage","")!="juvenile" or child.get("action","") not in ["cruise","follow"] or bool(child.get("resting",false)) or float(child.get("stress",100.0))>35.0 or sim.habitat_refuges.has(child.uuid):
		return {}
	var p:Vector2=child.pos
	for parent_id in child.get("parents",[]):
		if _social_remaining<=0:
			break
		var receipt:Dictionary=_guide_previous.get(str(parent_id),{})
		if receipt.is_empty() or receipt.peer!=child.uuid or int(receipt.tick)!=_tick-1:
			continue
		_social_remaining-=1
		var parent:Dictionary=sim.live.get(parent_id,{})
		if parent.is_empty() or not guidance_ready(parent,child) or parent.get("action","")!="cruise" or bool(parent.get("air_risk",false)) or bool(parent.get("environment_risk",false)) or bool(parent.get("resting",false)) or sim.habitat_refuges.has(parent_id):
			continue
		if not sim.micro_runtime.can_detect(sim,child,parent):
			continue
		var body:float=sim.micro_runtime.radius(child)
		var separation:float=maxf(24.0,body+sim.micro_runtime.radius(parent)+8.0)
		# Follow only the prior committed position; never chase a position
		# changed earlier in the current resident iteration.
		var committed:Vector2=receipt.position
		var delta:Vector2=committed-p
		if not committed.is_finite() or delta.length()<=separation+2.0 or delta.length()>90.0:
			continue
		var dest:Vector2=p+delta.normalized()*minf(18.0,delta.length()-separation)
		var band:Vector2=sim.ecology.habitat.activity_band(child.spec)
		if dest.y<band.x or dest.y>band.y or dest.distance_to(parent.pos)<separation or not Micro.reachable(sim.micro_runtime.layout,p,dest,body):
			continue
		var field:Dictionary=sim.micro_runtime.field(sim,dest)
		if field.is_empty() or float(field.get("oxygenIndex",0.0))<65.0 or strength(str(child.uuid),"danger",Regions.cell(dest),_clock)>0.1:
			continue
		_remaining-=1
		_evaluated+=1
		return {"kind":"guide_follow","position":dest,"peer":str(parent_id),"foodRegion":int(receipt.get("foodRegion",-1))}
	return {}

# Called after canonical movement; no food or observed memory is granted.
func publish_guide_motion(c:Dictionary,selected:Dictionary,opening:Vector2,closing:Vector2) -> void:
	if not enabled() or not opening.is_finite() or not closing.is_finite() or c.get("pos")!=closing or selected.get("kind") not in ["parent_guide","guide_follow"]:
		return
	var dest:Vector2=selected.position
	if opening.distance_to(dest)-closing.distance_to(dest)<=0.001 or str(selected.get("peer","")).is_empty():
		return
	var uid:String=str(c.uuid)
	if selected.kind=="parent_guide" and c.get("action","")=="cruise" and _guide_motion.size()<MAX_DECISIONS:
		var plan:Dictionary=_plans.get(uid,{})
		if plan.get("kind")!="parent_guide" or plan.get("position")!=dest or plan.get("peer")!=selected.peer or plan.get("foodRegion")!=selected.get("foodRegion") or float(plan.get("until",-1.0))<_clock:
			return
		var food_region:int=int(selected.get("foodRegion",-1))
		if food_region>=0 and food_region<Regions.COLS*Regions.ROWS:
			_guide_motion[uid]={"peer":str(selected.peer),"tick":_tick,"position":closing,"foodRegion":food_region}
	elif selected.kind=="guide_follow" and c.get("action","")=="follow" and not _guide_follow_receipts.has(uid):
		var receipt:Dictionary=_guide_previous.get(str(selected.peer),{})
		if not receipt.is_empty() and receipt.peer==uid and int(receipt.tick)==_tick-1 and _guide_follow_receipts.size()<MAX_DECISIONS:
			if int(receipt.get("foodRegion",-1))<0 or int(selected.get("foodRegion",-1))!=int(receipt.foodRegion):
				return
			_guide_follow_receipts[uid]=true
			_parent_follow_steps+=1
			if _guided_feed_links.has(uid) or _guided_feed_links.size()<MAX_DECISIONS:
				_guided_feed_links[uid]={"teacher":str(selected.peer),"region":int(receipt.foodRegion),"until":_clock+GUIDE_FEED_WINDOW}

# Reciprocal choices need a common decision opportunity; the ordinary
# per-index stagger alone cannot admit two neighbouring indices on a tick.
static func decision_due(c:Dictionary,index:int,tick:int) -> bool:
	# Ordinary benthic MICRO decisions use (index+tick)%15==0.
	# Give independent octopus exploration a separate admission slot.
	if c.spec.get("shape","")=="octopus" and bool(Profiles.for_spec(c.spec).objectInspection):
		return (index+tick)%30==1
	return (index+tick)%30==0 or (tick%30==0 and play_ready(c))

# Turning toward the destination must not cancel a guide solely because
# the child is now behind the parent. A prior committed guide and the
# child's own current perception can maintain the bounded local intent.
func guide_engaged(sim,parent:Dictionary,child:Dictionary,region:int) -> bool:
	if sim.micro_runtime.can_detect(sim,parent,child):
		return true
	var previous:Dictionary=_guide_previous.get(str(parent.uuid),{})
	return not previous.is_empty() and previous.peer==child.uuid and int(previous.tick)==_tick-1 and int(previous.foodRegion)==region and sim.micro_runtime.can_detect(sim,child,parent)

func retains_inspection(uid:String) -> bool:
	return _plans.get(uid,{}).get("kind","") in ["object_inspect","object_grab"]

# Routine migration and social choice share the normal motion owner.
# Do not reopen arbitrary exploration when a MICRO migration route exists.
func social_migration_window(c:Dictionary,index:int,tick:int) -> bool:
	if c.spec.get("id","") not in ["orca","dolphin"]:
		return false
	if _plans.get(str(c.uuid),{}).get("kind","")=="parent_guide":
		return true
	return (tick%30==0 and play_ready(c)) or (c.get("stage","") in ["adult","elder"] and decision_due(c,index,tick))

func goal(sim,c:Dictionary,index:int,tick:int,social_only:bool=false) -> Dictionary:
	if not enabled() or not sim.micro_runtime.enabled or not sim.micro_runtime.frame_current(sim) or not sim.ecology.environment_enabled or sim.life.mode=="view":
		return {}
	var uid:String=str(c.uuid)
	if sim.habitat_refuges.has(uid):
		interrupt(uid)
		return {}
	if float(c.health)<75.0 or float(c.stress)>35.0 or float(c.energy)<55.0 or float(c.satiety)<65.0 or bool(c.get("resting",false)) or bool(c.get("environment_risk",false)) or bool(c.get("air_risk",false)) or c.get("action","")!="cruise":
		interrupt(uid)
		return {}
	var p:Vector2=c.pos
	var band:Vector2=sim.ecology.habitat.activity_band(c.spec)
	var radius:float=sim.micro_runtime.radius(c)
	if _remaining<=0:
		return {}
	if not _plans.has(uid) and not decision_due(c,index,tick) and not sim.micro_runtime.objects.holds(uid):
		return {}
	_remaining-=1
	_evaluated+=1
	if sim.micro_runtime.objects.holds(uid):
		interrupt(uid)
		if social_only:
			return {}
		var carry:Dictionary=sim.micro_runtime.objects.carry_goal(sim.micro_runtime.layout,c,radius,band,tick)
		if not carry.is_empty():
			var carry_field:Dictionary=sim.micro_runtime.field(sim,carry.position)
			if not carry_field.is_empty() and float(carry_field.get("oxygenIndex",0.0))>=65.0:
				return carry
		return {}
	# A generic retained exploration can otherwise occupy every common play
	# window. Only reopen it when this individual independently observes an
	# eligible peer; no invitation forces the other resident to accept.
	var peer_option:Dictionary={}
	if tick%30==0 and play_ready(c) and (not _plans.has(uid) or _plans[uid].get("kind","explore")=="explore"):
		peer_option=peer_candidate(sim,c,band,radius,index,tick)
		if not peer_option.is_empty():
			interrupt(uid)
	if _plans.has(uid):
		var retained:Dictionary=_plans[uid]
		if social_only and retained.get("kind","explore")!="parent_guide":
			# Reconsider at the adult's ordinary decision window rather than
			# letting an unrelated retained exploration mask social choices.
			if decision_due(c,index,tick) and retained.get("kind","explore")=="explore":
				interrupt(uid)
				return choose_discretionary(sim,c,index,tick,social_only,band,radius,p,peer_option)
			return {}
		var dest:Vector2=retained.position
		if sim.ecology.AdaptationExperiment.social_enabled() and sim.ecology.adaptation_experiment.veto_destination(c,sim.bundled_region_specs.get(c.spec.id,{})==c.spec,sim.ecology.mixing_policy,sim.life.mode,str(retained.get("kind","explore")),strength(uid,"danger",Regions.cell(dest),_clock)):
			interrupt(uid)
			return {}
		if float(retained.until)>=_clock and dest.y>=band.x and dest.y<=band.y and Micro.reachable(sim.micro_runtime.layout,p,dest,radius):
			var retained_field:Dictionary=sim.micro_runtime.field(sim,dest)
			if retained_field.is_empty() or float(retained_field.get("oxygenIndex",0.0))<65.0:
				_plans.erase(uid)
				return {}
			if retained.get("kind")=="object_inspect" and (not inspection_visibility(sim.micro_runtime.field(sim,p)) or not inspection_target_valid(sim.micro_runtime.layout,str(retained.get("featureId","")),dest,radius)):
				interrupt(uid)
				return {}
			if retained.get("kind")=="object_grab" and (not inspection_visibility(sim.micro_runtime.field(sim,p)) or not sim.micro_runtime.objects.valid_target(str(retained.get("featureId","")),dest,radius,tick)):
				interrupt(uid)
				return {}
			if p.distance_to(dest)<=5.0:
				# Already at destination; only the commit path may certify arrival.
				interrupt(uid)
				return {}
			if retained.get("kind")=="parent_guide":
				var child:Dictionary=sim.live.get(str(retained.get("peer","")),{})
				var food_region:int=int(retained.get("foodRegion",-1))
				if not guidance_ready(c,child) or sim.habitat_refuges.has(child.uuid) or food_region<0 or strength(uid,"food",food_region,_clock)<0.05 or strength(uid,"danger",food_region,_clock)>0.1 or not guide_engaged(sim,c,child,food_region):
					interrupt(uid)
					return {}
			if retained.get("kind")=="peer_play":
				interrupt(uid)
				return {}
			return {"position":dest,"kind":retained.get("kind","explore"),"score":retained.score,"components":retained.get("components",{}).duplicate(true),"featureId":retained.get("featureId",""),"peer":retained.get("peer",""),"foodRegion":retained.get("foodRegion",-1),"retained":true}
		_plans.erase(uid)
	return choose_discretionary(sim,c,index,tick,social_only,band,radius,p,peer_option)

# Budget already charged by goal(); re-evaluation never refreshes it.
func choose_discretionary(sim,c:Dictionary,index:int,tick:int,social_only:bool,band:Vector2,radius:float,p:Vector2,peer_option:Dictionary) -> Dictionary:
	if not decision_due(c,index,tick) or _plans.size()>=MAX_DECISIONS:
		return {}
	var uid:String=str(c.uuid)
	var profile:Dictionary=Profiles.for_spec(c.spec)
	if not bool(profile.exploration):
		return {}
	var best:Dictionary={}
	var best_score:float=0.0
	var candidates:Array[Dictionary]=[]
	for offset in [Vector2(36,0),Vector2(-36,0),Vector2(0,24),Vector2(0,-24)]:
		candidates.append({"position":p+Vector2(offset),"kind":"explore"})
	if bool(profile.objectInspection):
		var sample:Dictionary=sim.micro_runtime.field(sim,p)
		if inspection_visibility(sample):
			var heading:Vector2=c.vel
			if heading.length_squared()<0.01:
				heading=Vector2(float(c.get("dir",1.0)),0.0)
			var object:Dictionary=sim.micro_runtime.objects.candidate(sim.micro_runtime.layout,c,heading,radius,band,tick)
			if object.is_empty():
				object=object_candidate(sim.micro_runtime.layout,p,heading,radius,band,index+tick)
			if not object.is_empty():
				candidates.append(object)
	# One extra candidate total, preserving the existing five-candidate budget.
	if candidates.size()<MAX_CANDIDATES and not peer_option.is_empty():
		candidates.append(peer_option)
	if candidates.size()<MAX_CANDIDATES and bool(profile.parentDemonstration):
		var guide:Dictionary=guidance_candidate(sim,c,band,radius,index,tick)
		if not guide.is_empty():
			candidates.append(guide)
	for candidate in candidates:
		# Under routine migration only social alternatives compete. A generic
		# candidate must not win and then discard an otherwise valid guide.
		if social_only and candidate.kind not in ["peer_play","parent_guide"]:
			continue
		var point:Vector2=candidate.position
		if point.y<band.x or point.y>band.y or not Micro.in_world(point) or not Micro.reachable(sim.micro_runtime.layout,p,point,radius):
			continue
		var field:Dictionary=sim.micro_runtime.field(sim,point)
		if field.is_empty() or float(field.get("oxygenIndex",0.0))<65.0:
			continue
		var region:int=Regions.cell(point)
		if sim.ecology.AdaptationExperiment.social_enabled() and sim.ecology.adaptation_experiment.veto_destination(c,sim.bundled_region_specs.get(c.spec.id,{})==c.spec,sim.ecology.mixing_policy,sim.life.mode,str(candidate.kind),strength(uid,"danger",region,_clock)):
			continue
		# Prior actual danger/food and individual experience, not group omniscience.
		var path:Dictionary=inspection_policy(profile,p.distance_to(point))
		if path.is_empty():
			continue
		_planner_nodes+=int(path.expanded)
		var energy_cost:float=discretionary_energy_cost(float(c.energy),p.distance_to(point))
		var confidence:float=float(candidate.get("confidence",1.0))
		var bonus:float=0.12*confidence if candidate.kind in ["object_inspect","object_grab","peer_play","parent_guide"] else 0.0
		var components:Dictionary=exploration_components(uid,c,region,_clock,float(path.cost),bonus)
		var score:float=float(components.utility)-energy_cost
		if sim.ecology.AdaptationExperiment.social_enabled():
			var penalty:float=sim.ecology.adaptation_experiment.discretionary_penalty(c,sim.bundled_region_specs.get(c.spec.id,{})==c.spec,sim.ecology.mixing_policy,sim.life.mode,str(candidate.kind),strength(uid,"danger",region,_clock))
			if penalty>0.0:
				components["adaptationPenalty"]=penalty
				score-=penalty
		if score>best_score:
			best_score=score
			components.merge({"energyCost":energy_cost,"confidence":confidence,"fallbackUtility":0.0,"finalUtility":score})
			best={"position":point,"kind":candidate.kind,"peer":candidate.get("peer",""),"featureId":candidate.get("featureId",""),"foodRegion":candidate.get("foodRegion",-1),"score":score,"steps":path.steps,"components":components,"retained":false}
	if best.is_empty():
		_fallbacks+=1
		return {}
	if social_only and best.kind not in ["peer_play","parent_guide"]:
		return {}
	if best.kind=="peer_play":
		return best
	_plans[uid]={"position":best.position,"kind":best.kind,"featureId":best.get("featureId",""),"peer":best.get("peer",""),"foodRegion":best.get("foodRegion",-1),"score":best.score,"until":_clock+clampf(p.distance_to(Vector2(best.position))/12.0,1.0,5.0),"turnUntilTick":tick+12,"steps":best.steps,"components":best.components.duplicate(true)}
	return best

func interrupt(uid:String) -> void:
	if _plans.has(uid):
		_plans.erase(uid)
		_plan_interrupted+=1

# A selected discretionary plan is credited only when the canonical movement
# actually approaches its destination. Higher-priority actions cancel it.
func publish_intent(c:Dictionary,selected:Dictionary,opening:Vector2,closing:Vector2,now:float,tick:int) -> bool:
	var uid:String=str(c.uuid)
	if selected.is_empty() or c.get("action","")!="cruise" or not enabled():
		interrupt(uid)
		return false
	var plan:Dictionary=_plans.get(uid,{})
	if plan.is_empty() or selected.get("position")!=plan.position or selected.get("kind","explore")!=plan.get("kind","explore") or now>float(plan.until):
		interrupt(uid)
		return false
	if plan.get("kind") in ["object_inspect","object_grab"] and (str(plan.get("featureId","")).is_empty() or selected.get("featureId","")!=plan.get("featureId","")):
		interrupt(uid)
		return false
	if plan.get("kind")=="parent_guide" and (str(plan.get("peer","")).is_empty() or selected.get("peer","")!=plan.get("peer","") or selected.get("foodRegion",-1)!=plan.get("foodRegion",-1)):
		interrupt(uid)
		return false
	var dest:Vector2=plan.position
	if not opening.is_finite() or not closing.is_finite():
		interrupt(uid)
		return false
	if opening.distance_to(dest)-closing.distance_to(dest)<=0.001:
		# A guide may need to turn against its previous velocity. Allow a
		# short bounded settling interval; never publish motion or learning
		# evidence on a stalled/away frame. Existing safety fences still win.
		if plan.get("kind")=="parent_guide" and tick<=int(plan.get("turnUntilTick",-1)) and opening.distance_to(closing)<=4.0:
			return false
		interrupt(uid)
		return false
	if closing.distance_to(dest)>5.0:
		return false
	_plans.erase(uid)
	_plan_completed+=1
	if plan.get("kind")=="object_inspect":
		_object_inspections+=1
	if plan.get("kind")=="parent_guide":
		_parent_guides+=1
	# Grab success is decided by the distinct object owner after arrival.
	# An approach alone cannot earn an object-manipulation receipt.
	if plan.get("kind")!="object_grab":
		record(c,"visit",closing,now,tick)
	return true

func publish_motion(c:Dictionary,opening:Vector2,closing:Vector2,now:float,tick:int,index:int) -> void:
	if (index+tick)%30==0 and opening.distance_to(closing)>0.01 and c.get("action","")=="cruise":
		record(c,"visit",closing,now,tick)

func snapshot(creatures:Array) -> Dictionary:
	var rows:Dictionary={}
	for c in creatures:
		var uid:String=str(c.uuid)
		if _memory.has(uid):
			rows[uid]=_memory[uid].duplicate(true)
	return {"version":1,"rows":rows}

# Version 2 is a JSON-safe, lossless wire representation. Keep the live
# numerical schema separate, and continue to read old numeric V1 snapshots.
# Hex strings contain exactly eight bytes of the Godot binary64 encoding;
# ticks use canonical decimal integers, avoiding JSON numeric conversion.
static func encode_f64(value:float) -> String:
	var bytes:PackedByteArray=PackedByteArray()
	bytes.resize(8)
	bytes.encode_double(0,value)
	return bytes.hex_encode()

static func decode_f64(value:Variant) -> Variant:
	if not value is String or value.length()!=16:
		return null
	for ch in value:
		if not "0123456789abcdef".contains(ch):
			return null
	var bytes:PackedByteArray=value.hex_decode()
	if bytes.size()!=8:
		return null
	var result:float=bytes.decode_double(0)
	return result if is_finite(result) else null

func wire_snapshot(creatures:Array,now:float) -> Dictionary:
	var state:Dictionary=snapshot(creatures)
	for records in state.rows.values():
		for row in records.values():
			row.at=encode_f64(float(row.at))
			row.strength=encode_f64(float(row.strength))
			row.tick=str(int(row.tick))
	return {"version":2,"clock":encode_f64(now),"rows":state.rows}

static func decode_wire_snapshot(raw:Variant) -> Dictionary:
	if not raw is Dictionary or raw.size()!=3 or raw.get("version")!=2 or not raw.get("rows") is Dictionary or raw.rows.size()>MAX_RESIDENTS:
		return {}
	if not number(decode_f64(raw.get("clock")),0.0,1.0e12):
		return {}
	var rows:Dictionary={}
	for uid in raw.rows:
		var records:Variant=raw.rows[uid]
		if not uid is String or not records is Dictionary or records.size()>MAX_RECORDS:
			return {}
		var decoded:Dictionary={}
		for key in records:
			var row:Variant=records[key]
			if not row is Dictionary or row.size()!=6:
				return {}
			var at:Variant=decode_f64(row.get("at"))
			var strength_value:Variant=decode_f64(row.get("strength"))
			var tick:Variant=row.get("tick")
			if not number(at,0.0,1.0e12) or not number(strength_value,0.0,1.0) or not tick is String or not tick.is_valid_int() or tick.length()>16 or str(int(tick))!=tick or int(tick)<0 or int(tick)>MAX_TICK:
				return {}
			var item:Dictionary=row.duplicate(true)
			item.at=float(at)
			item.strength=float(strength_value)
			item.tick=int(tick)
			decoded[key]=item
		rows[uid]=decoded
	return {"version":1,"rows":rows}

# A persisted JSON number can differ by a few double-precision ULPs
# after Godot's decimal formatter/parser. Compare only the two continuous
# fields within an explicit rounding envelope; all identity/counter fields,
# cardinalities and decoded owner values must match exactly. This is an
# acceptance helper, NOT a relaxed restore validator or a state mutation.
static func snapshot_difference(expected:Dictionary,actual:Dictionary,json_round_trip:bool=false) -> String:
	if expected.size()!=2 or actual.size()!=2 or expected.get("version")!=1 or actual.get("version")!=1 or not expected.get("rows") is Dictionary or not actual.get("rows") is Dictionary:
		return "schema"
	var left:Dictionary=expected.rows
	var right:Dictionary=actual.rows
	if left.size()!=right.size():
		return "resident_count"
	for uid in left:
		if not right.has(uid) or not left[uid] is Dictionary or not right[uid] is Dictionary:
			return "resident_identity"
		var source:Dictionary=left[uid]
		var target:Dictionary=right[uid]
		if source.size()!=target.size():
			return "record_count"
		for key in source:
			if not target.has(key) or not source[key] is Dictionary or not target[key] is Dictionary:
				return "record_identity"
			var a:Dictionary=source[key]
			var b:Dictionary=target[key]
			if a.size()!=6 or b.size()!=6 or not a.has("kind") or not b.has("kind") or a.kind!=b.kind:
				return "kind_or_shape"
			for field in ["region","tick","count"]:
				var lo:float=1.0 if field=="count" else 0.0
				var hi:float=23.0 if field=="region" else (255.0 if field=="count" else float(MAX_TICK))
				var x:Variant=a.get(field)
				var y:Variant=b.get(field)
				if not number(x,lo,hi) or not number(y,lo,hi) or float(x)!=floor(float(x)) or float(y)!=floor(float(y)) or int(x)!=int(y):
					return field
			for field in ["at","strength"]:
				var hi:float=1.0e12 if field=="at" else 1.0
				var x:Variant=a.get(field)
				var y:Variant=b.get(field)
				if not number(x,0.0,hi) or not number(y,0.0,hi):
					return field+"_range"
				var error:float=absf(float(x)-float(y))
				# Timestamp allowance scales with magnitude (about 9-18 ULP);
				# strength allowance is 2e-15. Neither permits changed counters,
				# lost memories, or meaningful changes to the learning state.
				var tolerance:float=0.0
				if json_round_trip:
					tolerance=maxf(1.0e-15,absf(float(x))*2.0e-15) if field=="at" else 2.0e-15
				if error>tolerance:
					return field+" delta="+String.num_scientific(error)+" tolerance="+String.num_scientific(tolerance)
	return ""

# Strict detached validation, including resident ownership and legacy empty
# state. Never manufacture experience or restore transient steering plans.
func restore(raw:Variant,creatures:Array,now:float,max_tick:int=MAX_TICK) -> bool:
	if not number(now,0.0,1.0e12) or max_tick<0 or max_tick>MAX_TICK:
		return false
	if raw==null:
		clear()
		return true
	if raw is Dictionary and raw.get("version")==2:
		var wire_clock:Variant=decode_f64(raw.get("clock"))
		if not number(wire_clock,0.0,1.0e12):
			return false
		# The existing world clock still travels through decimal JSON. Check
		# its agreement with the exact capture clock before using the latter
		# as the strict upper bound for persisted experience timestamps.
		if absf(float(wire_clock)-now)>maxf(1.0e-14,absf(now)*1.0e-14):
			return false
		now=float(wire_clock)
		raw=decode_wire_snapshot(raw)
	if not raw is Dictionary or raw.size()!=2 or raw.get("version")!=1 or not raw.get("rows") is Dictionary or raw.rows.size()>MAX_RESIDENTS:
		return false
	var live:Dictionary={}
	for c in creatures:
		live[str(c.uuid)]=c
	var candidate:Dictionary={}
	var count:int=0
	for uid in raw.rows:
		if not uid is String or not live.has(uid):
			return false
		var records:Variant=raw.rows[uid]
		if not records is Dictionary or records.size()>MAX_RECORDS or Profiles.for_spec(live[uid].spec).tier=="response_only":
			return false
		for key in records:
			var row:Variant=records[key]
			if not row is Dictionary or row.size()!=6 or not row.get("kind") is String or not KINDS.has(row.kind) or (row.kind in TECHNIQUES and live[uid].spec.get("id","")!="orca") or not number(row.get("region"),0,23) or row.region!=int(row.region) or key!=key_for(row.kind,int(row.region)):
				return false
			if not number(row.get("at"),0.0,now) or not number(row.get("tick"),0,max_tick) or row.tick!=int(row.tick) or not number(row.get("count"),1,255) or row.count!=int(row.count) or not number(row.get("strength"),0.0,1.0):
				return false
			count+=1
		var normalized:Dictionary=records.duplicate(true)
		for key in normalized:
			var row:Dictionary=normalized[key]
			row.region=int(row.region)
			row.tick=int(row.tick)
			row.count=int(row.count)
			row.at=float(row.at)
			row.strength=float(row.strength)
		candidate[uid]=normalized
	clear()
	_memory=candidate
	_record_count=count
	_clock=now
	return true

# Local event observation: the learner must see an actual demonstrator,
# share its species, and be a child or already-familiar group member.
# No replay, global cultural broadcast or target identity transfer.
func observe_committed(sim,teacher:Dictionary,live:Dictionary,technique:String="") -> void:
	if not enabled() or not sim.micro_runtime.enabled or not sim.micro_runtime.frame_current(sim) or clock_for(sim)-_clock>1.0 or not bool(Profiles.for_spec(teacher.spec).socialLearning) or teacher.get("stage","") not in ["adult","elder"]:
		return
	# Require the exact food receipt already accepted by the canonical
	# feeding/capture path. No observation of speculative plans, stale
	# demonstrations or removed demonstrators.
	if float(teacher.get("health",0.0))<=0.0 or not live.has(teacher.uuid) or not Micro.in_world(teacher.pos):
		return
	var receipt:Dictionary=_memory.get(str(teacher.uuid),{}).get(key_for("food",Regions.cell(teacher.pos)),{})
	if receipt.is_empty() or int(receipt.tick)!=int(sim.decision_tick) or float(receipt.at)!=clock_for(sim):
		return
	var lesson:Dictionary={}
	if technique in TECHNIQUES and teacher.spec.id=="orca":
		lesson=_memory.get(str(teacher.uuid),{}).get(key_for(technique,Regions.cell(teacher.pos)),{})
		if lesson.is_empty() or int(lesson.tick)!=int(sim.decision_tick) or float(lesson.at)!=clock_for(sim):
			lesson={}
	var keys:Array=live.keys()
	if keys.is_empty():
		return
	var count:int=mini(keys.size(),_social_remaining)
	var offset:int=posmod(_tick+hash(str(teacher.uuid)),keys.size())
	for i in range(count):
		_social_remaining-=1
		var learner:Dictionary=live[keys[(offset+i)%keys.size()]]
		if learner.uuid==teacher.uuid or learner.spec.id!=teacher.spec.id or float(learner.health)<=0.0 or learner.pos.distance_to(teacher.pos)>120.0:
			continue
		var related:bool=learner.get("stage","")=="juvenile" and learner.parents.has(teacher.uuid)
		if not related:
			var edge:Dictionary=sim.ecology.social.relationship(learner,teacher)
			if float(edge.get("familiarity",0.0))<15.0:
				continue
		if sim.micro_runtime.can_detect(sim,learner,teacher):
			if not lesson.is_empty() and Profiles.compatible_population_team(teacher,learner) and not bool(learner.get("air_risk",false)) and not bool(learner.get("environment_risk",false)) and not sim.habitat_refuges.has(learner.uuid):
				if record(learner,technique,learner.pos,clock_for(sim),sim.decision_tick):
					_technique_observations+=1
			if record(learner,"observed",learner.pos,clock_for(sim),sim.decision_tick) and related and bool(Profiles.for_spec(teacher.spec).parentDemonstration):
				_parent_observations+=1
				var link:Dictionary=_guided_feed_links.get(str(learner.uuid),{})
				if not link.is_empty() and link.teacher==teacher.uuid and int(link.region)==Regions.cell(teacher.pos) and clock_for(sim)<=float(link.until) and not bool(learner.get("air_risk",false)) and not bool(learner.get("environment_risk",false)) and not sim.habitat_refuges.has(learner.uuid):
					_guided_observations+=1
					_guided_feed_links.erase(str(learner.uuid))

func supports_team(sim,c:Dictionary) -> bool:
	return enabled() and sim.micro_runtime.enabled and bool(Profiles.for_spec(c.spec).cooperation)

# Derived group knowledge from existing group membership. No second
# group graph, no propagation of memories to unobserving individuals.
func group_knowledge(sim,uid:String,kind:String,region:int) -> Dictionary:
	var leader:String=str(sim.ecology.social.group_targets.get(uid,uid))
	var count:int=0
	var sum:float=0.0
	for c in sim.creatures:
		if count>=8:
			break
		var member:String=str(c.uuid)
		if member!=leader and str(sim.ecology.social.group_targets.get(member,""))!=leader:
			continue
		count+=1
		sum+=strength(member,kind,region,clock_for(sim))
	return {"membersSampled":count,"meanStrength":sum/maxf(1.0,float(count)),"derived":true}

# Evidence of committed movement, not of an unexecuted assignment.
func publish_role_motion(c:Dictionary,assignment:Dictionary,opening:Vector2,closing:Vector2,now:float) -> bool:
	if not enabled() or assignment.is_empty() or c.get("action","")!="pursuit":
		return false
	var uid:String=str(c.uuid)
	var target:Variant=assignment.get("position")
	if uid.is_empty() or not target is Vector2 or not target.is_finite() or not opening.is_finite() or not closing.is_finite() or not number(now,0.0,1.0e12):
		return false
	if str(assignment.get("role","")) not in ["attack","drive","intercept"] or str(assignment.get("target","")).is_empty() or str(assignment.get("leader","")).is_empty():
		return false
	if opening.distance_to(target)-closing.distance_to(target)<=0.01:
		return false
	if not _role_motion.has(uid) and _role_motion.size()>=MAX_RESIDENTS:
		return false
	_role_motion[uid]={"role":assignment.role,"target":assignment.target,"leader":assignment.leader,"at":now}
	return true

func committed_roles(members:Array,pack:Dictionary,target:String,now:float,accepted:Dictionary={}) -> Dictionary:
	var counts:Dictionary={"attack":0,"drive":0,"intercept":0}
	for member in members:
		var uid:String=str(member.uuid)
		var observed:Dictionary=_role_motion.get(uid,{})
		var planned:Dictionary=pack.get(uid,{})
		if observed.is_empty() or planned.is_empty() or observed.target!=target or observed.leader!=planned.get("leader","") or observed.role!=planned.get("role","") or now<float(observed.at) or now-float(observed.at)>1.0:
			continue
		counts[observed.role]=int(counts[observed.role])+1
		accepted[uid]=str(observed.role)
		_role_motion.erase(uid)
		_role_commits+=1
	return counts

# Use the existing UUID relationship graph as individual social memory.
# A bounded preference, never a new relationship or permission to hunt.
static func partner_score(edge:Dictionary,energy:float) -> float:
	return clampf(float(edge.get("affinity",0.0)),-100.0,100.0)*0.5+clampf(float(edge.get("familiarity",0.0)),0.0,100.0)*0.1-clampf(float(edge.get("rivalry",0.0)),0.0,100.0)*0.3+clampf(energy,0.0,100.0)*0.25

# Local invitation response: never changes an existing target until the
# caller has checked both perception paths and trophic eligibility.
# A familiar partner can be preferred, but a competing opportunity or
# severe rivalry can cause an independent refusal.
static func accepts_invitation(ally:Dictionary,edge:Dictionary,invited_cost:float,own_cost:float) -> bool:
	if not hunt_ready(ally) or not is_finite(invited_cost) or invited_cost<0.0 or is_nan(own_cost) or own_cost<0.0:
		return false
	if float(edge.get("rivalry",0.0))>=60.0:
		return false
	var preference:float=partner_score(edge,float(ally.energy))
	if preference<0.0:
		return false
	# Cost is squared distance with existing experience weighting.
	# A positive utility margin permits a limited cooperative detour.
	return invited_cost<=own_cost*(1.0+clampf(preference/100.0,0.0,0.5))+900.0

# Rotate the active role, not the authoritative leader or the target.
# Stable UUID ordering and a slow shared window avoid per-step thrashing.
# The caller supplies only admitted, currently ready team members.
static func rotating_roles(team:Array[Dictionary],target:Dictionary,clock:float) -> Dictionary:
	if team.size()<2 or team.size()>4 or not is_finite(clock) or clock<0.0:
		return {}
	var ids:Array[String]=[]
	for member in team:
		var uid:String=str(member.get("uuid",""))
		if uid.is_empty() or ids.has(uid) or not hunt_ready(member):
			return {}
		ids.append(uid)
	ids.sort()
	var offset:int=posmod(floori(clock/8.0),ids.size())
	var result:Dictionary={}
	for i in range(ids.size()):
		result[ids[(i+offset)%ids.size()]]=role(i,target)
	return result

# Prey-class and role are bounded simulator proxies for learned hunting
# techniques. The memory record remains within the existing eight slots.
static func technique_kind(prey:Dictionary,role_name:String) -> String:
	var group:String=str(Profiles.for_spec(prey.spec).classification)
	var category:String=""
	if group in ["bony_fish","antarctic_fish","seahorse","clown"]:
		category="fish"
	elif group in ["pinniped","polar_seal","toothed","baleen","other_mammal"]:
		category="mammal"
	elif group=="shark":
		category="shark"
	var kind:String="orca_"+category+"_"+role_name
	return kind if kind in TECHNIQUES else ""

func practice_technique(member:Dictionary,prey:Dictionary,accepted_role:String,now:float,tick:int) -> String:
	var kind:String=technique_kind(prey,accepted_role)
	if kind.is_empty() or member.spec.id!="orca" or not record(member,kind,member.pos,now,tick):
		return ""
	_technique_practice+=1
	return kind

func technique_strength(uid:String,kind:String,now:float) -> float:
	if kind.is_empty():
		return 0.0
	var best:float=0.0
	for row in _memory.get(uid,{}).values():
		if row.kind==kind:
			best=maxf(best,effective_strength(row,now))
	return best

# Preserve role counts and rotation. At most one deterministic improving
# swap among four members, only with relevant actual learned experience.
func learned_roles(team:Array[Dictionary],target:Dictionary,clock:float,now:float) -> Dictionary:
	var roles:Dictionary=rotating_roles(team,target,clock)
	if roles.is_empty() or not enabled() or team[0].spec.id!="orca":
		return roles
	var ids:Array=roles.keys()
	ids.sort()
	var best_gain:float=0.05
	var first:String=""
	var second:String=""
	for i in range(ids.size()):
		for j in range(i+1,ids.size()):
			var a:String=ids[i]
			var b:String=ids[j]
			var ka:String=technique_kind(target,str(roles[a]))
			var kb:String=technique_kind(target,str(roles[b]))
			if ka==kb or ka.is_empty() or kb.is_empty():
				continue
			var gain:float=technique_strength(a,kb,now)+technique_strength(b,ka,now)-technique_strength(a,ka,now)-technique_strength(b,kb,now)
			if gain>best_gain:
				best_gain=gain
				first=a
				second=b
	if not first.is_empty():
		var role_a:String=roles[first]
		roles[first]=roles[second]
		roles[second]=role_a
		_technique_reassignments+=1
	return roles

# Guarding is a protective action, not a discretionary hunt. Keep its
# readiness threshold distinct while respecting immediate survival.
static func guard_ready(c:Dictionary) -> bool:
	return float(c.get("health",0.0))>=50.0 and float(c.get("energy",0.0))>30.0 and not bool(c.get("resting",false)) and not bool(c.get("environment_risk",false)) and not bool(c.get("air_risk",false)) and c.get("action","") not in ["escape","surface","retreat","combat_retreat","combat_rest","nursery"]

static func hunt_ready(c:Dictionary) -> bool:
	return float(c.get("energy",0.0))>=35.0 and float(c.get("health",0.0))>=55.0 and float(c.get("stress",100.0))<=70.0 and not bool(c.get("resting",false)) and not bool(c.get("environment_risk",false)) and not bool(c.get("air_risk",false)) and not c.get("action","") in ["escape","surface","retreat","combat_retreat","combat_rest","defend","intervene","nursery"]

# Learn only from an actual defensive strike that ended an active hunt.
# Mere target loss, distance, or a speculative invitation is not danger.
# The existing persisted danger memory is the spatial risk signal.
func record_defeated_hunt(attacker:Dictionary,target_uid:String,health_before:float,now:float,tick:int) -> bool:
	if target_uid.is_empty() or not is_finite(health_before) or float(attacker.get("health",0.0))<=0.0 or float(attacker.health)>=health_before:
		return false
	if not record(attacker,"danger",attacker.pos,now,tick):
		return false
	_defeated_hunts+=1
	return true

# A weaker current visual observation reduces preference, never grants
# permission or replaces the canonical food-web/contact checks.
static func confidence_cost(confidence:float) -> float:
	if not is_finite(confidence) or confidence<0.0 or confidence>1.0:
		return INF
	return 1.0+0.35*(1.0-confidence)

func hunt_cost(c:Dictionary,target:Dictionary,distance_sq:float,now:float) -> float:
	if not enabled() or not is_finite(distance_sq) or distance_sq<0.0:
		return distance_sq
	var point:Vector2=target.pos
	if not Micro.in_world(point):
		return distance_sq
	var risk:float=strength(str(c.uuid),"danger",Regions.cell(point),now)
	var reward:float=strength(str(c.uuid),"food",Regions.cell(point),now)
	# Preference only after current perception and trophic eligibility.
	# Explicit diagnostic model does not grant new prey or change biomass.
	var model:String=Profiles.resident_population_model(c)
	var population_factor:float=1.0
	if model!="unspecified" and model!="not_configured" and target.has("spec"):
		population_factor=Profiles.orca_preference_factor(model,target.spec)
	return distance_sq*clampf(1.0+0.5*risk-0.15*reward,0.85,1.5)*population_factor

func invalidate_role(c:Dictionary,assignment:Dictionary) -> void:
	var uid:String=str(c.uuid)
	var previous:Dictionary=_role_motion.get(uid,{})
	if previous.is_empty():
		return
	if c.get("action","")!="pursuit" or assignment.is_empty() or assignment.get("role")!=previous.role or assignment.get("target")!=previous.target or assignment.get("leader")!=previous.leader or not hunt_ready(c):
		_role_motion.erase(uid)

# Existing FoodWeb and combat owner decide whether a hunt is permitted.
# These deterministic model roles are not a claim of a specific ecotype.
static func role(index:int,target:Dictionary) -> String:
	if index==0:
		return "attack"
	var group:String=str(Profiles.for_spec(target.spec).classification)
	if group in ["pinniped","polar_seal","baleen","toothed","other_mammal","penguin"]:
		return "intercept" if index%2==1 else "drive"
	return "drive" if index%2==1 else "intercept"

static func role_position(member:Dictionary,target:Dictionary,role_name:String,side:float) -> Vector2:
	var p:Vector2=target.pos
	var direction:Vector2=target.vel
	if direction.length_squared()<1.0:
		direction=Vector2(float(target.get("dir",1.0)),0.0)
	if direction.length_squared()<1.0:
		direction=Vector2.RIGHT
	direction=direction.normalized()
	if role_name=="intercept":
		return p+direction*24.0+direction.orthogonal()*side*0.4
	if role_name=="drive":
		return p-direction*12.0+direction.orthogonal()*side
	return p

# Public projection contains no memory locations, other UUIDs or history.
# Read-only audit for soak tests, never called in the per-resident hot path.
# A recently removed resident can retain records until the next cleanup.
func memory_audit(creatures:Array,now:float) -> Dictionary:
	var roster:Dictionary={}
	for c in creatures:
		roster[str(c.uuid)]=str(c.spec.get("id",""))
	var counted:int=0
	var orphans:int=0
	var expired:int=0
	var max_per_resident:int=0
	var valid:bool=number(now,0.0,1.0e12) and _memory.size()<=MAX_RESIDENTS
	for uid in _memory:
		var records:Dictionary=_memory[uid]
		counted+=records.size()
		max_per_resident=maxi(max_per_resident,records.size())
		if not roster.has(uid):
			orphans+=records.size()
		for key in records:
			var row:Dictionary=records[key]
			if row.size()!=6 or not KINDS.has(str(row.get("kind",""))) or (row.get("kind","") in TECHNIQUES and roster.get(uid,"")!="orca") or not number(row.get("region"),0,Regions.COLS*Regions.ROWS-1) or float(row.region)!=floorf(float(row.region)) or key!=key_for(str(row.kind),int(row.region)) or not number(row.get("tick"),0,MAX_TICK) or float(row.tick)!=floorf(float(row.tick)) or not number(row.get("count"),1,255) or float(row.count)!=floorf(float(row.count)) or not number(row.get("at"),0.0,now) or not number(row.get("strength"),0.0,1.0):
				valid=false
				continue
			if now-float(row.at)>retention(row):
				expired+=1
	valid=valid and counted==_record_count and counted<=MAX_RESIDENTS*MAX_RECORDS and max_per_resident<=MAX_RECORDS and _plans.size()<=MAX_DECISIONS and _role_motion.size()<=MAX_RESIDENTS and _guide_previous.size()<=MAX_DECISIONS and _guide_motion.size()<=MAX_DECISIONS and _guide_follow_receipts.size()<=MAX_DECISIONS and _guided_feed_links.size()<=MAX_DECISIONS and _play_motion.size()<=MAX_DECISIONS
	return {"valid":valid,"countedRecords":counted,"orphanRecords":orphans,"expiredRecords":expired,"maxPerResident":max_per_resident}

func summary(c:Dictionary) -> Dictionary:
	var profile:Dictionary=Profiles.for_spec(c.spec)
	return {"version":1,"tier":profile.tier,"evidence":"game_approximation","enabled":enabled(),"recordCount":int(_memory.get(str(c.uuid),{}).size())}

func stats() -> Dictionary:
	return {"enabled":enabled(),"residents":_memory.size(),"records":_record_count,"recordLimit":MAX_RESIDENTS*MAX_RECORDS,"decisions":_evaluated,"decisionLimit":MAX_DECISIONS,"fallbacks":_fallbacks,"plans":_plans.size(),"plannerNodes":_planner_nodes,"plannerNodeLimit":MAX_DECISIONS*MAX_CANDIDATES*Planner.MAX_NODES,"socialChecks":MAX_SOCIAL_OBSERVATIONS-_social_remaining,"socialCheckLimit":MAX_SOCIAL_OBSERVATIONS,"completedPlans":_plan_completed,"objectInspections":_object_inspections,"peerPlayPairs":_play_pairs,"parentObservations":_parent_observations,"parentGuides":_parent_guides,"parentFollowSteps":_parent_follow_steps,"guidedObservations":_guided_observations,"defeatedHunts":_defeated_hunts,"interruptedPlans":_plan_interrupted,"roleMotionReceipts":_role_motion.size(),"committedRoleReceipts":_role_commits,"techniquePractice":_technique_practice,"techniqueObservations":_technique_observations,"techniqueReassignments":_technique_reassignments,"revision":_revision}
