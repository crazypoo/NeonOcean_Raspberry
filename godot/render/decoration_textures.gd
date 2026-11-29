extends RefCounted
const Geometry=preload("res://render/decoration_geometry.gd")
const Cache=preload("res://render/creature_cache.gd")
const STATIC_KINDS=["cave","shell","rock","wreck","chest"]
var geometry=Geometry.new()
var raster=Cache.new()
var textures: Dictionary={}
var active_tier: int=-1
func get_texture(kind: String,tier: int) -> Texture2D:
	if not STATIC_KINDS.has(kind):
		return null
	if active_tier!=tier:
		textures.clear()
		active_tier=tier
	var key: String="%s:%d" % [kind,tier]
	if textures.has(key):
		return textures[key]
	var image:=Image.new()
	if image.load_svg_from_string(raster.svg_for(geometry.generate_decor(kind,0.0),tier,false))!=OK:
		return null
	var tex:=ImageTexture.create_from_image(image)
	textures[key]=tex
	return tex
