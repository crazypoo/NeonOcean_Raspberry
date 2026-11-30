extends RefCounted
## Bounded lazy cache of SVG-rasterized sprites; no viewport readbacks, no per-frame line tessellation.
const Geometry=preload("res://render/creature_geometry.gd")
const SHAPES=["fish","shark","orca","whale","dolphin","seal","squid","shrimp","jelly","clownfish","seahorse","octopus","krill","crab","hermit","turtle","coral","anemone","starfish","snail","seaweed","phyto","zoo","humpback","pilot","sperm"]
const FRAMES=12
const MAX_CACHED_FRAMES=384
const MAX_PENDING=96
const SIZE=208
const ORIGIN=104
var geometry=Geometry.new()
var textures: Dictionary={}
var stripe_textures: Dictionary={}
var pending: Array[String]=[]
var generation_us:=0
var failed:=false
var resolved_key: String=""
var active_tier: int=-1
# Low-memory mode retains every shape, but caches six animation poses instead of twelve.
var frame_stride: int=1
var atlas_enabled:=false
const ATLAS_CELL=212
const ATLAS_SIZE=848
const ATLAS_SLOTS=16
var atlas_pages: Array[Dictionary]=[]
var atlas_regions: Dictionary={}
var atlas_count:=0

func frequency(shape: String) -> float:
	if shape in ["whale","orca","turtle","humpback","sperm"]:
		return 2.4
	if shape in ["squid","shrimp","krill","pilot"]:
		return 12.0
	return 7.0

func clear_cache() -> void:
	textures.clear()
	stripe_textures.clear()
	pending.clear()
	atlas_pages.clear()
	atlas_regions.clear()
	atlas_count=0
	resolved_key=""
	active_tier=-1

func request(shape: String,frame: int,tier: int) -> Texture2D:
	frame=quantize_frame(frame)
	if active_tier!=tier:
		clear_cache()
		active_tier=tier
	resolved_key=""
	if not SHAPES.has(shape):
		return null
	var key: String="%s:%d:%d" % [shape,frame,tier]
	if textures.has(key):
		resolved_key=key
		return textures[key]
	var base_key: String="%s:0:%d" % [shape,tier]
	if textures.size()+pending.size()<MAX_CACHED_FRAMES and pending.size()<MAX_PENDING and not textures.has(base_key) and not pending.has(base_key):
		pending.push_front(base_key)
	if textures.size()+pending.size()<MAX_CACHED_FRAMES and pending.size()<MAX_PENDING and not pending.has(key):
		pending.append(key)
	# Until the animated variant is ready, use a previously generated frame.
	for i in range(FRAMES):
		var other: String="%s:%d:%d" % [shape,i,tier]
		if textures.has(other):
			resolved_key=other
			return textures[other]
	return null

func build_one() -> void:
	if pending.is_empty():
		return
	var started:=Time.get_ticks_usec()
	var key: String=pending.pop_front()
	var parts:=key.split(":")
	var shape: String=parts[0]
	var frame:=int(parts[1])
	var tier:=int(parts[2])
	var angle:=float(frame)*TAU/FRAMES
	# One normalized cycle; tentacles and limbs remain animated in the cached path.
	var t:=angle/2.0 if shape in ["squid","jelly","anemone"] else (angle/3.0 if shape=="octopus" else (angle/1.2 if shape=="seaweed" else angle/8.0))
	var strokes: Array[Dictionary]=geometry.generate(shape,t,sin(angle)*5.0,Color.WHITE,frame)
	var svg:=svg_for(strokes,tier,false)
	var image:=Image.new()
	if image.load_svg_from_string(svg)!=OK:
		failed=true
		return
	textures[key]=store_texture(key,image)
	if shape=="clownfish":
		var stripe:=Image.new()
		if stripe.load_svg_from_string(svg_for(strokes,tier,true))==OK:
			stripe_textures[key]=store_texture(key+":stripe",stripe)
	generation_us=Time.get_ticks_usec()-started

func stripe(shape: String,frame: int,tier: int) -> Texture2D:
	return stripe_textures.get(resolved_key)

func svg_for(strokes: Array[Dictionary],tier: int,stripes: bool) -> String:
	var svg: String='<svg xmlns="http://www.w3.org/2000/svg" width="208" height="208" viewBox="-104 -104 208 208">'
	for stroke in strokes:
		var is_stripe: bool=stroke.color!=Color.WHITE
		if is_stripe!=stripes:
			continue
		var points:=PackedStringArray()
		for p in stroke.points:
			points.append("%.2f,%.2f" % [p.x,p.y])
		var coords: String=" ".join(points)
		var width: float=stroke.width
		var layers: Array=[Vector2(width,1.0)]
		if tier==1:
			layers.push_front(Vector2(width*2.0,0.24))
		elif tier==2:
			layers.push_front(Vector2(width*2.0,0.24))
			layers.push_front(Vector2(width*3.8,0.10))
		for layer in layers:
			svg+='<polyline points="%s" fill="none" stroke="#ffffff" stroke-width="%.2f" stroke-opacity="%.2f" stroke-linecap="round" stroke-linejoin="round"/>' % [coords,layer.x,layer.y]
	return svg+"</svg>"

func quantize_frame(frame: int) -> int:
	var stride:=clampi(frame_stride,1,4)
	var wrapped:=posmod(frame,FRAMES)
	return wrapped-posmod(wrapped,stride)

func frame_for(shape: String,time: float,phase: float) -> int:
	var rate: float=frequency(shape)
	if shape in ["squid","jelly","anemone"]:
		rate=2.0
	elif shape=="octopus":
		rate=3.0
	elif shape=="seaweed":
		rate=1.2
	elif shape in ["crab","hermit"]:
		rate=8.0
	return quantize_frame(int(floor(fposmod(time*rate+phase,TAU)*FRAMES/TAU)))

# Optional small atlas pages. Updates upload one page only when a new animation frame is baked.
# 2px transparent border prevents sampling adjacent sprites; default separate textures remain available.
func store_texture(key: String,image: Image) -> Texture2D:
	if not atlas_enabled:
		return ImageTexture.create_from_image(image)
	var page_id:=floori(float(atlas_count)/ATLAS_SLOTS)
	var slot:=atlas_count%ATLAS_SLOTS
	if page_id>=atlas_pages.size():
		var page:=Image.create(ATLAS_SIZE,ATLAS_SIZE,false,Image.FORMAT_RGBA8)
		page.fill(Color.TRANSPARENT)
		atlas_pages.append({"image":page,"texture":ImageTexture.create_from_image(page)})
	var item: Dictionary=atlas_pages[page_id]
	image.convert(Image.FORMAT_RGBA8)
	var origin:=Vector2i((slot%4)*ATLAS_CELL+2,floori(float(slot)/4.0)*ATLAS_CELL+2)
	item.image.blit_rect(image,Rect2i(0,0,SIZE,SIZE),origin)
	item.texture.update(item.image)
	atlas_regions[key]=Rect2(Vector2(origin),Vector2(SIZE,SIZE))
	atlas_count+=1
	return item.texture

func region(stripe_layer: bool) -> Rect2:
	return atlas_regions.get(resolved_key+(":stripe" if stripe_layer else ""),Rect2())
