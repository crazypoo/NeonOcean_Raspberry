extends SceneTree
const Sim = preload("res://core/ocean_simulation.gd")
const Catalog = preload("res://core/resource_catalog.gd")

func _initialize() -> void:
	var sim = Sim.new()
	if not sim.setup():
		quit(1)
		return
	var spec := {"id":"rainbow_fish", "shape":"fish", "color":"#FF85D4", "scale":0.65, "speed":64, "food":["flake"], "count":4, "school":true, "min_y":130, "max_y":520}
	var catalog = Catalog.new()
	catalog.sim = sim
	catalog.path = "user://test-resource-catalog-%s.json" % str(Time.get_ticks_usec())
	var file := FileAccess.open(catalog.path, FileAccess.WRITE)
	if file == null:
		quit(1)
		return
	var data := {"schemaVersion":1, "revision":1, "species":{"rainbow_fish":{"active":"1.0.0","versions":{"1.0.0":{"spec":spec}}}}}
	file.store_string(JSON.stringify(data))
	file.close()
	var original_count: int = sim.creatures.size()
	catalog.refresh()
	var ok: bool = sim.creatures.size() == original_count and catalog.revision == 1
	var loaded:Dictionary=sim.population_catalog("","rainbow_fish")
	ok=ok and loaded.species.size()==1 and loaded.species[0].engineLoaded
	var stale:Dictionary=sim.population_mutate({"op":"population_add","speciesId":"rainbow_fish","count":4,"revision":sim.population_revision,"request":"00000000-0000-4000-8000-000000000001","resourceVersion":"2.0.0"})
	ok=ok and not stale.ok and stale.error=="catalog_unavailable"
	var added:Dictionary=sim.population_mutate({"op":"population_add","speciesId":"rainbow_fish","count":4,"revision":sim.population_revision,"request":"00000000-0000-4000-8000-000000000001","resourceVersion":"1.0.0"})
	ok=ok and added.ok and sim.creatures.size()==original_count+4
	if not ok:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(catalog.path))
		quit(1)
		return
	var individual: Dictionary = sim.creatures[original_count]
	var old_id: int = individual.id
	var old_uuid: String = individual.uuid
	var old_genome: Dictionary = individual.genome.duplicate(true)
	var old_age: float = individual.age_seconds
	individual.satiety = 41.0
	catalog.refresh()
	ok = ok and sim.creatures.size() == original_count + 4
	var updated := spec.duplicate(true)
	updated.color = "#55FFFF"
	sim.apply_installed_species({"rainbow_fish":updated})
	ok = ok and individual.id == old_id and individual.satiety == 41.0 and individual.spec.color == "#FF85D4" and individual.spec.resourceVersion=="1.0.0" and individual.uuid == old_uuid and individual.genome == old_genome and individual.age_seconds == old_age
	sim.apply_installed_species({})
	ok = ok and sim.creatures.size() == original_count + 4 and sim.installed_specs.is_empty()
	ok=ok and sim.population_catalog("","rainbow_fish").species[0].engineLoaded==false
	var replay:Dictionary=sim.population_mutate({"op":"population_add","speciesId":"rainbow_fish","count":4,"revision":int(added.revision)-1,"request":"00000000-0000-4000-8000-000000000001","resourceVersion":""})
	ok=ok and replay==added and sim.creatures.size()==original_count+4
	var denied:Dictionary=sim.population_mutate({"op":"population_add","speciesId":"rainbow_fish","count":1,"revision":sim.population_revision,"request":"00000000-0000-4000-8000-000000000002","resourceVersion":""})
	ok=ok and not denied.ok and denied.error=="species_unavailable"
	ok=ok and sim.spawn_child(individual.spec,individual.pos,[],individual.genome,1).is_empty()
	sim.apply_installed_species({"rainbow_fish":spec})
	ok = ok and sim.creatures.size() == original_count + 4 and individual.spec.color == "#FF85D4"
	DirAccess.remove_absolute(ProjectSettings.globalize_path(catalog.path))
	print("resource catalog tests: ", "PASS" if ok else "FAIL")
	quit(0 if ok else 1)
