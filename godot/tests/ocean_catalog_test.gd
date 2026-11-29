extends SceneTree
const Catalog=preload("res://core/ocean_catalog.gd")
var failures:=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func _initialize() -> void:
	var catalog=Catalog.new()
	check(catalog.load_catalog(),"read bundled ocean catalog")
	check(catalog.catalog_version()==1 and catalog.oceans().size()==5,"five oceans")
	var count:=0
	for ocean in catalog.oceans():
		var rows: Array=catalog.biomes(ocean.id)
		check(rows.size()==3,"three habitats per ocean")
		count+=rows.size()
		for b in rows:
			check(b.activation=="catalog_only" and b.seedCapacity<=80,"preview only")
			check(catalog.biome(b.id).id==b.id,"stable lookup")
			var copy: Dictionary=catalog.biome(b.id)
			copy.clear()
			check(not catalog.biome(b.id).is_empty(),"detached records")
	check(count==15 and catalog.biome("unknown").is_empty(),"complete catalog")
	print("ocean catalog: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
