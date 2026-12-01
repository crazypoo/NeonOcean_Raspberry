extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Life=preload("res://core/life_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Scenes=preload("res://core/scene_engine.gd")
var failures:=0
func check(ok:bool,label:String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func pair(sim,sid:String) -> Array:
	var spec: Dictionary=sim.population_definitions()[sid]
	var a: Dictionary=sim._spawn_individual(spec,Vector2(600,300),1.0)
	var b: Dictionary=sim._spawn_individual(spec,Vector2(610,300),-1.0)
	a.sex="female"
	b.sex="male"
	for c in [a,b]:
		sim.life.update_lineage_field(str(c.uuid),"sex",c.sex)
		c.age_seconds=float(Life.profile(c)[1])*1.25
		c.stage="adult"
		c.cooldown_until=0.0
		c.satiety=95.0
	return [a,b]
func empty():
	var sim=Sim.new()
	sim.setup(42,false)
	sim.world_ready=true
	return sim
func _initialize() -> void:
	var sim=empty()
	var defs:Dictionary=sim.population_definitions()
	check(defs.size()==120 and Life.REPRODUCTION.size()==120,"120 explicit reproductive policies")
	for sid in defs:
		var c:Dictionary={"spec":defs[sid]}
		var p:=Life.reproductive_policy(c)
		check(p.size()==7 and p[0] in ["egg","live","bud","male_brood"] and p[2]>=1 and p[3]>=p[2],"valid "+sid)
		check(Life.REAL_AGE.has(sid),"age "+sid)
	for sid in ["emperor_penguin","sea_turtle","green_sea_turtle","chum_salmon","west_indian_ocean_coelacanth","greenland_shark","ringed_seal"]:
		var s=empty()
		var p:=pair(s,sid)
		var before:int=s.life.reserved_count()
		s.life.start_brood(s,p[0],p[1],1)
		check(s.life.broods.is_empty() and s.life.reserved_count()==before,"blocked habitat "+sid)
		s.life.step(s,1.0)
		check(s.life.pairs.is_empty(),"blocked courtship "+sid)
	check(Life.reproductive_policy({"spec":defs["west_indian_ocean_coelacanth"]})[0]=="live","coelacanth live birth")
	check(Life.reproductive_policy({"spec":defs["emperor_penguin"]})[2]==1 and Life.reproductive_policy({"spec":defs["emperor_penguin"]})[3]==1,"emperor single egg")
	var manta=empty()
	manta.ecology.temperature=26.0
	var m:=pair(manta,"reef_manta_ray")
	manta.life.start_brood(manta,m[0],m[1],5)
	check(manta.life.broods.size()==1,"manta conception")
	if manta.life.broods.size()==1:
		check(manta.life.broods[0].kind=="live" and manta.life.broods[0].count==1,"manta live single pup")
		manta.life.update_brood_field(0,"remaining_biological",3.0)
		manta.life.time_scale=2
		manta.life.breeding_enabled=false
		manta.life.tick(manta,1.0)
		check(manta.life.broods[0].remaining_biological==1.0,"existing pregnancy advances")
		var scenes=Scenes.new()
		var raw:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(manta,scenes)))
		var restored=empty()
		check(Snapshot.restore(restored,raw),"restore active pregnancy")
		restored.life.tick(restored,1.0)
		check(restored.life.births==1 and restored.life.broods.is_empty(),"exactly one birth after restore")
	var horse=empty()
	var h:=pair(horse,"seahorse")
	horse.life.start_brood(horse,h[0],h[1],2)
	check(horse.life.broods.size()==1 and h[1].brooding and not h[0].brooding,"male brood")
	check(float(h[0].get("breeding_age_until",0))>h[0].age_seconds,"female spacing")
	var oct=empty()
	oct.ecology.temperature=12.0
	var o:=pair(oct,"giant_pacific_octopus")
	oct.life.start_brood(oct,o[0],o[1],1)
	check(oct.life.broods.size()==1 and o[0].reproduction_completed and o[1].reproduction_completed,"single reproductive episode")
	oct.life.start_brood(oct,o[0],o[1],1)
	check(oct.life.broods.size()==1,"second episode rejected")
	var old:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(oct,Scenes.new())))
	for c in old.world.creatures:
		c.erase("reproduction_completed")
		c.erase("reproduction_policy_version")
	var recovered=empty()
	check(Snapshot.restore(recovered,old),"old policy snapshot")
	check(recovered.creatures[0].uuid==o[0].uuid and recovered.creatures[0].age_seconds==o[0].age_seconds,"age and identity untouched")
	check(recovered.creatures[0].reproduction_completed and recovered.creatures[1].reproduction_completed,"previous reproductive episode inferred from brood")
	var cold=empty()
	cold.ecology.temperature=28.0
	var f:=pair(cold,"atlantic_cod")
	cold.life.start_brood(cold,f[0],f[1],1)
	check(cold.life.broods.is_empty(),"temperature gate")
	cold.ecology.temperature=10.0
	cold.ecology.oxygen=20.0
	cold.life.start_brood(cold,f[0],f[1],1)
	check(cold.life.broods.is_empty(),"oxygen gate")
	cold.ecology.oxygen=90.0
	cold.life.start_brood(cold,f[0],f[1],1)
	check(cold.life.broods.size()==1,"suitable water")
	# Two simultaneous courtships occupy the last two slots. Converting one
	# must not steal or suppress the other reservation.
	var cap=empty()
	var one:=pair(cap,"dolphin")
	var two:=pair(cap,"orca")
	var filler:Dictionary=defs["seaweed"]
	for i in range(94):
		var plant:Dictionary=cap._spawn_individual(filler,Vector2(800,620),1.0)
		plant.cooldown_until=10000.0
	cap.life.pairs.assign([{"a":one[0].uuid,"b":one[1].uuid,"ready":0.0,"expires":90.0,"count":1},{"a":two[0].uuid,"b":two[1].uuid,"ready":0.0,"expires":90.0,"count":1}])
	cap.life.step(cap,1.0)
	check(cap.life.pairs.is_empty() and cap.life.broods.size()==2 and cap.life.reserved_count()==2,"concurrent courtship capacity")
	print("OCEAN-WORLD-058: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
