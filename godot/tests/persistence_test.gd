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
	check(Snapshot.compensate(b,3600.0,false)==0,"offline opt-in")
	var clock: float=b.life.clock
	check(Snapshot.compensate(b,3600.0,true)==300 and b.life.clock==clock+300,"bounded offline clock")
	b.tick()
	var bad: Dictionary=raw.duplicate(true)
	bad.world.erase("creatures")
	check(not Snapshot.restore(b,bad),"reject malformed snapshot")
	print("world persistence tests: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
