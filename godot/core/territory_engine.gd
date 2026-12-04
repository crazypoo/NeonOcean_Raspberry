extends RefCounted
const Graph=preload("res://core/world_graph.gd")
const Rendezvous=preload("res://core/shared_rendezvous.gd")
var graph_kernel=null
const Vitals=preload("res://core/vital_state.gd")
## Resource-based territories. All state uses UUID, never array indices.
const Life = preload("res://core/life_engine.gd")
const FoodWeb=preload("res://core/food_web.gd")
const PREFERRED := {"octopus":["cave"],"crab":["cave"],"hermit":["shell"],"clownfish":["anemone"],"seahorse":["weed"]}
const MAX_SITES := 64
var _sites: Array[Dictionary] = []
var sites: Array[Dictionary]:
	get:
		return Graph.read(graph_kernel,"sites",_sites)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned sites projection")
			return
		_sites=value

var _contests: Dictionary = {}
var contests: Dictionary:
	get:
		return Graph.read(graph_kernel,"contests",_contests)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned contests projection")
			return
		_contests=value

var _cooldowns: Dictionary = {}
var cooldowns: Dictionary:
	get:
		return Graph.read(graph_kernel,"cooldowns",_cooldowns)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned cooldowns projection")
			return
		_cooldowns=value

var _retreats: Dictionary = {}
var retreats: Dictionary:
	get:
		return Graph.read(graph_kernel,"retreats",_retreats)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned retreats projection")
			return
		_retreats=value

var clock: float = 0.0
var clashes: int = 0
var takeovers: int = 0
var intensity: int=1
var owner_kernel=null

func reset() -> void:
	graph_kernel=null
	owner_kernel=null
	_sites.clear()
	_contests.clear()
	_cooldowns.clear()
	_retreats.clear()
	clock = 0.0
	clashes = 0
	takeovers = 0
	add_site("cave_1","cave",Vector2(350,642),80.0)
	add_site("shell_1","shell",Vector2(810,663),60.0)
	add_site("weed_1","weed",Vector2(1070,588),65.0)

func add_site(id: String, kind: String, pos: Vector2, radius: float, source: String = "") -> bool:
	if _sites.size()>=MAX_SITES or not pos.is_finite() or radius<20.0 or radius>180.0 or not kind in ["cave","shell","weed","anemone"]:
		return false
	for site in _sites:
		if site.id==id:
			return false
	Graph.append(graph_kernel,"sites",_sites,{"id":id,"kind":kind,"pos":pos,"radius":radius,"owner":"","source":source,"away_since":-1.0})
	return true

func remove_site_at(index:int) -> void:
	if index<0 or index>=_sites.size():
		return
	Graph.erase(graph_kernel,"contests",_contests,_sites[index].id)
	Graph.remove_at(graph_kernel,"sites",_sites,index)

# Local owner remains authoritative; remote UUID is never site.owner.
func active_remote_lease(site:Dictionary) -> Dictionary:
	var value:Variant=site.get("remoteLease")
	if not value is Dictionary or value.is_empty():
		return {}
	var until:Variant=value.get("until")
	var expiry:Variant=value.get("expiresAt")
	if OS.get_environment("NEONOCEAN_SHARED_V2_FRAME")!="1" or value.get("version")!=2 or not (until is int or until is float) or not (expiry is int or expiry is float) or not is_finite(float(until)) or not is_finite(float(expiry)) or float(until)<=clock or float(until)>clock+60.000001 or float(expiry)<=Time.get_unix_time_from_system() or float(expiry)>Time.get_unix_time_from_system()+60.000001:
		return {}
	return value

func arrival_matches(c:Dictionary,site:Dictionary,lease:Dictionary) -> bool:
	var marker:Variant=c.get("sharedTerritoryClaim")
	if not marker is Dictionary or marker.get("version")!=1 or marker.get("site")!=site.id or c.uuid!=lease.get("subject") or c.spec.id!=lease.get("species"):
		return false
	if not preload("res://core/shared_rendezvous.gd").valid_request(marker.get("transfer")):
		return false
	return marker.get("request")==lease.get("request") and marker.get("source")==lease.get("device") and marker.get("sourceScope")==lease.get("sourceScope") and marker.get("targetScope")==lease.get("targetScope") and marker.get("expiresAt")==lease.get("expiresAt") and c.stage=="adult" and float(c.health)>=55.0 and float(c.energy)>=35.0 and not c.get("brooding",false) and str(c.get("partner_uuid","")).is_empty() and not c.get("environment_risk",false) and not c.get("air_risk",false)

func matches(c: Dictionary, site: Dictionary) -> bool:
	return PREFERRED.get(c.spec.shape,[]).has(site.kind) and c.stage!="juvenile"

func owned(uid: String) -> Dictionary:
	for site in _sites:
		if site.owner==uid:
			return site.duplicate(true)
	return {}

func home_position(c: Dictionary, site: Dictionary) -> Vector2:
	var p: Vector2 = site.pos
	return Vector2(p.x,clampf(p.y,float(c.spec.min_y),float(c.spec.max_y)))

func goal(c: Dictionary) -> Dictionary:
	if not PREFERRED.has(c.spec.shape) or c.stage=="juvenile":
		return {}
	if _retreats.has(c.uuid):
		return {"pos":_retreats[c.uuid].pos,"action":"retreat"}
	for site in _sites:
		if _contests.has(site.id):
			var contest: Dictionary = _contests[site.id]
			if c.uuid in [contest.owner,contest.challenger]:
				var center:=home_position(c,site)
				var side: float=-1.0 if c.uuid==contest.owner else 1.0
				center.x+=side*(18.0+sin(clock*4.0)*10.0)
				return {"pos":center,"action":"challenge"}
	var home := owned(c.uuid)
	if not home.is_empty():
		var p := home_position(c,home)
		var phase: float = clock*0.38+float(c.phase)
		p.x += sin(phase)*float(home.radius)*0.45
		return {"pos":p,"action":"territory"}
	if float(_cooldowns.get(c.uuid,0.0))>clock:
		return {}
	var best: Dictionary = {}
	var score := INF
	for site in _sites:
		var lease:=active_remote_lease(site)
		if not lease.is_empty() and not arrival_matches(c,site,lease):
			continue
		if not matches(c,site):
			continue
		var d: float = c.pos.distance_to(home_position(c,site))
		var value: float = d+(0.0 if site.owner=="" else [240.0,100.0,35.0][intensity])
		var hint:Variant=c.get("sharedRendezvous")
		if hint is Dictionary and hint.get("kind")=="territory" and hint.get("site")==site.id and hint.get("target")==site.owner and float(hint.get("until",0))>clock:
			value*=Rendezvous.prefer(c,"territory",str(site.owner))
		if value<score:
			best = site
			score = value
	if best.is_empty():
		return {}
	return {"pos":home_position(c,best),"action":"territory"}

func strength(c: Dictionary, home: bool) -> float:
	return float(c.spec.scale)*Life.size_factor(c)*30.0+float(c.health)*0.24+float(c.energy)*0.24+float(c.genome.boldness)*16.0+float(c.personality.aggression)*6.0+(9.0 if home else 0.0)

func retreat(c: Dictionary, site: Dictionary) -> void:
	var p: Vector2 = c.pos
	var direction: float = -1.0 if p.x<float(site.pos.x) else 1.0
	if absf(p.x-float(site.pos.x))<1.0:
		direction = -1.0 if int(c.id)%2==0 else 1.0
	p.x = clampf(float(site.pos.x)+direction*(float(site.radius)+120.0),12.0,1268.0)
	Graph.put(graph_kernel,"retreats",_retreats,c.uuid,{"pos":p,"until":clock+8.0})
	Graph.put(graph_kernel,"cooldowns",_cooldowns,c.uuid,clock+[55.0,25.0,14.0][intensity])

# Shelter footprint is a bounded visual/ecological effect, never a mass source.
static func provider_radius(c:Dictionary,kind:String) -> float:
	var maturity:=0.55 if c.stage=="juvenile" else 0.85 if c.stage=="elder" else 1.0
	var condition:=clampf(float(c.health)/100.0,0.3,1.0)
	return clampf((100.0 if kind=="anemone" else 65.0)*maturity*sqrt(condition),20.0,100.0)

func sync_sources(live: Dictionary,biome:String="",dt:float=0.0) -> void:
	# Existing provider UUID anchors expand/contract with health and stage.
	for i in range(_sites.size()-1,-1,-1):
		var site:Dictionary=_sites[i]
		if site.source=="":
			continue
		var provider:Dictionary=live.get(site.source,{})
		if provider.is_empty() or float(provider.health)<=30.0 or not FoodWeb.region_allows(biome,provider.spec.id) or FoodWeb.HABITAT_PROVIDERS.get(provider.spec.id,"")!=site.kind:
			Graph.erase(graph_kernel,"contests",_contests,site.id)
			Graph.remove_at(graph_kernel,"sites",_sites,i)
		else:
			Graph.put(graph_kernel,"sites",site,"pos",provider.pos)
			var target:=provider_radius(provider,str(site.kind))
			# Living structure develops gradually; damage contracts shelter faster.
			# Existing site radius is already persisted. No stock is manufactured.
			var rate:=0.002 if target>float(site.radius) else 0.02
			Graph.put(graph_kernel,"sites",site,"radius",move_toward(float(site.radius),target,maxf(0.0,dt)*rate) if dt>0.0 else target)
	for c in live.values():
		var kind:String=FoodWeb.HABITAT_PROVIDERS.get(c.spec.id,"")
		if not kind.is_empty() and float(c.health)>30.0 and FoodWeb.region_allows(biome,c.spec.id):
			add_site(kind+"_"+str(c.uuid),kind,c.pos,provider_radius(c,kind),c.uuid)

# Bounded overlapping living cover, derived from persisted provider sites.
# This is a projected structural habitat index, not additional biomass,
# sediment carbon, coral carbonate, or a universal species preference.
func biogenic_cover(pos:Vector2) -> float:
	var uncovered:=1.0
	for site in _sites:
		if site.source=="" or not site.kind in ["weed","cave","anemone"]:
			continue
		var fraction:=clampf(1.0-pos.distance_to(site.pos)/maxf(20.0,float(site.radius)),0.0,1.0)
		uncovered*=1.0-0.5*fraction
	return clampf(1.0-uncovered,0.0,0.8)

func engaged(uid: String) -> bool:
	for contest in _contests.values():
		if uid==contest.owner or uid==contest.challenger:
			return true
	return false

# Site/provider changes are reconciled before the ownership transaction phase.
func bind_native_owners(motion) -> void:
	owner_kernel=null
	# The unified graph handle now owns site records; no per-step owner map import.
	if graph_kernel!=null:
		return
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")=="0" or not motion.active():
		return
	var kernel=motion.kernel
	if not kernel.has_method("owner_sync") or not kernel.has_method("owner_commit") or not kernel.has_method("owner_clear"):
		return
	var ids:=PackedStringArray()
	var opening:=PackedStringArray()
	for site in _sites:
		ids.append(str(site.id))
		opening.append(str(site.owner))
	if kernel.owner_sync(ids,opening):
		owner_kernel=kernel

func set_owner(site:Dictionary,uid:String) -> void:
	if owner_kernel!=null and not owner_kernel.owner_commit(str(site.id),str(site.owner),uid):
		owner_kernel.owner_clear()
		owner_kernel=null
	Graph.put(graph_kernel,"sites",site,"owner",uid)

func step(sim, live: Dictionary, social, dt: float) -> void:
	clock += dt
	for c in live.values():
		if c.has("sharedRendezvous"):
			Rendezvous.target(c,"territory",clock,live,sim.life.mode=="natural" and sim.ecology.environment_enabled)
	sync_sources(live,sim.ecology.biome_id,dt)
	# No expired marker survives an ordinary simulation interval. A failed
	# reservation does not revoke the committed migration itself.
	for c in live.values():
		if not c.has("sharedTerritoryClaim"):
			continue
		var marker:Variant=c.get("sharedTerritoryClaim")
		var retained:bool=false
		if marker is Dictionary and sim.life.mode=="natural" and sim.ecology.environment_enabled:
			for site in _sites:
				if site.id==marker.get("site") and site.owner=="":
					var lease:=active_remote_lease(site)
					retained=not lease.is_empty() and arrival_matches(c,site,lease)
					break
		if not retained:
			c.erase("sharedTerritoryClaim")
	bind_native_owners(sim.native_motion)
	for uid in _retreats.keys():
		if not live.has(uid) or float(_retreats[uid].until)<=clock:
			Graph.erase(graph_kernel,"retreats",_retreats,uid)
	for uid in _cooldowns.keys():
		if not live.has(uid) or float(_cooldowns[uid])<=clock:
			Graph.erase(graph_kernel,"cooldowns",_cooldowns,uid)
	for site in _sites:
		var lease:=active_remote_lease(site) if sim.life.mode=="natural" and sim.ecology.environment_enabled else {}
		if site.has("remoteLease") and lease.is_empty():
			Graph.put(graph_kernel,"sites",site,"remoteLease",{})
		if not lease.is_empty():
			var claimant:Dictionary=live.get(lease.get("subject",""),{})
			if site.owner=="" and not claimant.is_empty() and arrival_matches(claimant,site,lease) and matches(claimant,site) and claimant.pos.distance_to(home_position(claimant,site))<=float(site.radius) and owned(claimant.uuid).is_empty() and not claimant.get("protected",false) and not claimant.get("favorite",false) and str(claimant.get("companion_name","")).is_empty():
				set_owner(site,str(claimant.uuid))
				Graph.put(graph_kernel,"sites",site,"away_since",-1.0)
				Graph.put(graph_kernel,"sites",site,"remoteLease",{})
				claimant.erase("sharedTerritoryClaim")
				sim.life.emit(sim,"creature.territory.claim",claimant,"Home!",{"site":site.id})
			continue
		if site.owner!="" and (not live.has(site.owner) or not matches(live[site.owner],site)):
			set_owner(site,"")
			Graph.put(graph_kernel,"sites",site,"away_since",-1.0)
			Graph.erase(graph_kernel,"contests",_contests,site.id)
		if site.owner!="" and not _contests.has(site.id):
			var current_owner: Dictionary = live[site.owner]
			if current_owner.pos.distance_to(home_position(current_owner,site))>float(site.radius)+100.0:
				if float(site.away_since)<0.0:
					Graph.put(graph_kernel,"sites",site,"away_since",clock)
				elif clock-float(site.away_since)>=25.0:
					set_owner(site,"")
					Graph.put(graph_kernel,"sites",site,"away_since",-1.0)
					Graph.put(graph_kernel,"cooldowns",_cooldowns,current_owner.uuid,clock+12.0)
					sim.life.emit(sim,"creature.territory.release",current_owner,"Leaving",{"site":site.id})
			else:
				Graph.put(graph_kernel,"sites",site,"away_since",-1.0)
		if _contests.has(site.id):
			var duel: Dictionary = _contests[site.id]
			var a: Dictionary = live.get(duel.owner,{})
			var b: Dictionary = live.get(duel.challenger,{})
			if a.is_empty() or b.is_empty() or site.owner!=duel.owner or not matches(b,site):
				Graph.erase(graph_kernel,"contests",_contests,site.id)
				continue
			if a.action=="escape" or b.action=="escape" or b.pos.distance_to(home_position(b,site))>float(site.radius)+45.0 or a.pos.distance_to(home_position(a,site))>float(site.radius)+70.0:
				Graph.put(graph_kernel,"cooldowns",_cooldowns,b.uuid,clock+12.0)
				Graph.erase(graph_kernel,"contests",_contests,site.id)
				continue
			if clock<float(duel.due):
				continue
			var score_a:=strength(a,true)
			var score_b:=strength(b,false)
			var winner: Dictionary = a if score_a>=score_b else b
			var loser: Dictionary = b if winner.uuid==a.uuid else a
			clashes += 1
			for c in [a,b]:
				Vitals.adjust(c,Vitals.ENERGY,-8.0,sim.vitals_kernel)
				Vitals.adjust(c,Vitals.STRESS,8.0,sim.vitals_kernel)
			# Preserve nonlethal floor and historical health attribution.
			Vitals.damage(loser,5.0,1.0,sim.vitals_kernel)
			social.observe(a,b,"rival",sim.ecology.clock,winner.uuid)
			var extra:Dictionary={"opponent":loser.uuid,"site":site.id}
			var hint:Variant=b.get("sharedRendezvous")
			if not sim.lifecycle_fault and hint is Dictionary and hint.get("kind")=="territory" and hint.get("site")==site.id:
				var evidence:=Rendezvous.complete(b,"territory",str(a.uuid),clock,live,sim.life.mode=="natural" and sim.ecology.environment_enabled)
				if not evidence.is_empty():
					evidence["sharedOutcome"]="territory_won" if winner.uuid==b.uuid else "territory_lost"
					extra.merge(evidence)
			sim.life.emit(sim,"creature.territory.clash",winner,"CLASH!",extra)
			if winner.uuid!=a.uuid:
				set_owner(site,str(winner.uuid))
				Graph.put(graph_kernel,"sites",site,"away_since",-1.0)
				takeovers += 1
				sim.life.emit(sim,"creature.territory.takeover",winner,"Mine!",{"site":site.id})
			retreat(loser,site)
			sim.life.emit(sim,"creature.territory.retreat",loser,"Retreat",{"site":site.id})
			Graph.put(graph_kernel,"cooldowns",_cooldowns,winner.uuid,clock+[25.0,12.0,7.0][intensity])
			Graph.erase(graph_kernel,"contests",_contests,site.id)
			continue
		for c in live.values():
			if not matches(c,site) or c.action in ["escape","surface"] or not str(c.partner_uuid).is_empty() or _retreats.has(c.uuid) or engaged(c.uuid) or float(_cooldowns.get(c.uuid,0.0))>clock:
				continue
			if c.pos.distance_to(home_position(c,site))>float(site.radius) or not owned(c.uuid).is_empty():
				continue
			if site.owner=="":
				set_owner(site,str(c.uuid))
				Graph.put(graph_kernel,"sites",site,"away_since",-1.0)
				sim.life.emit(sim,"creature.territory.claim",c,"Home!",{"site":site.id})
				break
			var owner: Dictionary = live[site.owner]
			if owner.action in ["escape","surface","courtship"] or not str(owner.partner_uuid).is_empty() or engaged(owner.uuid) or float(_cooldowns.get(owner.uuid,0.0))>clock:
				continue
			if owner.pos.distance_to(home_position(owner,site))>float(site.radius)+70.0:
				continue
			if float(c.genome.boldness)<[0.5,0.18,0.05][intensity] or float(c.personality.territoriality)<0.5 or float(c.energy)<[55.0,35.0,28.0][intensity] or float(c.health)<45.0:
				retreat(c,site)
				continue
			Graph.put(graph_kernel,"contests",_contests,site.id,{"owner":owner.uuid,"challenger":c.uuid,"due":clock+2.0})
			sim.life.emit(sim,"creature.territory.warning",owner,"!",{"opponent":c.uuid,"site":site.id})
			break
