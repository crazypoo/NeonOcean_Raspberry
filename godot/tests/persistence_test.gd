extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
var failures:=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func _initialize() -> void:
	var a=Sim.new()
	a.setup(88)
	var scenes=Scenes.new()
	scenes.start(a)
	var parent: Dictionary=a.creatures[0]
	var mate: Dictionary=a.creatures[1]
	var child: Dictionary=a.spawn_child(parent.spec,parent.pos,[parent.uuid,mate.uuid],parent.genome,1)
	parent.health=72.5
	parent.protected=true
	a.life.clock=87.0
	a.life.time_scale=30
	a.life.tick(a,0.5)
	a.life.start_brood(a,parent,mate,2)
	a.ecology.oxygen=61.5
	a.ecology.territory.sites[0].owner=parent.uuid
	a.ecology.social.observe(parent,mate,"rival",10.0,mate.uuid)
	a.drop_food(500,3)
	a.ecology.add_waste(Vector2(550,640),2.0)
	var uid: String=parent.uuid
	var child_uid: String=child.uuid
	var encoded:=JSON.stringify(Snapshot.capture(a,scenes))
	var raw: Dictionary=JSON.parse_string(encoded)
	var b=Sim.new()
	b.setup(99)
	check(Snapshot.restore(b,raw),"restore snapshot")
	check(b.creatures.size()==a.creatures.size() and b.creatures[0].uuid==uid,"stable individual identities")
	check(b.creatures[0].pos==parent.pos and b.creatures[0].health==72.5 and b.creatures[0].protected,"position and condition")
	check(b.life.lineage[uid].children.has(child_uid) and b.life.broods.size()==1 and b.life.reserved_count()==2,"lineage and brood reservation")
	check(b.life.broods[0].pos==a.life.broods[0].pos and b.life.clock==87.0,"brood position and clock")
	check(b.ecology.territory.sites[0].owner==uid and b.ecology.social.relations.size()==1,"territory and social memory")
	check(b.ecology.oxygen==61.5 and b.ecology.detritus.size()==1 and b.foods.size()==3,"water and particles")
	check(a.rng.state==b.rng.state and a.life.rng.state==b.life.rng.state,"lossless RNG state")
	check(b.life.time_scale==30 and b.life.accumulator==0.5 and b.life.age_credit==15.0,"partial age interval restored")
	check(Snapshot.compensate(b,3600.0,false)==0,"offline opt-in")
	var clock: float=b.life.clock
	check(Snapshot.compensate(b,3600.0,true)==300 and b.life.clock==clock+300,"bounded offline clock")
	b.tick()
	var bad: Dictionary=raw.duplicate(true)
	bad.world.erase("creatures")
	check(not Snapshot.restore(b,bad),"reject malformed snapshot")
	# Admin population changes survive snapshot restore, without natural death or scene refill.
	var p=Sim.new()
	p.setup(7)
	var ps=Scenes.new()
	ps.start(p)
	var base_count:int=p.creatures.size()
	var add_cmd:Dictionary={"op":"population_add","speciesId":"sea_turtle","count":1,"revision":0,"request":"00000000-0000-4000-8000-000000000001"}
	var added:Dictionary=p.population_mutate(add_cmd)
	check(added.get("ok",false) and p.creatures.size()==base_count+1,"population add")
	var added_uid:String=added.affected[0]
	check(p.population_mutate(add_cmd)==added and p.creatures.size()==base_count+1,"idempotent add")
	var stale:Dictionary=add_cmd.duplicate()
	stale.request="00000000-0000-4000-8000-000000000002"
	check(not p.population_mutate(stale).ok,"stale revision rejected")
	var remove_cmd:Dictionary={"op":"population_remove","speciesId":"sea_turtle","uuid":added_uid,"revision":1,"request":"00000000-0000-4000-8000-000000000003"}
	check(p.population_mutate(remove_cmd).ok and p.creatures.size()==base_count and p.life.deaths==0,"manual removal separate from death")
	check(p.life.lineage[added_uid].has("removed_at"),"manual removal lineage marker")
	var restored=Sim.new()
	restored.setup(8)
	var saved:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(p,ps)))
	check(Snapshot.restore(restored,saved),"population snapshot restored")
	check(restored.population_revision==2 and restored.population_managed.has("sea_turtle"),"population metadata persists")
	var replay:Dictionary=restored.population_mutate(add_cmd)
	check(replay==added and restored.creatures.size()==base_count,"durable duplicate receipt")
	var wire_replay:Dictionary=JSON.parse_string(JSON.stringify(add_cmd))
	check(restored.population_mutate(wire_replay)==added,"JSON numeric wire replay")
	wire_replay.count=2
	check(not restored.population_mutate(wire_replay).ok and restored.creatures.size()==base_count,"same request different count rejected")
	var page:Dictionary=restored.population_catalog()
	check(page.species.size()==12 and page.next!=null,"bounded population catalog")
	check(restored.population_catalog(str(page.next)).species[0].id>page.species[-1].id,"catalog cursor")
	print("world persistence tests: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
