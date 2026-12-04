extends RefCounted
const Graph=preload("res://core/world_graph.gd")
var graph_kernel=null
var aux_kernel=null
const Vitals=preload("res://core/vital_state.gd")
const Health=preload("res://core/health_history.gd")
## Provisional 2-D habitat model. Depth and oxygen are game approximations.
## Environmental seconds are independent of biological age multipliers.
const Catalog=preload("res://core/ocean_catalog.gd")
const Behavior=preload("res://core/ocean_behavior.gd")
const EVENTS=["","heatwave","cold_snap","storm","low_oxygen","algal_bloom","snow_pulse"]
const DAY:=86400.0
const YEAR:=31557600.0
const SURFACE_Y:=35.0
const BOTTOM_Y:=690.0
var scene_ecology:Dictionary={}
var biome:String=""
var profile:Dictionary={}
var clock:float=0.0:
	set(value):
		clock=commit_aux("clock",clock,value)
var event:String="":
	set(value):
		event=commit_aux("event",event,value)
var event_until:float=0.0:
	set(value):
		event_until=commit_aux("event_until",event_until,value)
var event_count:int=0:
	set(value):
		event_count=commit_aux("event_count",event_count,value)
var _event_history: Array[Dictionary] = []
var event_history: Array[Dictionary]:
	get:
		return Graph.read(graph_kernel,"environmentHistory",_event_history)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned environmentHistory projection")
			return
		_event_history=value

var recovery_kind:String="":
	set(value):
		recovery_kind=commit_aux("recovery_kind",recovery_kind,value)
var recovery_until:float=0.0:
	set(value):
		recovery_until=commit_aux("recovery_until",recovery_until,value)
var _phases: Dictionary = {}
var phases: Dictionary:
	get:
		return Graph.read(graph_kernel,"environmentPhases",_phases)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned environmentPhases projection")
			return
		_phases=value

const HISTORY_LIMIT:=24
var next_event:float=21600.0:
	set(value):
		next_event=commit_aux("next_event",next_event,value)
var sea_ice:float=0.0:
	set(value):
		sea_ice=commit_aux("sea_ice",sea_ice,value)
var daylight:float=1.0:
	set(value):
		daylight=commit_aux("daylight",daylight,value)
var seasonal:float=0.0:
	set(value):
		seasonal=commit_aux("seasonal",seasonal,value)
var snow_imported:float=0.0:
	set(value):
		snow_imported=commit_aux("snow_imported",snow_imported,value)
var snow_recycled:float=0.0:
	set(value):
		snow_recycled=commit_aux("snow_recycled",snow_recycled,value)
var migration_windows:int=0:
	set(value):
		migration_windows=commit_aux("migration_windows",migration_windows,value)
var migration_window:bool=false:
	set(value):
		migration_window=commit_aux("migration_window",migration_window,value)
const Column=preload("res://core/water_column.gd")
var column=Column.new()
const Bed=preload("res://core/biogenic_bed.gd")
var bed=Bed.new()
var route_phase:float=0.0:
	set(value):
		route_phase=commit_aux("route_phase",route_phase,value)
# Experimental, explicit vent field; ordinary deep presets remain non-vent.
# Chemical energy units are separate from the five-pool material units.
const VENT_BIOMES=["pacific_deep","atlantic_deep","indian_deep"]
const VENT_FUEL_MAX:=24.0
var vent_enabled:bool=false:
	set(value):
		vent_enabled=commit_aux("vent_enabled",vent_enabled,value)
var vent_fuel:float=0.0:
	set(value):
		vent_fuel=commit_aux("vent_fuel",vent_fuel,value)
var vent_fuel_used:float=0.0:
	set(value):
		vent_fuel_used=commit_aux("vent_fuel_used",vent_fuel_used,value)
var vent_fuel_imported:float=0.0:
	set(value):
		vent_fuel_imported=commit_aux("vent_fuel_imported",vent_fuel_imported,value)
var vent_production:float=0.0:
	set(value):
		vent_production=commit_aux("vent_production",vent_production,value)
# Normalized reaction-equivalent units, not measured mol/L or actual tank pH.
# 4 H2S + CO2 + O2 -> CH2O + 4 S + 3 H2O (idealized net sulfur pathway).
const VENT_REAGENT_MAX:=6.0
var _vent_reagents: Dictionary = {}
var vent_reagents: Dictionary:
	get:
		return Graph.read(graph_kernel,"ventReagents",_vent_reagents)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned ventReagents projection")
			return
		_vent_reagents=value

const ICE_REST=["ringed_seal","bearded_seal","harp_seal","hooded_seal","weddell_seal","crabeater_seal","leopard_seal","emperor_penguin","walrus"]
func auxiliary_opening() -> Dictionary:
	return {"clock":clock,"event":event,"event_until":event_until,"event_count":event_count,"recovery_kind":recovery_kind,"recovery_until":recovery_until,"next_event":next_event,"sea_ice":sea_ice,"daylight":daylight,"seasonal":seasonal,"snow_imported":snow_imported,"snow_recycled":snow_recycled,"migration_windows":migration_windows,"migration_window":migration_window,"route_phase":route_phase,"vent_enabled":vent_enabled,"vent_fuel":vent_fuel,"vent_fuel_used":vent_fuel_used,"vent_fuel_imported":vent_fuel_imported,"vent_production":vent_production}

func commit_aux(key:String,before:Variant,value:Variant) -> Variant:
	if aux_kernel!=null and not aux_kernel.aux_commit(key,before,value):
		if _native_vent_active():
			push_error("native auxiliary write rejected: "+key)
			return before
		aux_kernel=null
	return value

func _native_vent_active() -> bool:
	return graph_kernel!=null and graph_kernel.has_method("vent_initialize_commit") and graph_kernel.graph_active()

func _initialize_vent(enable:bool) -> bool:
	if _native_vent_active():
		if aux_kernel!=graph_kernel:
			return false
		var receipt:Dictionary=graph_kernel.vent_initialize_commit(vent_opening(),enable,biome if enable else "")
		if receipt.is_empty():
			return false
		apply_vent_receipt(receipt)
		return true
	vent_enabled=enable
	vent_fuel=VENT_FUEL_MAX if enable else 0.0
	vent_fuel_used=0.0
	vent_fuel_imported=0.0
	vent_production=0.0
	Graph.clear(graph_kernel,"ventReagents",_vent_reagents)
	if enable:
		Graph.merge(graph_kernel,"ventReagents",_vent_reagents,opening_reagents(0.0))
	return true

func clear() -> bool:
	if not _initialize_vent(false):
		push_error("native vent reset rejected")
		return false
	biome=""
	profile={}
	column.clear()
	bed.clear()
	route_phase=0.0
	clock=0.0
	event=""
	event_until=0.0
	event_count=0
	Graph.clear(graph_kernel,"environmentHistory",_event_history)
	recovery_kind=""
	recovery_until=0.0
	Graph.clear(graph_kernel,"environmentPhases",_phases)
	next_event=21600.0
	sea_ice=0.0
	daylight=1.0
	seasonal=0.0
	snow_imported=0.0
	snow_recycled=0.0
	migration_windows=0
	migration_window=false
	return true
func configure(id:String) -> bool:
	if id==biome and not profile.is_empty():
		return true
	if id.is_empty():
		return clear()
	var catalog=Catalog.new()
	if not catalog.load_catalog():
		return false
	var b:Dictionary=catalog.biome(id)
	if b.is_empty() or not b.get("runtime",{}).get("ready",false):
		return false
	if not clear():
		return false
	biome=id
	profile=b
	sea_ice=float(b.environment.seaIceFraction)
	return true
static func valid_scene_ecology(raw:Variant) -> bool:
	if not raw is Dictionary or raw.size() not in [6,9]:
		return false
	for k in ["lightFactor","currentFactor","reefGrowthFactor","sedimentTrapFactor","vegetationGrowthFactor","erosionFactor"]:
		var v:Variant=raw.get(k)
		var environment:bool=k in ["lightFactor","currentFactor"]
		if not (v is int or v is float) or not is_finite(float(v)) or float(v)<(0.5 if environment else 0.25) or float(v)>(1.5 if environment else 2.0):
			return false
	if raw.size()==9:
		for k in ["primaryProductionFactor","recyclingFactor","foodWebFactor"]:
			var v:Variant=raw.get(k)
			if not (v is int or v is float) or not is_finite(float(v)) or float(v)<0.5 or float(v)>1.5:
				return false
	return true

func set_scene_ecology(raw:Variant) -> void:
	scene_ecology=raw.duplicate(true) if valid_scene_ecology(raw) else {}

func scene_factor(key:String) -> float:
	return float(scene_ecology.get(key,1.0))

func active() -> bool:
	return not profile.is_empty()
func has_surface() -> bool:
	return not active() or bool(profile.runtime.surfaceAccess)
func depth(y:float) -> float:
	if not active():
		return 0.0
	var fraction:=clampf((y-SURFACE_Y)/(BOTTOM_Y-SURFACE_Y),0.0,1.0)
	return lerpf(float(profile.depthMeters[0]),float(profile.depthMeters[1]),fraction)
func layer_at(y:float) -> String:
	var metres:=depth(y)
	return "surface" if metres<200.0 else "twilight" if metres<1000.0 else "deep"
func temperature_at(y:float,base:float) -> float:
	# Deep presets are a single coarse, mixed thermal column; avoid
	# fabricating a further gradient from their uncertain temperature range.
	if not active():
		return base
	if biome=="indian_deep":
		# A provisional upper continental-slope refuge (200–450 m),
		# NOT a measured vertical profile. Preserve the existing deep baseline.
		return clampf(base+10.5*clampf((450.0-depth(y))/250.0,0.0,1.0),-2.0,40.0)
	if not has_surface():
		return base
	var span:float=float(profile.environment.temperatureC[1])-float(profile.environment.temperatureC[0])
	var fraction:=clampf((y-SURFACE_Y)/(BOTTOM_Y-SURFACE_Y),0.0,1.0)
	return clampf(base+(0.5-fraction)*span*0.25,float(profile.environment.temperatureC[0])-3.0,float(profile.environment.temperatureC[1])+3.0)
func light_at(y:float,base:float) -> float:
	if not active():
		return base
	var turbidity:=1.0+maxf(0.0,column.concentration_at(depth(y),12.0)-12.0)*0.005
	return clampf(base*exp(-depth(y)*turbidity/180.0),0.0,1.0)
func oxygen_at(y:float,base:float) -> float:
	if not active():
		return base
	var fraction:=clampf((y-SURFACE_Y)/(BOTTOM_Y-SURFACE_Y),0.0,1.0)
	var local_demand:=maxf(0.0,column.concentration_at(depth(y),12.0)-12.0)*0.06
	return clampf(base-(6.0 if has_surface() else 10.0)*fraction-local_demand,0.0,100.0)
# All physical fields below are gameplay proxies, not sensor measurements.
func salinity_at(y:float,base:float) -> float:
	if not active():
		return base
	var span:float=float(profile.environment.salinityPSU[1])-float(profile.environment.salinityPSU[0])
	var f:=clampf((y-SURFACE_Y)/(BOTTOM_Y-SURFACE_Y),0.0,1.0)
	return clampf(base+(f-0.5)*span*0.25,0.0,45.0)

static func safe_range(value:Variant,fallback:Array) -> Array:
	if not value is Array or value.size()!=2:
		return fallback
	for v in value:
		if not (v is int or v is float) or not is_finite(float(v)):
			return fallback
	return value if float(value[0])<=float(value[1]) else fallback

# Source-context physical depth for one explicitly reviewed species.
# Other built-ins retain projected render bands, not measured depth limits.
const REVIEWED_DEPTH={"west_indian_ocean_coelacanth":[150.0,700.0]}
func y_at_depth(metres:float) -> float:
	if not active():
		return SURFACE_Y
	return lerpf(SURFACE_Y,BOTTOM_Y,clampf((metres-float(profile.depthMeters[0]))/maxf(0.001,float(profile.depthMeters[1])-float(profile.depthMeters[0])),0.0,1.0))

func activity_band(spec:Dictionary) -> Vector2:
	var band:=Vector2(float(spec.get("min_y",SURFACE_Y)),float(spec.get("max_y",BOTTOM_Y)))
	if active() and REVIEWED_DEPTH.has(spec.id):
		var span:Array=REVIEWED_DEPTH[spec.id]
		var lo:=maxf(float(span[0]),float(profile.depthMeters[0]))
		var hi:=minf(float(span[1]),float(profile.depthMeters[1]))
		if hi<lo:
			return Vector2(BOTTOM_Y,SURFACE_Y)
		return Vector2(y_at_depth(lo),y_at_depth(hi))
	return band

func habitat_profile(spec:Dictionary,thermal:Array) -> Dictionary:
	var declared:Variant=spec.get("habitat")
	var custom:bool=declared is Dictionary
	var lo:float=thermal[0]
	var hi:float=thermal[1]
	var margin:float=(hi-lo)*0.2
	var projected:=activity_band(spec)
	var band:Array=[projected.x,projected.y]
	var salt:Array=safe_range(declared.get("salinityPSU"),[30.0,40.0]) if custom else [30.0,40.0]
	var depth_span:Array=safe_range(declared.get("depthMeters"),[0.0,11000.0]) if custom else REVIEWED_DEPTH.get(spec.id,[minf(depth(band[0]),depth(band[1])),maxf(depth(band[0]),depth(band[1]))])
	var sid:String=str(spec.id)
	return {"temperatureC":[lo,hi],"preferredTemperatureC":[lo+margin,hi-margin],"salinityPSU":salt,"depthMeters":depth_span,"activityY":band,"airRequired":Behavior.BREATHERS.has(spec.shape),"lightRequired":spec.shape in ["phyto","seaweed"],"nursery":spec.get("reproduction",{}).get("habitat","ice" if ICE_NURSERY.has(sid) else "shore" if SHORE_NURSERY.has(sid) else "water"),"evidence":"signed_author_model" if custom else "game_approximation"}

func local_assessment(spec:Dictionary,thermal:Array,y:float,temperature:float,salinity:float,oxygen:float,light:float) -> Dictionary:
	var p:=habitat_profile(spec,thermal)
	var t:=temperature_at(y,temperature)
	var salt:=salinity_at(y,salinity)
	var o:=oxygen_at(y,oxygen)
	var l:=light_at(y,light)
	var z:=depth(y)
	var hard:Array=[]
	var risks:Array=[]
	if p.airRequired and not has_surface():
		hard.append("surface_required")
	if p.lightRequired and not has_surface():
		hard.append("light_required")
	if float(p.activityY[0])>float(p.activityY[1]) or y<float(p.activityY[0])-0.001 or y>float(p.activityY[1])+0.001 or z<float(p.depthMeters[0])-0.001 or z>float(p.depthMeters[1])+0.001:
		hard.append("depth_mismatch")
	if t<float(p.temperatureC[0])-0.000001:
		risks.append("temperature_low")
	elif t>float(p.temperatureC[1])+0.000001:
		risks.append("temperature_high")
	if salt<float(p.salinityPSU[0])-0.000001:
		risks.append("salinity_low")
	elif salt>float(p.salinityPSU[1])+0.000001:
		risks.append("salinity_high")
	if o<water_oxygen_min(spec):
		risks.append("low_oxygen")
	var score:=maxf(0.0,maxf(float(p.temperatureC[0])-t,t-float(p.temperatureC[1])))*4.0+maxf(0.0,maxf(float(p.salinityPSU[0])-salt,salt-float(p.salinityPSU[1])))*4.0+maxf(0.0,water_oxygen_min(spec)-o)*0.25
	score+=absf(t-(float(p.temperatureC[0])+float(p.temperatureC[1]))*0.5)*0.01
	return {"hard":hard,"risks":risks,"score":score,"current":{"temperatureC":t,"salinityPSU":salt,"oxygenIndex":o,"lightIndex":l,"depthMeters":z},"profile":p,"y":y}

# Sample the existing render activity band; this is a finite approximation
# of the projected water column, not a measured ocean depth range.
func candidate_layers(spec:Dictionary,thermal:Array,preferred:float,temperature:float,salinity:float,oxygen:float) -> Array:
	var band:=activity_band(spec)
	var lo:=maxf(SURFACE_Y,band.x)
	var hi:=minf(BOTTOM_Y,band.y)
	if hi<lo:
		return []
	var samples:Array=[lo,hi,clampf(preferred,lo,hi)]
	for i in range(1,8):
		samples.append(lerpf(lo,hi,float(i)/8.0))
	if active():
		for z in [200.0,450.0,1000.0]:
			var knot:=y_at_depth(z)
			if knot>lo and knot<hi:
				samples.append(knot)
				samples.append(clampf(knot-0.001,lo,hi))
				samples.append(clampf(knot+0.001,lo,hi))
	samples.sort()
	var profile_data:=habitat_profile(spec,thermal)
	var extra:Array=[]
	for i in range(samples.size()-1):
		var a:float=samples[i]
		var b:float=samples[i+1]
		if b-a<0.000001:
			continue
		# Include threshold crossings, not just uniformly spaced samples:
		# narrow signed thermal/salt windows may lie between grid points.
		for axis in ["temperature","salinity","oxygen"]:
			var av:=temperature_at(a,temperature) if axis=="temperature" else salinity_at(a,salinity) if axis=="salinity" else oxygen_at(a,oxygen)
			var bv:=temperature_at(b,temperature) if axis=="temperature" else salinity_at(b,salinity) if axis=="salinity" else oxygen_at(b,oxygen)
			var limits:Array=thermal if axis=="temperature" else profile_data.salinityPSU if axis=="salinity" else [water_oxygen_min(spec)]
			if absf(bv-av)>0.000001:
				for limit in limits:
					var ratio:float=(float(limit)-av)/(bv-av)
					if ratio>0.0 and ratio<1.0:
						extra.append(lerpf(a,b,ratio))
	samples.append_array(extra)
	samples.sort()
	var midpoints:Array=[]
	for i in range(samples.size()-1):
		midpoints.append((float(samples[i])+float(samples[i+1]))*0.5)
	samples.append_array(midpoints)
	return samples

func best_layer(spec:Dictionary,thermal:Array,preferred:float,temperature:float,salinity:float,oxygen:float,light:float,allow_thermal_risk:bool=false,require_oxygen:bool=false,refuge:bool=false) -> Dictionary:
	var best:Dictionary={}
	var best_score:=INF
	for y in candidate_layers(spec,thermal,preferred,temperature,salinity,oxygen):
		var a:=local_assessment(spec,thermal,float(y),temperature,salinity,oxygen,light)
		if not a.hard.is_empty():
			continue
		if not refuge and (a.risks.has("salinity_low") or a.risks.has("salinity_high")):
			continue
		if not refuge and not allow_thermal_risk and (a.risks.has("temperature_low") or a.risks.has("temperature_high")):
			continue
		if require_oxygen and a.risks.has("low_oxygen"):
			continue
		var score:float=float(a.score)+absf(float(y)-preferred)*0.002
		if score<best_score:
			best_score=score
			best=a
	return best

# Shared physiology result. Structural mismatch stays visible; no destructive
# removal when a policy changes or an old world contains a displaced animal.
func survival_assessment(spec:Dictionary,thermal:Array,y:float,temperature:float,salinity:float,oxygen:float,light:float,quality:float,transit:bool=false) -> Dictionary:
	var a:=local_assessment(spec,thermal,y,temperature,salinity,oxygen,light)
	if transit and has_surface():
		a.hard.erase("depth_mismatch")
	var p:Dictionary=a.profile
	var v:Dictionary=a.current
	var salt:float=maxf(0.0,maxf(float(p.salinityPSU[0])-float(v.salinityPSU),float(v.salinityPSU)-float(p.salinityPSU[1])))
	a.components={"cold":maxf(0.0,float(thermal[0])-float(v.temperatureC))*0.1,"heat":maxf(0.0,float(v.temperatureC)-float(thermal[1]))*0.1,"salinity":salt*0.1,"hypoxia":maxf(0.0,water_oxygen_min(spec)-float(v.oxygenIndex))*0.05,"water_quality":maxf(0.0,45.0-quality)*0.04}
	if not a.hard.is_empty():
		a.components["stress"]=0.05
	return a

func pressure_at(y:float) -> float:
	return 1.0+depth(y)*0.1
# Coarse simulated acidification index. Not measured seawater chemistry.
static func ph_proxy(nutrients:float,quality:float) -> float:
	return clampf(8.2-maxf(0.0,nutrients-12.0)*0.009-maxf(0.0,80.0-quality)*0.008,7.0,8.3)
func opening_half_width() -> float:
	return maxf(24.0,(1.0-sea_ice)*320.0)
func surface_x(x:float) -> float:
	if sea_ice<0.05:
		return clampf(x,30.0,1250.0)
	var center:=320.0 if absf(x-320.0)<=absf(x-960.0) else 960.0
	return clampf(x,center-opening_half_width()+5.0,center+opening_half_width()-5.0)
func surface_open(x:float) -> bool:
	return sea_ice<0.05 or absf(x-320.0)<=opening_half_width() or absf(x-960.0)<=opening_half_width()
func bands() -> Array:
	var out:Array=[]
	if active():
		for band in [["surface",0.0,200.0],["twilight",200.0,1000.0],["deep",1000.0,11000.0]]:
			var lo:=maxf(float(profile.depthMeters[0]),float(band[1]))
			var hi:=minf(float(profile.depthMeters[1]),float(band[2]))
			if hi>lo:
				out.append({"id":band[0],"minDepth":lo,"maxDepth":hi,"pressureBar":1.0+(lo+hi)*0.05})
	return out
func sync_column(eco) -> void:
	if not active():
		return
	if column.rows.is_empty():
		column.configure(bands(),float(eco.nutrients))
	else:
		column.reconcile(float(eco.nutrients))
func breath_limit(spec:Dictionary) -> float:
	var authored:Variant=spec.get("physiology")
	if authored is Dictionary and authored.has("diveSeconds") and Behavior.BREATHERS.has(spec.shape):
		return float(authored.diveSeconds)
	# Deliberately conservative game dive intervals; not measured apnea limits.
	var intervals:Dictionary={"sperm_whale":240.0,"bowhead_whale":180.0,"blue_whale":160.0,"humpback_whale":150.0,"orca":120.0,"emperor_penguin":100.0,"ringed_seal":100.0,"beluga":110.0,"narwhal":120.0,"sea_otter":50.0,"dugong":80.0}
	return float(intervals.get(spec.id,120.0 if spec.shape in ["whale","humpback","pilot","turtle"] else 75.0))
static func dynamic_air(spec:Dictionary) -> bool:
	return spec.get("physiology",{}).has("recoverySeconds")

static func water_oxygen_min(spec:Dictionary) -> float:
	return float(spec.get("physiology",{}).get("minimumOxygen",40.0))

func air_enabled(spec:Dictionary) -> bool:
	return Behavior.BREATHERS.has(spec.shape) and (active() or spec.get("physiology",{}).has("diveSeconds"))

func air_capacity(c:Dictionary) -> float:
	var base:=breath_limit(c.spec)
	if not dynamic_air(c.spec):
		return base
	var authored:Dictionary=c.spec.physiology
	var stage:String=str(c.get("stage","adult"))
	var age_factor:float=float(authored.juvenileCapacity) if stage=="juvenile" else float(authored.elderCapacity) if stage=="elder" else 1.0
	var health_factor:=lerpf(0.5,1.0,clampf(float(c.get("health",100.0))/100.0,0.0,1.0))
	return maxf(2.5,base*age_factor*health_factor)

func air_demand(c:Dictionary) -> float:
	if not dynamic_air(c.spec):
		return 1.0
	var rate:float=float(c.spec.physiology.activityMultiplier) if c.get("action","") in ["pursuit","escape","defend","intervene","combat_retreat"] else 1.0
	return rate*float(c.spec.get("metabolism",{}).get("rateFactor",1.0))

func air_target(c:Dictionary) -> Vector2:
	var p:=Vector2(c.pos)
	if nursery_air(c,p):
		return Vector2(p.x,SURFACE_Y)
	return Vector2(surface_x(p.x),SURFACE_Y)

func air_velocity(c:Dictionary,speed:float,flow:Vector2) -> Vector2:
	# Compensate current, including storm drift, and hold position during
	# recovery instead of oscillating out of a narrow opening.
	return ((air_target(c)-Vector2(c.pos))*2.0-flow).limit_length(speed*1.3)

func needs_air(c:Dictionary) -> bool:
	if not air_enabled(c.spec):
		return false
	var distance:float=Vector2(c.pos).distance_to(air_target(c))
	var travel:=distance/maxf(5.0,float(c.spec.speed)*0.65)
	return float(c.get("air_seconds",0.0))+travel*maxf(1.0,air_demand(c))>=air_capacity(c)*0.75 or float(c.get("air_recovery",0.0))>0.0
func air_step(c:Dictionary,p:Vector2,dt:float,natural:bool,allow_death:bool=false,kernel=null,vitals_kernel=null) -> void:
	if not air_enabled(c.spec):
		c.erase("air_risk")
		return
	var exposed:bool=has_surface() and p.y<=SURFACE_Y+14.0 and (surface_open(p.x) or nursery_air(c,p))
	var dynamic:=dynamic_air(c.spec)
	var native_result:=PackedFloat64Array()
	if vitals_kernel!=null and vitals_kernel.has_method("resident_air"):
		native_result=vitals_kernel.resident_air(str(c.uuid),float(c.get("air_seconds",0.0)),float(c.get("air_recovery",0.0)),float(c.spec.get("physiology",{}).get("recoverySeconds",3.0)),air_demand(c) if dynamic else 1.0,dt,dynamic,exposed)
		if native_result.size()!=2:
			vitals_kernel.phys_clear()
	if native_result.is_empty() and kernel!=null:
		native_result=kernel.air_transition(float(c.get("air_seconds",0.0)),float(c.get("air_recovery",0.0)),float(c.spec.get("physiology",{}).get("recoverySeconds",3.0)),air_demand(c) if dynamic else 1.0,dt,dynamic,exposed)
	if native_result.size()==2 and is_finite(native_result[0]) and is_finite(native_result[1]):
		c.air_seconds=native_result[0]
		if dynamic or exposed:
			c.air_recovery=native_result[1]
	elif dynamic:
		# Equivalent oxygen debt in baseline dive-seconds; no new mass pool.
		# A brief surface contact restores only the elapsed share of reserve.
		var recovery:float=float(c.spec.physiology.recoverySeconds)
		var debt:float=float(c.get("air_seconds",0.0))
		if exposed:
			if debt>0.0 and float(c.get("air_recovery",0.0))<=0.0:
				c.air_recovery=recovery
			var remaining:=maxf(0.0,float(c.get("air_recovery",0.0)))
			c.air_seconds=maxf(0.0,debt*(1.0-minf(1.0,dt/maxf(0.001,remaining))))
			c.air_recovery=maxf(0.0,remaining-dt)
		else:
			c.air_recovery=0.0
			c.air_seconds=minf(600.0,debt+dt*air_demand(c))
	else:
		if exposed:
			if float(c.get("air_seconds",0.0))>0.0:
				c.air_recovery=3.0
			c.air_seconds=0.0
			c.air_recovery=maxf(0.0,float(c.get("air_recovery",0.0))-dt)
		else:
			c.air_seconds=minf(600.0,float(c.get("air_seconds",0.0))+dt)
	c.air_risk=natural and not exposed and float(c.air_seconds)>=air_capacity(c)
	if c.air_risk:
		Vitals.adjust(c,Vitals.STRESS,dt*0.3,vitals_kernel)
		var before:float=float(c.health)
		var lethal:bool=allow_death and not bool(c.get("protected",false))
		var floor_health:=0.0 if lethal else minf(1.0,before)
		Health.injury(c,"air_deprivation",dt*0.05,floor_health,vitals_kernel)
		if lethal and before>0.0 and float(c.health)<=0.0:
			c.fatal_air_deprivation=true
func can_reside(spec:Dictionary) -> bool:
	if not active():
		return true
	return has_surface() or not Behavior.BREATHERS.has(spec.shape)
# Logical surface platforms: breeding/nesting habitat, not a 3-D land mesh.
const ICE_NURSERY=["ringed_seal","bearded_seal","harp_seal","hooded_seal","weddell_seal","crabeater_seal","leopard_seal","emperor_penguin","walrus"]
const SHORE_NURSERY=["seal","sea_turtle","green_sea_turtle","hawksbill_turtle","hawaiian_monk_seal","california_sea_lion","gray_seal","adelie_penguin","gentoo_penguin","chinstrap_penguin","southern_elephant_seal"]
const SHORE_BIOMES=["pacific_reef","pacific_kelp","atlantic_reef","atlantic_shelf","indian_reef","indian_seagrass","southern_ice","southern_shelf"]
func nursery_available(kind:String) -> bool:
	if not active() or not has_surface() or event=="storm":
		return false
	if kind=="ice":
		return sea_ice>=0.35 and profile.oceanId in ["arctic","southern"]
	if kind=="shore":
		return SHORE_BIOMES.has(biome)
	return false
func authored_nursery_band(spec:Dictionary,kind:String) -> Vector2:
	# No fabricated river or deep layer in a surface-only world.
	if not active() or not spec.get("habitat") is Dictionary:
		return Vector2(1.0,0.0)
	var declared:Dictionary=spec.habitat
	if not declared.biomes.has(biome):
		return Vector2(1.0,0.0)
	var span:Array=declared.depthMeters
	var lo:float=maxf(float(span[0]),float(profile.depthMeters[0]))
	var hi:float=minf(float(span[1]),float(profile.depthMeters[1]))
	if kind=="deep":
		lo=maxf(lo,200.0)
	elif kind=="freshwater":
		if float(profile.environment.salinityPSU[1])>0.5 or float(declared.salinityPSU[1])>0.5:
			return Vector2(1.0,0.0)
	else:
		return Vector2(1.0,0.0)
	if hi<=lo:
		return Vector2(1.0,0.0)
	var band:=activity_band(spec)
	return Vector2(maxf(band.x,y_at_depth(lo)),minf(band.y,y_at_depth(hi)))

func nursery_for(spec:Dictionary,kind:String) -> bool:
	var authored:Dictionary=spec.get("reproduction",{})
	var explicit:bool=authored.get("kind")=="egg" and authored.get("habitat")==kind
	if kind in ["deep","freshwater"]:
		if not explicit or Behavior.BREATHERS.has(spec.shape) or Behavior.ANCHORED.has(spec.shape):
			return false
		var band:=authored_nursery_band(spec,kind)
		return band.x<=band.y
	if not nursery_available(kind):
		return false
	var builtin:bool=ICE_NURSERY.has(spec.id) if kind=="ice" else SHORE_NURSERY.has(spec.id) if kind=="shore" else false
	# Only platform-capable authored egg layers may use a logical shore/ice site.
	return builtin or (explicit and kind in ["shore","ice"] and spec.shape in ["turtle","seal"])
func nursery_target(kind:String,spec:Dictionary={}) -> Vector2:
	if kind in ["deep","freshwater"]:
		var band:=authored_nursery_band(spec,kind)
		return Vector2(640.0,(band.x+band.y)*0.5)
	return Vector2(640.0 if kind=="ice" else 110.0,SURFACE_Y)
func at_nursery(c:Dictionary,kind:String) -> bool:
	return nursery_for(c.spec,kind) and Vector2(c.pos).distance_to(nursery_target(kind,c.spec))<=24.0
func nursery_air(c:Dictionary,p:Vector2) -> bool:
	# Resting on a solid ice platform is air access, even before the
	# higher minimum ice coverage required for a breeding reservation.
	if ice_rest_available(c) and p.distance_to(ice_rest_target(c))<=24.0:
		return true
	for kind in ["ice","shore"]:
		if nursery_for(c.spec,kind) and p.distance_to(nursery_target(kind))<=24.0:
			return true
	return false
func ice_rest_available(c:Dictionary) -> bool:
	return active() and has_surface() and event!="storm" and sea_ice>=0.25 and profile.oceanId in ["arctic","southern"] and ICE_REST.has(c.spec.id)
func ice_rest_target(c:Dictionary) -> Vector2:
	return Vector2(640.0,SURFACE_Y) if ice_rest_available(c) else Vector2(c.pos)
# Shared post-integration constraint for script and native motion.
# A swimmer below solid ice cannot reach its top; platform-capable
# animals may use the existing explicit nursery/rest access zones.
func ice_collision_y(c:Dictionary,p:Vector2) -> float:
	if not active() or not has_surface() or surface_open(p.x) or nursery_air(c,p):
		return SURFACE_Y
	return SURFACE_Y+15.0
# Local travel/stopover/return only; never changes active world or UUID.
# The route is an illustrative tank-scale approximation, not a wild corridor.
const LOCAL_ROUTE_SPECIES=["blue_whale","humpback_whale","orca"]
func seasonal_goal(c:Dictionary) -> float:
	var authored:bool=bool(c.spec.get("migration",{}).get("localSeasonal",false))
	if not active() or not migration_window or not has_surface() or (not LOCAL_ROUTE_SPECIES.has(c.spec.id) and not authored):
		return 0.0
	if c.stage!="adult" or c.protected or c.brooding or c.partner_uuid!="" or float(c.health)<75.0 or float(c.energy)<50.0 or float(c.satiety)<60.0:
		return 0.0
	# Two stopover zones on the represented surface route.
	var target:=1080.0 if route_phase<0.5 else 200.0
	var delta:=target-float(c.pos.x)
	return 0.0 if absf(delta)<70.0 else clampf(delta/180.0,-1.0,1.0)
func history(kind:String,state_name:String) -> void:
	Graph.append(graph_kernel,"environmentHistory",_event_history,{"kind":kind,"state":state_name,"clock":clock})
	while _event_history.size()>HISTORY_LIMIT:
		Graph.remove_at(graph_kernel,"environmentHistory",_event_history,0)

func phase_transition(axis:String,value:String) -> void:
	var old:String=str(_phases.get(axis,""))
	if old==value:
		return
	if old!="":
		history(old,"end")
	Graph.put(graph_kernel,"environmentPhases",_phases,axis,value)
	history(value,"start")

func step(sim,eco,dt:float) -> void:
	var shared_flow:bool=OS.get_environment("NEONOCEAN_SHARED_V2_FRAME")=="1" and OS.get_environment("NEONOCEAN_SHARED_RESOURCE_FRAME")=="1" and OS.get_environment("NEONOCEAN_SHARED_TERMINAL_ONLY")!="1" and sim.life.mode=="natural" and eco.environment_enabled and eco.balance.boundary_mode(eco)=="open"
	if not active():
		column.shared_boundary_budget.clear()
		return
	if not is_finite(dt) or dt<=0.0 or sim.life.mode=="view" or not eco.environment_enabled:
		if not column.shared_boundary_budget.is_empty() or shared_flow: column.reset_shared_boundary()
		return
	clock+=dt
	sync_column(eco)
	column.mix(clampf((0.05 if event=="storm" else 0.025)*(1.0-sea_ice*0.6)*dt/10.0,0.0,0.1))
	if shared_flow:
		# Same previous-step flow and dt as the native finite-volume solver.
		sim.micro_runtime.transport_receipt=column.advect_shared_boundary(sim.current,dt)
	else:
		if not column.shared_boundary_budget.is_empty(): column.reset_shared_boundary()
		if sim.micro_runtime.enabled:
			sim.micro_runtime.transport_receipt=column.advect_2d(sim.current,dt)
	var bal=eco.balance
	var polar:bool=profile.oceanId in ["arctic","southern"]
	var southern:bool=profile.oceanId=="southern" or profile.oceanId=="indian"
	seasonal=sin(clock/YEAR*TAU+(PI if southern else 0.0)) if bal.cycle_enabled else 0.0
	var solar:=sin(fposmod(clock,DAY)/DAY*TAU-PI*0.5)
	daylight=clampf(0.55+solar*0.45+seasonal*(0.35 if polar else 0.08),0.05,1.0) if bal.cycle_enabled else 1.0
	var env:Dictionary=profile.environment
	var t:float=(float(env.temperatureC[0])+float(env.temperatureC[1]))*0.5
	var span:float=float(env.temperatureC[1])-float(env.temperatureC[0])
	sea_ice=clampf(float(env.seaIceFraction)-seasonal*0.25,0.0,0.92) if float(env.seaIceFraction)>0.0 else 0.0
	phase_transition("day","day" if daylight>=0.5 else "night")
	var season_index:=int(floor(fposmod(clock/YEAR+(0.5 if southern else 0.0),1.0)*4.0))
	phase_transition("season",["spring","summer","autumn","winter"][season_index] if bal.cycle_enabled else "season_disabled")
	phase_transition("ice","ice_present" if sea_ice>=0.25 else "ice_clear")
	if recovery_kind!="" and clock>=recovery_until:
		history(recovery_kind,"recovered")
		recovery_kind=""
		recovery_until=0.0
	if event!="" and (not bal.events_enabled or event_until<=clock):
		history(event,"end")
		recovery_kind=event
		recovery_until=clock+600.0
		history(event,"recovering")
		event=""
	if not bal.events_enabled:
		next_event=clock+21600.0
	elif clock>=next_event:
		next_event=clock+21600.0
		var choices:Array=["low_oxygen","snow_pulse"] if not has_surface() else ["heatwave","cold_snap","storm","low_oxygen","algal_bloom"]
		if sim.rng.randf()<0.35:
			event=choices[sim.rng.randi_range(0,choices.size()-1)]
			event_until=clock+1800.0
			event_count+=1
			history(event,"start")
	var intensity:=0.35 if sim.life.mode=="pet" else 1.0
	var recovery_strength:=clampf((recovery_until-clock)/600.0,0.0,1.0)*0.25 if bal.events_enabled and event=="" else 0.0
	var thermal:float=(2.0 if event=="heatwave" else -2.0 if event=="cold_snap" else 2.0*recovery_strength if recovery_kind=="heatwave" else -2.0*recovery_strength if recovery_kind=="cold_snap" else 0.0)*intensity
	eco.temperature=clampf(t+span*float(profile.runtime.seasonAmplitude)*seasonal+thermal,-2.0,40.0)
	eco.salinity=clampf((float(env.salinityPSU[0])+float(env.salinityPSU[1]))*0.5+(sea_ice-float(env.seaIceFraction))*0.5,0.0,45.0)
	eco.light=clampf(float(env.light)*daylight*(1.0-sea_ice*0.65)*(1.0-0.4*intensity if event in ["storm","algal_bloom"] else 1.0)*scene_factor("lightFactor"),0.0,1.0)
	var flow:=2.5+absf(seasonal)*2.0
	sim.current=Vector2(cos(clock/DAY*TAU)*flow,sin(clock/DAY*TAU)*0.8)*(1.0+intensity if event=="storm" else 1.0)*scene_factor("currentFactor")
	if event=="low_oxygen":
		bal.oxygen_adjust(eco,-dt*0.05*intensity,"weather")
	elif event=="algal_bloom":
		eco.quality=maxf(0.0,float(eco.quality)-dt*0.025*intensity)
	var window:bool=bal.migration_enabled and bal.cycle_enabled and absf(seasonal)>0.65
	if window and not migration_window:
		migration_windows+=1
	migration_window=window
	if window:
		route_phase=fposmod(route_phase+dt/(DAY*7.0),1.0)
	if not has_surface() and bal.boundary_mode(eco)!="closed":
		var snow:float=float(profile.runtime.marineSnow)*dt/10.0*(3.0 if event=="snow_pulse" else 1.0)
		# Scale external flux for the cold deep food web, with no untracked biomass.
		if biome=="arctic_deep":
			snow*=1.6
		snow=bal.reserve_import(snow,float(eco.clock))
		eco.add_waste(Vector2(640.0,540.0),snow,"marine_snow") # arriving at the bottom of the represented water column
		snow_imported+=snow
	# Transfer actual settled detritus into the deep background food pool.
	# No photosynthetic growth or automatic surface stock imports here.
	if not has_surface():
		for item in eco._detritus:
			if item.pos.y<500.0 or float(item.amount)<=0.0:
				continue
			var transfer:float=bal.grow("benthos",minf(float(item.amount),0.2),false)
			Graph.put(graph_kernel,"detritus",item,"amount",float(item.amount)-transfer)
			bal.ledger.add("detritusScavenged",transfer)
			snow_recycled+=transfer
# Must be explicitly enabled for a newly initialized experimental vent.
# Re-enabling a spent field never grants a new opening energy allocation.
func configure_vent() -> bool:
	if not active() or has_surface() or not VENT_BIOMES.has(biome) or vent_enabled:
		return false
	return _initialize_vent(true)

# A mixing interface rather than a uniformly productive deep tank.
# Coordinates are in the projected game world, not measured vent distances.
const VENT_CENTER:=Vector2(640.0,600.0)
const VENT_RADIUS:=140.0
static func vent_mixing_factor(pos:Vector2) -> float:
	var distance:=pos.distance_to(VENT_CENTER)
	return clampf(1.0-distance/VENT_RADIUS,0.0,1.0)

# Source: https://origin.oceanexplorer.noaa.gov/ocean-fact/photochemo/
# Prior saves had no independent reagent measurement. Begin a new, explicitly
# recorded calibration epoch without backfilling historical chemical reactions.
static func opening_reagents(baseline:float) -> Dictionary:
	return {"revision":1,"baselineProduction":baseline,"carbonOpening":VENT_REAGENT_MAX,"oxygenOpening":VENT_REAGENT_MAX,"carbon":VENT_REAGENT_MAX,"oxygen":VENT_REAGENT_MAX,"carbonImported":0.0,"oxygenImported":0.0,"extent":0.0,"sulfurProduct":0.0,"waterProduct":0.0,"organicEquivalent":0.0}

static func valid_reagents(raw:Variant,production:float) -> bool:
	if not raw is Dictionary or raw.get("revision")!=1 or raw.size()!=12:
		return false
	for key in ["baselineProduction","carbonOpening","oxygenOpening","carbon","oxygen","carbonImported","oxygenImported","extent","sulfurProduct","waterProduct","organicEquivalent"]:
		var v:Variant=raw.get(key)
		if not (v is float or v is int) or not is_finite(float(v)) or v<0.0:
			return false
	if float(raw.carbonOpening)!=VENT_REAGENT_MAX or float(raw.oxygenOpening)!=VENT_REAGENT_MAX or float(raw.carbon)>VENT_REAGENT_MAX or float(raw.oxygen)>VENT_REAGENT_MAX:
		return false
	var extent:float=raw.extent
	var tolerance:=maxf(0.00001,extent*1e-10)
	for residual in [float(raw.baselineProduction)+extent-production,float(raw.carbonOpening)+float(raw.carbonImported)-extent-float(raw.carbon),float(raw.oxygenOpening)+float(raw.oxygenImported)-extent-float(raw.oxygen),float(raw.sulfurProduct)-4.0*extent,float(raw.waterProduct)-3.0*extent,float(raw.organicEquivalent)-extent]:
		if not is_finite(float(residual)) or absf(float(residual))>tolerance:
			return false
	return true

func vent_opening() -> Dictionary:
	return {"enabled":vent_enabled,"fuel":vent_fuel,"used":vent_fuel_used,"imported":vent_fuel_imported,"production":vent_production,"reagents":_vent_reagents.duplicate(true)}

func apply_vent_receipt(receipt:Dictionary) -> void:
	# Native has already committed auxiliary counters and reagent projection.
	# As with apply_native_oxygen, publish the synchronous scalar view only.
	var kernel=aux_kernel
	aux_kernel=null
	vent_enabled=bool(receipt.get("enabled",vent_enabled))
	vent_fuel=float(receipt.fuel)
	vent_fuel_used=float(receipt.used)
	vent_fuel_imported=float(receipt.imported)
	vent_production=float(receipt.production)
	aux_kernel=kernel

func vent_step(sim,eco,dt:float) -> void:
	if not vent_enabled or has_surface() or sim.life.mode!="natural" or not eco.environment_enabled or not is_finite(dt) or dt<=0.0:
		return
	var bal=eco.balance
	var native_path:bool=graph_kernel!=null and graph_kernel.has_method("vent_react_commit") and graph_kernel.graph_active()
	if native_path and aux_kernel!=graph_kernel:
		push_error("native vent auxiliary owner unavailable")
		return
	# Only nonclosed worlds can import chemical energy across the boundary.
	if bal.boundary_mode(eco)!="closed":
		if native_path:
			var recharge_receipt:Dictionary=graph_kernel.vent_recharge_commit(vent_opening(),dt)
			if recharge_receipt.is_empty():
				push_error("native vent recharge rejected")
				return
			apply_vent_receipt(recharge_receipt)
		else:
			var recharge:=minf(VENT_FUEL_MAX-vent_fuel,dt*0.002)
			vent_fuel+=recharge
			vent_fuel_imported+=recharge
			# Separate finite reagent boundary inputs.
			for key in ["carbon","oxygen"]:
				var rate:=0.0005 if key=="carbon" else 0.0003
				var incoming:=minf(VENT_REAGENT_MAX-float(_vent_reagents[key]),dt*rate)
				Graph.put(graph_kernel,"ventReagents",_vent_reagents,key,float(_vent_reagents[key])+incoming)
				Graph.put(graph_kernel,"ventReagents",_vent_reagents,key+"Imported",float(_vent_reagents[key+"Imported"])+incoming)
	var oxygen:float=eco.oxygen
	if oxygen<=20.0 or vent_fuel<=0.0:
		return
	# Convert existing mineral mass into nutritional reserve. Chemical
	# energy and nutritional mass are separate abstract units. Allocate a
	# shared finite per-step fuel budget rather than preferentially exhausting
	# the entire field on the first resident in array order.
	var consumers:Array[Dictionary]=[]
	for c in sim.creatures:
		if c.spec.id!="tube_worm" or c.pos.y<530.0 or float(c.health)<=0.0 or float(c.get("digest",0.0))>=80.0 or vent_fuel<=0.0 or float(eco.oxygen)<=20.0:
			continue
		var mixing:=vent_mixing_factor(c.pos)
		if mixing<=0.0:
			continue
		consumers.append(c)
	if consumers.is_empty():
		return
	var shared_mass_limit:=minf(vent_fuel*0.25,minf(float(_vent_reagents.carbon),float(_vent_reagents.oxygen)))/float(consumers.size())
	for c in consumers:
		var mixing:=vent_mixing_factor(c.pos)
		var local_oxygen:=oxygen_at(float(c.pos.y),float(eco.oxygen))
		var desired:=minf(shared_mass_limit,minf(dt*0.004*mixing,minf(vent_fuel*0.25,maxf(0.0,minf(local_oxygen,float(eco.oxygen))-20.0)*0.01)))
		if desired<=0.0:
			continue
		if native_path:
			sync_column(eco)
			if column.native_kernel!=graph_kernel or bal.material.native_kernel!=graph_kernel or bal.physiology_kernel!=graph_kernel or eco.environment_kernel!=graph_kernel:
				push_error("native vent transaction owner unavailable")
				return
			var request:Dictionary={"desired":desired,"factor":8.0/maxf(0.5,sqrt(bal.biomass(c))),"efficiency":float(c.spec.get("metabolism",{}).get("assimilation",0.75)),"nutrients":float(eco.nutrients),"oxygen":float(eco.oxygen),"respiration":float(bal.oxygen_flow.get("respiration",0.0)),"layer":column.index_at(depth(float(c.pos.y))),"overflowLayer":column.index_at(depth(690.0))}
			var receipt:Dictionary=graph_kernel.vent_react_commit(str(c.uuid),vent_opening(),bal.native_physiology_opening(c),bal.native_material_opening(),request)
			if receipt.is_empty():
				push_error("native vent reaction rejected")
				return
			if float(receipt.mass)>0.0:
				var water_receipt:PackedFloat64Array=receipt.water
				column.apply_native_transfer(water_receipt)
				eco.nutrients=water_receipt[1]
				bal.apply_material_receipt(water_receipt,2+column.rows.size())
				eco.apply_native_oxygen(float(receipt.oxygen))
				c.digest=float(receipt.digest)
				c.digest_mass=float(receipt.reserve)
				c.gut_waste=float(receipt.gut)
				apply_vent_receipt(receipt.vent)
				bal.ledger.add("gutOverflow",float(receipt.overflow))
				bal.consumed+=float(receipt.mass)
			continue
		var substrate:float=bal.withdraw_minerals(eco,desired,false,float(c.pos.y))
		if substrate<=0.0:
			continue
		vent_fuel=maxf(0.0,vent_fuel-substrate*4.0)
		vent_fuel_used+=substrate*4.0
		vent_production+=substrate
		Graph.put(graph_kernel,"ventReagents",_vent_reagents,"carbon",maxf(0.0,float(_vent_reagents.carbon)-substrate))
		Graph.put(graph_kernel,"ventReagents",_vent_reagents,"oxygen",maxf(0.0,float(_vent_reagents.oxygen)-substrate))
		Graph.put(graph_kernel,"ventReagents",_vent_reagents,"extent",float(_vent_reagents.extent)+substrate)
		Graph.put(graph_kernel,"ventReagents",_vent_reagents,"sulfurProduct",float(_vent_reagents.sulfurProduct)+substrate*4.0)
		Graph.put(graph_kernel,"ventReagents",_vent_reagents,"waterProduct",float(_vent_reagents.waterProduct)+substrate*3.0)
		Graph.put(graph_kernel,"ventReagents",_vent_reagents,"organicEquivalent",float(_vent_reagents.organicEquivalent)+substrate)
		# Existing substrate transfer is the only nutritional mass credit.
		bal.oxygen_adjust(eco,-substrate*0.5,"respiration")
		bal.feed(c,substrate,false,eco)

func state() -> Dictionary:
	return {"revision":1,"vent":{"enabled":vent_enabled,"fuel":vent_fuel,"used":vent_fuel_used,"imported":vent_fuel_imported,"production":vent_production,"reagents":_vent_reagents.duplicate(true)},"bed":bed.state(),"biomeId":biome,"clock":clock,"event":event,"eventUntil":event_until,"eventCount":event_count,"nextEvent":next_event,"seaIce":sea_ice,"daylight":daylight,"seasonal":seasonal,"snowImported":snow_imported,"snowRecycled":snow_recycled,"migrationWindows":migration_windows,"migrationWindow":migration_window,"waterColumn":column.rows.duplicate(true),"routePhase":route_phase,"environmentHistory":_event_history.duplicate(true),"recoveryKind":recovery_kind,"recoveryUntil":recovery_until,"environmentPhases":_phases.duplicate(true)}
func restore(raw:Variant,id:String) -> bool:
	# Restore through a detached candidate, never reset a live vent before validation.
	if _native_vent_active():
		return false
	if not clear() or not configure(id):
		return false
	if raw==null:
		return true
	if not raw is Dictionary or raw.get("revision")!=1 or raw.get("biomeId")!=id or not EVENTS.has(raw.get("event")) or not raw.get("migrationWindow") is bool:
		return false
	for k in ["clock","eventUntil","eventCount","nextEvent","seaIce","daylight","seasonal","snowImported","migrationWindows"]:
		var v:Variant=raw.get(k)
		if not (v is int or v is float) or not is_finite(float(v)) or (k!="seasonal" and v<0.0):
			return false
	if raw.seaIce>0.92 or raw.daylight>1.0 or (id.is_empty() and (raw.seaIce!=0 or raw.event!="" or raw.migrationWindow)) or absf(float(raw.seasonal))>1.0 or raw.eventCount!=floor(float(raw.eventCount)) or raw.migrationWindows!=floor(float(raw.migrationWindows)):
		return false
	var vent:Variant=raw.get("vent",{"enabled":false,"fuel":0.0,"used":0.0,"imported":0.0,"production":0.0})
	if not vent is Dictionary or not vent.get("enabled") is bool:
		return false
	for key in ["fuel","used","imported","production"]:
		var value:Variant=vent.get(key)
		if not (value is int or value is float) or not is_finite(float(value)) or value<0.0:
			return false
	if vent.enabled and (not VENT_BIOMES.has(id) or has_surface()):
		return false
	if float(vent.fuel)>VENT_FUEL_MAX or absf(float(vent.used)-float(vent.production)*4.0)>maxf(0.00001,float(vent.used)*1e-10):
		return false
	var opening:float=VENT_FUEL_MAX if vent.enabled else 0.0
	if absf(opening+float(vent.imported)-float(vent.used)-float(vent.fuel))>maxf(0.00001,float(vent.used)*1e-10):
		return false
	if not vent.enabled and (float(vent.fuel)+float(vent.used)+float(vent.imported)+float(vent.production))!=0.0:
		return false
	vent_enabled=vent.enabled
	vent_fuel=float(vent.fuel)
	vent_fuel_used=float(vent.used)
	vent_fuel_imported=float(vent.imported)
	vent_production=float(vent.production)
	var reagents:Variant=vent.get("reagents",opening_reagents(vent_production) if vent_enabled else {})
	if vent_enabled:
		if not valid_reagents(reagents,vent_production):
			return false
	elif not reagents is Dictionary or not reagents.is_empty():
		return false
	Graph.clear(graph_kernel,"ventReagents",_vent_reagents)
	Graph.merge(graph_kernel,"ventReagents",_vent_reagents,reagents.duplicate(true))
	if not bed.restore(raw.get("bed")) or (not active() and not bed.cells.is_empty()):
		return false
	clock=float(raw.clock)
	event=str(raw.event)
	event_until=float(raw.eventUntil)
	event_count=int(raw.eventCount)
	next_event=float(raw.nextEvent)
	sea_ice=float(raw.seaIce)
	daylight=float(raw.daylight)
	seasonal=float(raw.seasonal)
	snow_imported=float(raw.snowImported)
	var recycled:Variant=raw.get("snowRecycled",0.0)
	if not (recycled is int or recycled is float) or not is_finite(float(recycled)) or recycled<0.0:
		return false
	snow_recycled=float(recycled)
	migration_windows=int(raw.migrationWindows)
	migration_window=raw.migrationWindow
	var phase:Variant=raw.get("routePhase",0.0)
	if not (phase is int or phase is float) or not is_finite(float(phase)) or phase<0.0 or phase>=1.0:
		return false
	route_phase=float(phase)
	var history_rows:Variant=raw.get("environmentHistory",[])
	if not history_rows is Array or history_rows.size()>HISTORY_LIMIT:
		return false
	var allowed:Array=EVENTS+["day","night","spring","summer","autumn","winter","season_disabled","ice_present","ice_clear"]
	var previous:float=0.0
	for row in history_rows:
		if not row is Dictionary or not row.get("kind") is String or not allowed.has(row.kind) or row.kind=="" or not ["start","end","recovering","recovered"].has(row.get("state")):
			return false
		var timestamp:Variant=row.get("clock")
		if not (timestamp is int or timestamp is float) or not is_finite(float(timestamp)) or timestamp<previous or timestamp>clock:
			return false
		previous=float(timestamp)
		Graph.append(graph_kernel,"environmentHistory",_event_history,{"kind":row.kind,"state":row.state,"clock":previous})
	var recover:Variant=raw.get("recoveryKind","")
	var until:Variant=raw.get("recoveryUntil",0.0)
	if not recover is String or not EVENTS.has(recover) or not (until is int or until is float) or not is_finite(float(until)) or until<0.0 or until>clock+600.0 or (recover=="" and until!=0.0):
		return false
	recovery_kind=recover
	recovery_until=float(until)
	var saved_phases:Variant=raw.get("environmentPhases",{})
	if not saved_phases is Dictionary or saved_phases.size()>3:
		return false
	var phase_values:Dictionary={"day":["day","night"],"season":["spring","summer","autumn","winter","season_disabled"],"ice":["ice_present","ice_clear"]}
	for axis in saved_phases:
		if not phase_values.has(axis) or not phase_values[axis].has(saved_phases[axis]):
			return false
	Graph.clear(graph_kernel,"environmentPhases",_phases)
	Graph.merge(graph_kernel,"environmentPhases",_phases,saved_phases.duplicate(true))
	return true
func summary() -> Dictionary:
	var out:=state()
	out.surfaceAccess=has_surface()
	out.openingHalfWidth=opening_half_width()
	out.iceRestAvailable=has_surface() and sea_ice>=0.25
	out.iceNursery=nursery_available("ice")
	out.shoreNursery=nursery_available("shore")
	out.depthMin=float(profile.depthMeters[0]) if active() else 0.0
	out.depthMax=float(profile.depthMeters[1]) if active() else 0.0
	out.model="provisional_game_environment"
	out.layers=[]
	if active():
		var lo:float=out.depthMin
		var hi:float=out.depthMax
		for band in [["surface",0.0,200.0],["twilight",200.0,1000.0],["deep",1000.0,11000.0]]:
			var start:float=maxf(lo,float(band[1]))
			var end:float=minf(hi,float(band[2]))
			if end>start:
				out.layers.append({"id":band[0],"minDepth":start,"maxDepth":end,"pressureBar":1.0+(start+end)*0.05})
	return out
