extends RefCounted
## Quantitative GAME traits, not actual alleles, fitness or genetic measurements.
## Pure helpers. The existing Life owner supplies its sole RNG and commits births.
const VERSION:int=1
const Cog=preload("res://core/cognition_runtime.gd")
const EVIDENCE:String="game_approximation"
const KEYS:Array[String]=["hue","size","speed","boldness"]

static func finite_or(value:Variant,fallback:float) -> float:
	return float(value) if (value is int or value is float) and is_finite(float(value)) else fallback

static func read_trait(genome:Dictionary,key:String) -> float:
	var fallback:float=0.0 if key=="hue" else (0.5 if key=="boldness" else 1.0)
	return bounded_trait(key,finite_or(genome.get(key),fallback))

static func valid_genome(raw:Variant) -> bool:
	if not raw is Dictionary or raw.size()!=5 or not raw.get("mutated") is bool:
		return false
	for key in KEYS:
		var value:Variant=raw.get(key)
		if not (value is int or value is float) or not is_finite(float(value)) or float(value)<float(TRAIT_BOUNDS[key][0]) or float(value)>float(TRAIT_BOUNDS[key][1]):
			return false
	return true

static func equal_genome(a:Variant,b:Variant) -> bool:
	if not valid_genome(a) or not valid_genome(b) or a.mutated!=b.mutated:
		return false
	for key in KEYS:
		if float(a[key])!=float(b[key]):
			return false
	return true

const TRAIT_BOUNDS={"hue":[-0.45,0.45],"size":[0.65,1.4],"speed":[0.7,1.3],"boldness":[0.0,1.0]}
static func bounded_trait(key:String,value:float) -> float:
	var bounds:Array=TRAIT_BOUNDS[key]
	var fallback:float=0.0 if key=="hue" else (0.5 if key=="boldness" else 1.0)
	return clampf(value,float(bounds[0]),float(bounds[1])) if is_finite(value) else fallback

static func inherit(a:Dictionary,b:Dictionary,spec:Dictionary,rng:RandomNumberGenerator,genetics_enabled:bool,mutation_rate:float) -> Dictionary:
	var authored:Dictionary=spec.get("genetics",{}) if spec.get("genetics",{}) is Dictionary else {}
	var safe_rate:float=clampf(mutation_rate,0.0,1.0) if is_finite(mutation_rate) else 0.0
	var rate:float=clampf(finite_or(authored.get("mutationRate",safe_rate),safe_rate),0.0,0.25) if not authored.is_empty() else safe_rate
	var strength:float=clampf(finite_or(authored.get("mutationStrength",1.0),1.0),0.25,1.0)
	var genes: Dictionary = {}
	for key in ["hue","size","speed","boldness"]:
		var x:float=read_trait(a,key)
		var y:float=read_trait(b,key)
		genes[key] = lerpf(x,y,rng.randf()) if genetics_enabled else (0.0 if key == "hue" else (0.5 if key == "boldness" else 1.0))
	genes.mutated = genetics_enabled and rng.randf() < clampf(rate,0.0,1.0)
	if genes.mutated:
		genes.hue = clampf(float(genes.hue) + rng.randf_range(0.12,0.28)*strength*(-1.0 if rng.randf()<0.5 else 1.0),-0.45,0.45)
		genes.size = clampf(float(genes.size)+rng.randf_range(-0.15,0.15)*strength,0.65,1.4)
		genes.speed = clampf(float(genes.speed)+rng.randf_range(-0.1,0.1)*strength,0.7,1.3)
		genes.boldness=clampf(float(genes.boldness)+rng.randf_range(-0.1,0.1)*strength,0.0,1.0)
	for key in TRAIT_BOUNDS:
		genes[key]=bounded_trait(key,float(genes[key]))
	return genes


# Optional exact binary64 transport attached only to detached snapshot rows.
# Decimal values remain available for legacy clients. Refuse inconsistent
# projections; do not replace a materially different or invalid genome.
static func capture_exact(row:Dictionary,key:String) -> void:
	var genome:Variant=row.get(key)
	if not valid_genome(genome):
		return
	var wire:Dictionary={}
	for trait_key in KEYS:
		wire[trait_key]=Cog.encode_f64(float(genome[trait_key]))
	row[key+"F64"]=wire

static func restore_exact(row:Dictionary,key:String) -> bool:
	var field:String=key+"F64"
	if not row.has(field):
		return true # legacy decimal representation
	var wire:Variant=row[field]
	var genome:Variant=row.get(key)
	if not wire is Dictionary or wire.size()!=KEYS.size() or not valid_genome(genome):
		return false
	var decoded:Dictionary=genome.duplicate(true)
	for trait_key in KEYS:
		var value:Variant=Cog.decode_f64(wire.get(trait_key))
		if value==null or absf(float(value)-float(genome[trait_key]))>1e-12:
			return false
		decoded[trait_key]=float(value)
	if not valid_genome(decoded):
		return false
	row[key]=decoded
	row.erase(field)
	return true

# A brood contains the immutable parent genomes captured at conception.
# Existing lineage remains authoritative; missing parents are not invented.
static func valid_parent_sources(brood:Dictionary,lineage:Dictionary) -> bool:
	var parents:Variant=brood.get("parents")
	var spec:Variant=brood.get("spec")
	var generation:Variant=brood.get("generation")
	if not parents is Array or parents.size()<1 or parents.size()>2 or not spec is Dictionary or not spec.get("id") is String or not (generation is int or generation is float) or not is_finite(float(generation)) or float(generation)<1.0 or float(generation)>1000000.0 or float(generation)!=float(int(generation)):
		return false
	if not valid_genome(brood.get("genome_a")) or not valid_genome(brood.get("genome_b")):
		return false
	var remote:Dictionary={}
	if brood.has("sharedGestation"):
		if OS.get_environment("NEONOCEAN_SHARED_GESTATION_DIR").is_empty() or not brood.sharedGestation is Dictionary or parents.size()!=2 or spec.id!="humpback_whale" or brood.get("kind")!="live" or brood.get("carrier")!=parents[0] or float(brood.get("count",0))!=1.0:
			return false
		remote=brood.sharedGestation
		if remote.size()!=5 or remote.get("father")!=parents[1] or lineage.has(parents[1]) or not equal_genome(remote.get("genome"),brood.genome_b):
			return false
		var child:Variant=remote.get("childUUID")
		var digest:Variant=remote.get("planDigest")
		var gen:Variant=remote.get("generation")
		if not child is String or child.length()!=36 or child in parents or lineage.has(child) or not digest is String or digest.length()!=64 or not (gen is int or gen is float) or not is_finite(float(gen)) or float(gen)<0.0 or float(gen)>=float(generation) or float(gen)!=float(int(gen)):
			return false
	var maximum:int=-1
	var seen:Dictionary={}
	for i in range(parents.size()):
		var uid:Variant=parents[i]
		if not remote.is_empty() and i==1:
			maximum=maxi(maximum,int(remote.generation))
			continue
		if not uid is String or uid.is_empty() or seen.has(uid) or not lineage.has(uid):
			return false
		seen[uid]=true
		var row:Variant=lineage[uid]
		if not row is Dictionary or row.get("species_id")!=spec.id or not equal_genome(row.get("genome"),brood.genome_a if i==0 else brood.genome_b):
			return false
		var n:Variant=row.get("generation")
		if not (n is int or n is float) or not is_finite(float(n)) or float(n)<0.0 or float(n)>=float(generation) or float(n)!=float(int(n)):
			return false
		maximum=maxi(maximum,int(n))
	return int(generation)==maximum+1 and (parents.size()==2 or equal_genome(brood.genome_a,brood.genome_b))

static func trait_bucket(key:String,v:float) -> int:
	var limits:Array=TRAIT_BOUNDS[key]
	return clampi(floori(5.0*(v-float(limits[0]))/(float(limits[1])-float(limits[0]))),0,4)

static func empty_outcomes() -> Dictionary:
	var result:Dictionary={}
	for key in KEYS:
		var rows:Array=[]
		for i in range(5):
			rows.append({"recorded":0,"living":0,"deaths":0,"removed":0,"unknown":0,"retainedOffspringLinks":0,"parentsWithRecordedOffspring":0})
		result[key]=rows
	return result

static func count_outcome(cohort:Dictionary,genome:Dictionary,field:String) -> void:
	for key in KEYS:
		var bucket:int=trait_bucket(key,float(genome[key]))
		var cell:Dictionary=cohort.traitOutcomes[key][bucket]
		cell[field]=int(cell[field])+1

# A detached distribution of actually registered individual game traits.
# No invalid values are silently clamped into statistics. Variance is the
# population variance of the represented sample, not additive genetic variance.
static func distribution(genomes:Array) -> Dictionary:
	var count:int=0
	var excluded:int=0
	var means:Dictionary={}
	var m2:Dictionary={}
	var bins:Dictionary={}
	for key in KEYS:
		means[key]=0.0
		m2[key]=0.0
		bins[key]=[0,0,0,0,0]
	for genome in genomes:
		if not valid_genome(genome):
			excluded+=1
			continue
		count+=1
		for key in KEYS:
			var v:float=float(genome[key])
			var delta:float=v-float(means[key])
			means[key]=float(means[key])+delta/float(count)
			m2[key]=float(m2[key])+delta*(v-float(means[key]))
			var bucket:int=trait_bucket(key,v)
			bins[key][bucket]+=1
	var traits:Dictionary={}
	for key in KEYS:
		traits[key]={"mean":means[key] if count>0 else null,"variance":maxf(0.0,float(m2[key])/float(count)) if count>0 else null,"bins":bins[key],"range":TRAIT_BOUNDS[key].duplicate()}
	return {"count":count,"excluded":excluded,"traits":traits,"evidence":EVIDENCE,"unit":"game_trait"}

# On-demand retained-lineage cohort accounting. Living members are censored,
# owner removals are distinct from natural deaths, archived/missing ancestors
# are explicitly unknown. No fabricated survival probabilities or fitness.
static func cohort_report(creatures:Array,lineage:Dictionary) -> Dictionary:
	var live:Dictionary={}
	for c in creatures:
		live[str(c.get("uuid",""))]=c
	var cohorts:Dictionary={}
	var membership:Dictionary={}
	var genomes:Dictionary={}
	var excluded:int=0
	var missing_parents:int=0
	var inconsistent:int=0
	# JSON object order is not durable. Stable UUID order makes Welford
	# aggregation deterministic without rounding or changing saved genes.
	var ordered:Array=lineage.keys()
	ordered.sort()
	for uid in ordered:
		var row:Variant=lineage[uid]
		if not row is Dictionary or not row.get("species_id") is String or not row.get("parents") is Array or not valid_genome(row.get("genome")):
			excluded+=1
			continue
		var gen:Variant=row.get("generation")
		if not (gen is int or gen is float) or not is_finite(float(gen)) or float(gen)<0.0 or float(gen)>1000000.0 or float(gen)!=float(int(gen)):
			excluded+=1
			continue
		var key:String=str(row.species_id)+":"+str(int(gen))
		if not cohorts.has(key):
			cohorts[key]={"speciesId":row.species_id,"generation":int(gen),"recorded":0,"living":0,"deaths":0,"removed":0,"unknown":0,"birthsWithParents":0,"parentless":0,"mutated":0,"retainedOffspringLinks":0,"parentsWithRecordedOffspring":0,"deathCauses":{},"origins":{"founder":0,"immigration":0,"birth":0,"unknown":0},"traitOutcomes":empty_outcomes()}
			genomes[key]=[]
		var cohort:Dictionary=cohorts[key]
		membership[uid]=key
		cohort.recorded+=1
		count_outcome(cohort,row.genome,"recorded")
		var origin:String=str(row.get("origin","birth" if not row.parents.is_empty() else "unknown"))
		if not origin in ["founder","immigration","birth"] or (origin=="birth")!=not row.parents.is_empty():
			origin="unknown"
		cohort.origins[origin]+=1
		cohort.mutated+=int(bool(row.genome.mutated))
		genomes[key].append(row.genome)
		if row.parents.is_empty():
			cohort.parentless+=1
		else:
			cohort.birthsWithParents+=1
		if live.has(uid):
			var resident:Dictionary=live[uid]
			if row.get("death_at")!=null or row.get("removed_at")!=null or not equal_genome(row.genome,resident.get("genome")) or str(resident.spec.id)!=str(row.species_id):
				inconsistent+=1
				cohort.unknown+=1
				count_outcome(cohort,row.genome,"unknown")
			else:
				cohort.living+=1
				count_outcome(cohort,row.genome,"living")
		elif row.get("death_at")!=null and row.get("removed_at")==null:
			cohort.deaths+=1
			count_outcome(cohort,row.genome,"deaths")
			var cause:String=str(row.get("death_cause","unknown"))
			cohort.deathCauses[cause]=int(cohort.deathCauses.get(cause,0))+1
		elif row.get("removed_at")!=null and row.get("death_at")==null:
			cohort.removed+=1
			count_outcome(cohort,row.genome,"removed")
		else:
			cohort.unknown+=1
			count_outcome(cohort,row.genome,"unknown")
	var productive:Dictionary={}
	for uid in membership:
		var row:Dictionary=lineage[uid]
		var seen:Dictionary={}
		for parent in row.parents:
			if not parent is String or parent==uid or seen.has(parent):
				inconsistent+=1
				continue
			seen[parent]=true
			if not membership.has(parent):
				missing_parents+=1
				continue
			var parent_row:Dictionary=lineage[parent]
			if parent_row.species_id!=row.species_id or int(parent_row.generation)>=int(row.generation):
				inconsistent+=1
				continue
			var cohort:Dictionary=cohorts[membership[parent]]
			cohort.retainedOffspringLinks+=1
			count_outcome(cohort,parent_row.genome,"retainedOffspringLinks")
			if not productive.has(parent):
				productive[parent]=true
				cohort.parentsWithRecordedOffspring+=1
				count_outcome(cohort,parent_row.genome,"parentsWithRecordedOffspring")
	for key in cohorts:
		cohorts[key]["distribution"]=distribution(genomes[key])
	var missing_live:int=0
	for uid in live:
		if not membership.has(uid):
			missing_live+=1
	return {"version":VERSION,"evidence":EVIDENCE,"scope":"retained_lineage_only","cohorts":cohorts,"excludedRows":excluded,"missingParentLinks":missing_parents,"missingLivingRows":missing_live,"inconsistentRows":inconsistent,"causalSelectionMeasured":false,"effectivePopulationSizeMeasured":false}


# Matched descriptive selection differentials within a retained generation.
# These are sample means for recorded outcomes, not causal fitness or
# heritability estimates; missing and removed individuals are not deaths.
static func selection_observation(creatures:Array,lineage:Dictionary) -> Dictionary:
	var report:Dictionary=cohort_report(creatures,lineage)
	var groups:Dictionary={}
	var ids:Array=lineage.keys()
	ids.sort()
	var live:Dictionary={}
	for c in creatures:
		live[str(c.get("uuid",""))]=c
	var members:Dictionary={}
	for uid in ids:
		var row:Variant=lineage[uid]
		if not row is Dictionary or not row.get("species_id") is String or not row.get("parents") is Array or not valid_genome(row.get("genome")):
			continue
		var generation:Variant=row.get("generation")
		if not (generation is int or generation is float) or not is_finite(float(generation)) or float(generation)<0.0 or float(generation)>1000000.0 or float(generation)!=float(int(generation)):
			continue
		var key:String=str(row.species_id)+":"+str(int(generation))
		if not report.cohorts.has(key):
			continue
		members[uid]=key
		if not groups.has(key):
			groups[key]={"living":[],"deaths":[],"recordedParents":[],"offspringWeightedParents":[],"other":[]}
		if live.has(uid):
			var resident:Dictionary=live[uid]
			if row.get("death_at")!=null or row.get("removed_at")!=null or not equal_genome(row.genome,resident.get("genome")) or str(resident.get("spec",{}).get("id",""))!=str(row.species_id):
				groups[key].other.append(row.genome)
			else:
				groups[key].living.append(row.genome)
		elif row.get("death_at")!=null and row.get("removed_at")==null:
			groups[key].deaths.append(row.genome)
		else:
			groups[key].other.append(row.genome)
	# Derive reproductive outcomes from the child's retained authoritative
	# parent links, matching cohort_report. Do not rely on cached children.
	var productive:Dictionary={}
	for uid in ids:
		if not members.has(uid):
			continue
		var row:Dictionary=lineage[uid]
		var seen:Dictionary={}
		for parent in row.parents:
			if not parent is String or parent==uid or seen.has(parent):
				continue
			seen[parent]=true
			if not members.has(parent):
				continue
			var parent_row:Dictionary=lineage[parent]
			if parent_row.species_id!=row.species_id or int(parent_row.generation)>=int(row.generation):
				continue
			productive[parent]=int(productive.get(parent,0))+1
	for uid in ids:
		if productive.has(uid):
			var group:Dictionary=groups[members[uid]]
			group.recordedParents.append(lineage[uid].genome)
			# One entry per retained, valid child-parent link, bounded by
			# twice the lineage size. Use sorted parent order for stable
			# aggregation. Distinct-parent and contribution-weighted
			# means deliberately measure different descriptive outcomes.
			for i in range(int(productive[uid])):
				group.offspringWeightedParents.append(lineage[uid].genome)
	var result:Dictionary={}
	for key in groups:
		var sample:Dictionary={}
		for status in groups[key]:
			sample[status]=distribution(groups[key][status])
		var delta:Dictionary={}
		for trait_key in KEYS:
			var alive:Variant=sample.living.traits[trait_key].mean
			var dead:Variant=sample.deaths.traits[trait_key].mean
			var parent:Variant=sample.recordedParents.traits[trait_key].mean
			var total:Variant=report.cohorts[key].distribution.traits[trait_key].mean
			var weighted:Variant=sample.offspringWeightedParents.traits[trait_key].mean
			delta[trait_key]={"livingMinusDead":float(alive)-float(dead) if alive!=null and dead!=null else null,"recordedParentsMinusCohort":float(parent)-float(total) if parent!=null and total!=null else null,"offspringWeightedParentsMinusCohort":float(weighted)-float(total) if weighted!=null and total!=null else null}
		result[key]={"samples":sample,"differences":delta}
	return {"version":VERSION,"evidence":EVIDENCE,"scope":"retained_observational_cohorts","groups":result,"offspringWeighting":"one_retained_valid_parent_link","completeLifetimeFitnessMeasured":false,"causalSelectionMeasured":false,"neutralDriftMeasured":false}


# Detached finite-population null experiment. Uniform parental sampling with
# replacement, existing quantitative inheritance, mutation disabled, no fitness,
# mortality or migration. The interpolation model itself can reduce variance:
# this is a gameplay null baseline, not an allele-based drift or Ne estimator.
# Never consumes Life RNG, mutates residents, or runs from the ecology tick.
static func neutral_drift_control(founders:Array,generations:int,seed:int) -> Dictionary:
	var n:int=founders.size()
	if n<2 or n>256 or generations<0 or generations>32:
		return {"accepted":false,"reason":"bounds"}
	for genome in founders:
		if not valid_genome(genome):
			return {"accepted":false,"reason":"invalid_genome"}
	var rng:=RandomNumberGenerator.new()
	rng.seed=seed
	var current:Array=founders.duplicate(true)
	var history:Array=[distribution(current)]
	for generation in range(1,generations+1):
		var offspring:Array=[]
		for i in range(n):
			var a:Dictionary=current[rng.randi_range(0,n-1)]
			var b:Dictionary=current[rng.randi_range(0,n-1)]
			offspring.append(inherit(a,b,{},rng,true,0.0))
		current=offspring
		history.append(distribution(current))
	return {"accepted":true,"version":VERSION,"evidence":EVIDENCE,"scope":"detached_uniform_parent_game_null","populationSize":n,"generations":generations,"history":history,"mutationEnabled":false,"selectionEnabled":false,"migrationEnabled":false,"effectivePopulationSizeMeasured":false,"causalSelectionMeasured":false}

# Matched directional selection experiment on the quantitative game traits.
# A normalized signed pressure changes *only* reproductive opportunity.
# No deaths, ecological units, empirical fitness, migration, or actual
# resident edits are inferred. Uniform and weighted arms consume identical
# RNG draw patterns; at zero pressure the two histories must be identical.
# Each generation receives exactly 2*N population-level parent draws,
# with each eligible individual's expected share represented by the weight.
static func selection_trial_arm(founders:Array,generations:int,seed:int,trait_key:String,pressure:float) -> Array:
	var rng:=RandomNumberGenerator.new()
	rng.seed=seed
	var current:Array=founders.duplicate(true)
	var n:int=current.size()
	var limits:Array=TRAIT_BOUNDS[trait_key]
	var history:Array=[]
	for generation in range(generations):
		var cumulative:PackedFloat64Array=PackedFloat64Array()
		var total:float=0.0
		var expected_sum:float=0.0
		var observed_sum:float=0.0
		var contributions:PackedInt32Array=PackedInt32Array()
		contributions.resize(n)
		for genome in current:
			var v:float=float(genome[trait_key])
			var normalized:float=2.0*(v-float(limits[0]))/(float(limits[1])-float(limits[0]))-1.0
			var weight:float=1.0+pressure*normalized
			total+=weight
			expected_sum+=weight*v
			cumulative.append(total)
		var offspring:Array=[]
		for i in range(n):
			var ia:int=selection_parent_index(cumulative,rng.randf()*total)
			var ib:int=selection_parent_index(cumulative,rng.randf()*total)
			contributions[ia]+=1
			contributions[ib]+=1
			observed_sum+=float(current[ia][trait_key])+float(current[ib][trait_key])
			offspring.append(inherit(current[ia],current[ib],{},rng,true,0.0))
		var opening:Dictionary=distribution(current)
		var closing:Dictionary=distribution(offspring)
		var mean:float=float(opening.traits[trait_key].mean)
		var draws:int=0
		var represented:int=0
		for count in contributions:
			draws+=count
			represented+=int(count>0)
		history.append({"generation":generation+1,"opening":opening,"offspring":closing,"eligibleParents":n,"parentDraws":draws,"representedParents":represented,"expectedSelectionDifferential":expected_sum/total-mean,"realizedSelectionDifferential":observed_sum/float(2*n)-mean,"response":float(closing.traits[trait_key].mean)-mean})
		current=offspring
	return history

static func selection_parent_index(cumulative:PackedFloat64Array,draw:float) -> int:
	# Binary search, with a final endpoint guard for randf()==1.
	var low:int=0
	var high:int=cumulative.size()-1
	while low<high:
		var middle:int=low+((high-low)>>1)
		if draw<cumulative[middle]:
			high=middle
		else:
			low=middle+1
	return low

static func matched_selection_control(founders:Array,generations:int,seed:int,trait_key:String,pressure:float) -> Dictionary:
	if not KEYS.has(trait_key) or not is_finite(pressure) or absf(pressure)>0.9 or founders.size()<2 or founders.size()>256 or generations<1 or generations>32:
		return {"accepted":false,"reason":"bounds"}
	for genome in founders:
		if not valid_genome(genome):
			return {"accepted":false,"reason":"invalid_genome"}
	var neutral:Array=selection_trial_arm(founders,generations,seed,trait_key,0.0)
	var selected:Array=selection_trial_arm(founders,generations,seed,trait_key,pressure)
	var differences:Array=[]
	for i in range(generations):
		differences.append(float(selected[i].offspring.traits[trait_key].mean)-float(neutral[i].offspring.traits[trait_key].mean))
	return {"accepted":true,"version":VERSION,"evidence":EVIDENCE,"scope":"detached_matched_game_reproductive_selection","trait":trait_key,"pressure":pressure,"populationSize":founders.size(),"generations":generations,"neutral":neutral,"selected":selected,"meanDifferences":differences,"mutationEnabled":false,"migrationEnabled":false,"mortalityEnabled":false,"modelInterventionMeasured":true,"causalEcologicalSelectionMeasured":false,"effectivePopulationSizeMeasured":false}
