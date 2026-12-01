extends RefCounted
## Frame-scoped observations; never consumes the canonical simulation RNG.
const Micro = preload("res://core/microhabitat_v1.gd")
const Regions = preload("res://core/region_index.gd")
const MAX_ROWS: int = 1000
const FRAME_BUDGET: int = 6400
const SIGNAL_LIMIT: int = 64
const MAX_AGE: float = 5.0
var _epoch: int = -1
var _frame: int = 0
var _clock: float = -1.0
var _rows: Dictionary = {}
var _cells: Dictionary = {}
var _remaining: int = FRAME_BUDGET
var _signals: Array[Dictionary] = []
var _cache: Dictionary = {}
var _layout: Dictionary = {}

# Species-specific qualitative source evidence. All ranges below remain
# logical-pixel gameplay parameters, not physical detection measurements.
const SCIENCE: Dictionary = {
	"orca":{"acousticMode":"echolocation","source":"https://www.fisheries.noaa.gov/feature-story/why-cant-killer-whales-find-and-capture-food-ocean-too-noisy","acousticRange":420.0},
	"blue_whale":{"acousticMode":"low_frequency_calls","source":"https://www.fisheries.noaa.gov/new-england-mid-atlantic/science-data/marine-mammal-acoustics","acousticRange":420.0},
	"humpback_whale":{"acousticMode":"low_frequency_calls","source":"https://www.fisheries.noaa.gov/new-england-mid-atlantic/science-data/marine-mammal-acoustics","acousticRange":420.0},
	"north_atlantic_right_whale":{"acousticMode":"low_frequency_calls","source":"https://www.fisheries.noaa.gov/new-england-mid-atlantic/science-data/marine-mammal-acoustics","acousticRange":420.0},
	"shark":{"chemicalMode":"olfaction","disturbanceMode":"lateral_line","source":"https://ocean.si.edu/ocean-life/sharks-rays/sharks","chemicalRange":180.0},
	"tiger_shark":{"chemicalMode":"olfaction_group_inference","disturbanceMode":"lateral_line_group_inference","source":"https://ocean.si.edu/ocean-life/sharks-rays/sharks","chemicalRange":180.0},
	"greenland_shark":{"chemicalMode":"olfaction_group_inference","disturbanceMode":"lateral_line_group_inference","source":"https://ocean.si.edu/ocean-life/sharks-rays/sharks","chemicalRange":180.0},
	"whale_shark":{"chemicalMode":"olfaction_group_inference","disturbanceMode":"lateral_line_group_inference","source":"https://ocean.si.edu/ocean-life/sharks-rays/sharks","chemicalRange":180.0}
}

static func profile(spec: Dictionary) -> Dictionary:
	var shape: String = str(spec.get("shape",""))
	var benthic: bool = shape in ["octopus","crab","hermit","starfish","snail","shrimp"]
	var cetacean: bool = shape in ["orca","dolphin","whale","humpback","pilot","sperm"]
	var result: Dictionary = {"speciesId":str(spec.get("id","unknown")),"visualRange":180.0 if benthic else 300.0,"halfAngle":PI*0.65 if benthic else PI*0.45,"acousticRange":420.0 if cetacean else 120.0,"chemicalRange":180.0 if shape in ["shark","crab","octopus"] else 80.0,"disturbanceRange":100.0,"evidence":"game_approximation","source":"existing ocean_behavior shape groups; gameplay coefficients, not measured species ranges"}
	var reviewed: Dictionary = SCIENCE.get(str(spec.get("id","")),{})
	result["rangeUnit"]="logicalPixel"
	result["rangeEvidence"]="game_approximation"
	result["speciesEvidence"]="group_proxy_unreviewed" if reviewed.is_empty() else "qualitative_source_not_measured_range"
	if not reviewed.is_empty():
		result.merge(reviewed,true)
	return result

func begin(epoch: int, clock: float, rows: Array, layout: Dictionary) -> bool:
	if epoch<0 or not is_finite(clock) or clock<0.0 or rows.size()>MAX_ROWS or layout.is_empty():
		return false
	var next_rows: Dictionary = {}
	var cells: Dictionary = {}
	for raw in rows:
		if not raw is Dictionary or not raw.get("uuid") is String or not raw.get("pos") is Vector2:
			return false
		var uid: String = raw.uuid
		var pos: Vector2 = raw.pos
		var velocity: Variant = raw.get("vel",Vector2.ZERO)
		var color: Variant = raw.get("color",Color.GRAY)
		if uid.is_empty() or next_rows.has(uid) or not Micro.in_world(pos) or not velocity is Vector2 or not velocity.is_finite() or not color is Color:
			return false
		if not is_finite(color.r) or not is_finite(color.g) or not is_finite(color.b):
			return false
		next_rows[uid] = {"uuid":uid,"pos":pos,"vel":velocity,"color":color}
		var cell: int = Regions.cell(pos)
		if not cells.has(cell):
			cells[cell] = []
		cells[cell].append(uid)
	if epoch!=_epoch or clock<_clock or layout!=_layout:
		_signals.clear()
	_epoch=epoch
	_frame+=1
	_clock=clock
	_rows=next_rows
	_cells=cells
	_layout=layout.duplicate(true)
	_remaining=FRAME_BUDGET
	_cache.clear()
	var retained: Array[Dictionary] = []
	for signal_row in _signals:
		if _rows.has(signal_row.uid) and _clock-float(signal_row.at)<=MAX_AGE:
			retained.append(signal_row)
	_signals=retained
	return true

func emit_perception_signal(uid: String, kind: String, strength: float) -> bool:
	if not _rows.has(uid) or kind not in ["acoustic","chemical"] or not is_finite(strength) or strength<=0.0 or strength>1.0 or _signals.size()>=SIGNAL_LIMIT:
		return false
	var row: Dictionary = _rows[uid]
	_signals.append({"uid":uid,"kind":kind,"position":row.pos,"at":_clock,"strength":strength})
	_cache.clear()
	return true

static func noise(seed: int, epoch: int, uid: String, target: String) -> float:
	var value: int = hash("%d:%d:%s:%s"%[seed,epoch,uid,target])
	return float(posmod(value,1001))/1000.0

static func contrast(a: Color, b: Color) -> float:
	return clampf(Vector3(a.r-b.r,a.g-b.g,a.b-b.b).length()/sqrt(3.0),0.0,1.0)

func query(uid: String, spec: Dictionary, heading: Vector2, light: float, turbidity: float, background: Color, flow: Vector2, seed: int) -> Dictionary:
	if not _rows.has(uid) or not heading.is_finite() or heading.length_squared()<0.000001 or not is_finite(light) or not is_finite(turbidity) or turbidity<1.0 or not flow.is_finite() or not is_finite(background.r) or not is_finite(background.g) or not is_finite(background.b):
		return {}
	var cfg: Dictionary = profile(spec)
	var key: String = str([uid,cfg,heading,light,turbidity,background,flow,seed])
	if _cache.has(key):
		return _cache[key].duplicate(true)
	if _cache.size()>=MAX_ROWS or _remaining<=0:
		return {"observations":[],"checked":0,"saturated":true}
	var origin: Vector2 = _rows[uid].pos
	var radius: float = maxf(float(cfg.visualRange),float(cfg.disturbanceRange))
	var lo: int = Regions.cell(origin-Vector2.ONE*radius)
	var hi: int = Regions.cell(origin+Vector2.ONE*radius)
	var found: Array[Dictionary] = []
	var checked: int = 0
	var limit: int = mini(Micro.MAX_CANDIDATES,_remaining)
	var saturated: bool = false
	for y in range(floori(float(lo)/float(Regions.COLS)),floori(float(hi)/float(Regions.COLS))+1):
		for x in range(lo%Regions.COLS,hi%Regions.COLS+1):
			var bucket: Array = _cells.get(y*Regions.COLS+x,[])
			# Rotate dense buckets across frames; no permanent first-row bias.
			for slot in range(bucket.size()):
				var target: String = str(bucket[(slot+_frame)%bucket.size()])
				if target==uid:
					continue
				if checked>=limit:
					saturated=true
					break
				checked+=1
				var row: Dictionary = _rows[target]
				var pos: Vector2 = row.pos
				var delta: Vector2 = pos-origin
				var distance: float = delta.length()
				var cover: float = Micro.local_cover(_layout,pos,0.0)
				var c: float = contrast(row.color,background)
				var reach: float = float(cfg.visualRange)*clampf(light,0.0,1.0)/turbidity*(0.2+0.8*c)*(1.0-cover*0.6)
				var visible: bool = distance>0.001 and distance<=reach and heading.normalized().dot(delta/distance)>=cos(float(cfg.halfAngle)) and not Micro.blocked(_layout,origin,pos)
				var movement: float = Vector2(row.vel).length()
				var disturbance: float = clampf(movement/40.0,0.0,1.0)*clampf(1.0-distance/float(cfg.disturbanceRange),0.0,1.0)
				if visible or disturbance>0.0:
					var confidence: float = clampf(maxf(1.0-distance/maxf(0.001,reach) if visible else 0.0,disturbance)*(0.8+0.2*noise(seed,_epoch,uid,str(target))),0.0,1.0)
					found.append({"uuid":target,"kind":"visual" if visible else "disturbance","position":pos,"confidence":confidence})
	_remaining-=checked
	var signal_checks: int = 0
	# Snapshot the remaining quota; subtract it once after traversal.
	var signal_budget: int = mini(SIGNAL_LIMIT,_remaining)
	for s in _signals:
		if signal_checks>=signal_budget:
			saturated=true
			break
		signal_checks+=1
		if s.uid==uid:
			continue
		var age: float = _clock-float(s.at)
		var p: Vector2 = s.position
		if s.kind=="chemical":
			p+=flow.limit_length(35.0)*age
		var reach: float = float(cfg.chemicalRange if s.kind=="chemical" else cfg.acousticRange)
		if not Micro.in_world(p):
			continue
		var attenuation: float = 0.35 if Micro.blocked(_layout,origin,p) else 1.0
		var confidence: float = float(s.strength)*clampf(1.0-origin.distance_to(p)/reach,0.0,1.0)*clampf(1.0-age/MAX_AGE,0.0,1.0)*attenuation
		if confidence>0.0:
			found.append({"uuid":s.uid,"kind":s.kind,"position":p,"confidence":confidence})
	_remaining-=signal_checks
	var result: Dictionary = {"observations":found,"checked":checked+signal_checks,"saturated":saturated,"evidence":"game_approximation"}
	_cache[key]=result.duplicate(true)
	return result

func stats() -> Dictionary:
	return {"epoch":_epoch,"rows":_rows.size(),"used":FRAME_BUDGET-_remaining,"limit":FRAME_BUDGET,"signals":_signals.size()}
