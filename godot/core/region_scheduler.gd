extends RefCounted
## Bounded cached-decision work, not a biological event queue.
## Urgent/full-rate work bypasses the soft budget. Low-frequency regional
## work can be postponed by at most one tick, then mandatory. Each region
## has one cursor, not one duplicate copy of resident or resource state.
const Regions=preload("res://core/region_index.gd")
const N:=Regions.COLS*Regions.ROWS
const SOFT_BUDGET:=4
const MAX_TICK:=9007199254740990
var last_serviced:Array[int]=[]
var last_tick:int=-1
var last_stats:Dictionary={}

func _init() -> void:
	clear()

func clear() -> void:
	last_serviced.resize(N)
	last_serviced.fill(-1)
	last_tick=-1
	last_stats={}

static func valid_state(raw:Variant) -> bool:
	if not raw is Dictionary or raw.size()!=3:
		return false
	var version:Variant=raw.get("version")
	if not (version is int or version is float) or version!=1:
		return false
	var tick:Variant=raw.get("tick")
	if not (tick is int or tick is float) or not is_finite(float(tick)) or tick<0 or tick>MAX_TICK or tick!=int(tick):
		return false
	var cursors:Variant=raw.get("lastServiced")
	if not cursors is Array or cursors.size()!=N:
		return false
	for value in cursors:
		if not (value is int or value is float) or not is_finite(float(value)) or value< -1 or value>=tick or value!=int(value):
			return false
	return true

func state(next_tick:int) -> Dictionary:
	return {"version":1,"tick":next_tick,"lastServiced":last_serviced.duplicate()}

func restore(raw:Dictionary) -> bool:
	if not valid_state(raw):
		return false
	clear()
	for i in range(N):
		last_serviced[i]=int(raw.lastServiced[i])
	last_tick=int(raw.tick)-1
	return true

func plan(tick:int,regions:Array[int],intervals:Array[int],force:bool) -> Array[bool]:
	var selected:Array[bool]=[]
	selected.resize(regions.size())
	selected.fill(false)
	if regions.size()!=intervals.size() or tick<=last_tick:
		# Invalid scheduler input must not suppress a decision.
		selected.fill(true)
		return selected
	var stride:Array[int]=[]
	stride.resize(N)
	stride.fill(0)
	for i in range(regions.size()):
		var region:int=regions[i]
		if region<0 or region>=N or intervals[i]<=1 or force:
			selected[i]=true
		if region>=0 and region<N and intervals[i]>1:
			var step:=clampi(intervals[i],2,4)
			stride[region]=step if stride[region]==0 else mini(stride[region],step)
	var chosen:Dictionary={}
	var due:Array[int]=[]
	var deferred:=0
	var mandatory:=0
	for region in range(N):
		if stride[region]==0:
			continue
		var age:=tick-last_serviced[region]
		if force or last_serviced[region]<0 or age>stride[region]:
			chosen[region]=true
			mandatory+=1
		elif age>=stride[region]:
			due.append(region)
	# Fair tie-breaker uses stable region index and oldest cursor.
	due.sort_custom(func(a:int,b:int)->bool: return a<b if last_serviced[a]==last_serviced[b] else last_serviced[a]<last_serviced[b])
	for i in range(due.size()):
		if i<SOFT_BUDGET:
			chosen[due[i]]=true
		else:
			deferred+=1
	for region in chosen:
		last_serviced[region]=tick
	for i in range(regions.size()):
		if chosen.has(regions[i]):
			selected[i]=true
	last_tick=tick
	last_stats={"servicedRegions":chosen.size(),"deferredRegions":deferred,"mandatoryRegions":mandatory,"softBudget":SOFT_BUDGET,"maximumDeferralTicks":1}
	return selected
