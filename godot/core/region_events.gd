extends RefCounted
## Same-deadline ecological event lane, single simulation writer.
## Shared resource mutations never cross their original ecology step.
## Index only immutable positions; canonical rows and resource order remain
## with the existing ecology owner. There is no durable duplicate event state.
const Regions=preload("res://core/region_index.gd")
const MAX_DETRITUS:=96
const SOFT_BATCH:=16
var buckets:Dictionary={}
var indexed_count:int=-1
var last_stats:Dictionary={}
var totals:Dictionary={}
var claims:Dictionary={}
var expected:Dictionary={}
var completed:Dictionary={}
var finalized:=false

func clear() -> void:
	totals.clear()
	begin()

func begin() -> void:
	finalized=false
	claims.clear()
	expected.clear()
	completed.clear()
	buckets.clear()
	indexed_count=-1
	last_stats={"scavengeCandidates":0,"scavengeChecks":0,"scavengeCommits":0,"excretionDue":0,"excretionProcessed":0,"deadlineBatches":0,"overflow":0,"duplicateClaims":0,"excretionInitialized":0,"excretionReleased":0,"releasedMass":0.0,"scavengedMass":0.0}

func claim(kind:String,uid:String) -> bool:
	var key:=kind+":"+uid
	if finalized or uid.is_empty() or claims.has(key):
		last_stats.duplicateClaims+=1
		return false
	claims[key]=true
	return true

# Build and validate a due set before any release is applied. UUID identity,
# rather than a mutable dense index, is the per-deadline execution fence.
func prepare_excretion(creatures:Array,due:Array[int]) -> bool:
	expected.clear()
	completed.clear()
	for index in due:
		if index<0 or index>=creatures.size():
			return false
		var uid:String=str(creatures[index].get("uuid",""))
		if uid.is_empty() or expected.has(uid):
			return false
		expected[uid]=index
	return true

func complete_excretion(uid:String,index:int,released:float) -> bool:
	if finalized or not expected.has(uid) or int(expected[uid])!=index or not claims.has("excretion:"+uid) or completed.has(uid) or not is_finite(released) or (released!=-1.0 and released<=0.0):
		return false
	completed[uid]=true
	last_stats.excretionProcessed+=1
	if released<0.0:
		last_stats.excretionInitialized+=1
	else:
		last_stats.excretionReleased+=1
		last_stats.releasedMass+=released
	return true

func deadline_complete() -> bool:
	return completed.size()==expected.size() and int(last_stats.excretionProcessed)==int(last_stats.excretionDue)

func finish() -> bool:
	if finalized or not deadline_complete() or int(last_stats.duplicateClaims)>0:
		return false
	finalized=true
	for key in last_stats:
		totals[key]=totals.get(key,0)+last_stats[key]
	totals["steps"]=int(totals.get("steps",0))+1
	return true

func summary() -> Dictionary:
	return {"last":last_stats.duplicate(true),"totals":totals.duplicate(true)}

func rebuild_detritus(rows:Array) -> bool:
	buckets.clear()
	indexed_count=-1
	if rows.size()>MAX_DETRITUS:
		return false
	for i in range(rows.size()):
		if not rows[i] is Dictionary:
			buckets.clear()
			return false
		var p:Variant=rows[i].get("pos")
		if not p is Vector2 or not p.is_finite():
			buckets.clear()
			return false
		var key:=Regions.cell(p)
		if not buckets.has(key):
			buckets[key]=[]
		buckets[key].append(i)
	indexed_count=rows.size()
	return true

func candidates(rows:Array,p:Vector2) -> Array[int]:
	var out:Array[int]=[]
	if indexed_count!=rows.size() and not rebuild_detritus(rows):
		# Fail open to reference scan, not a dropped biological event.
		last_stats.overflow+=1
		for i in range(rows.size()):
			out.append(i)
		return out
	var lo:=Regions.cell(p-Vector2.ONE*32.0)
	var hi:=Regions.cell(p+Vector2.ONE*32.0)
	if lo<0 or hi<0:
		last_stats.overflow+=1
		for i in range(rows.size()):
			out.append(i)
		return out
	for y in range(floori(float(lo)/Regions.COLS),floori(float(hi)/Regions.COLS)+1):
		for x in range(lo%Regions.COLS,hi%Regions.COLS+1):
			out.append_array(buckets.get(y*Regions.COLS+x,[]))
	out.sort()
	last_stats.scavengeCandidates+=out.size()
	return out

static func excretion_due(c:Dictionary,clock:float) -> bool:
	return float(c.get("gut_waste",0.0))>=0.08 and clock>=float(c.get("next_excretion",0.0))

func due_excretion(creatures:Array,clock:float) -> Array[int]:
	var out:Array[int]=[]
	for i in range(creatures.size()):
		if excretion_due(creatures[i],clock):
			out.append(i)
	last_stats.excretionDue=out.size()
	# All batches are due NOW, including far regions. Soft batch size is
	# for bounded traversal/telemetry, not permission to defer mass.
	last_stats.deadlineBatches=ceili(float(out.size())/SOFT_BATCH)
	return out
