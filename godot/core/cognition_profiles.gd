extends RefCounted
## Cognition is a decision aid, not an additional physiology/social owner.
## All strengths/cadences are gameplay approximations, not intelligence rankings.
const Sense=preload("res://core/micro_perception.gd")
const VERSION:int=1
const ORCA_MODELS:Array[String]=["north_pacific_resident","north_pacific_transient","north_pacific_offshore"]
const ORCA_FIELD:String="orca_population_model"
# Reviewed qualitative references, not numerical tuning sources.
const SOURCES:Dictionary={
	"orca":{"url":"https://www.fisheries.noaa.gov/species/killer-whale/science","scope":"Orcinus orca populations","claim":"population-dependent learned hunting tactics and diet","ecotypeSource":"https://www.fisheries.noaa.gov/species/killer-whale"},
	"dolphin":{"url":"https://pmc.ncbi.nlm.nih.gov/articles/PMC1157020/","scope":"Shark Bay bottlenose dolphin population","claim":"maternal transmission of sponge-tool foraging","followup":"https://pmc.ncbi.nlm.nih.gov/articles/PMC6685002/"},
	"dolphin_cooperation":{"url":"https://pubmed.ncbi.nlm.nih.gov/15695203/","scope":"Cedar Key Tursiops truncatus feeding groups","claim":"driver and barrier role specialization"},
	"sperm_whale_culture":{"url":"https://pmc.ncbi.nlm.nih.gov/articles/PMC10776220/","scope":"Physeter macrocephalus cultural clans review","claim":"socially learned vocal traditions; not evidence of simulated food demonstration"},
	"humpback":{"url":"https://pubmed.ncbi.nlm.nih.gov/23620054/","scope":"one Megaptera novaeangliae population","claim":"social spread of lobtail feeding over years"},
	"dolphin_play":{"url":"https://pubmed.ncbi.nlm.nih.gov/33890533/","scope":"two captive Tursiops truncatus calves","claim":"solitary and social locomotor, object and bubble play observed; not proof for all dolphins"},
	"octopus":{"url":"https://pubmed.ncbi.nlm.nih.gov/16893255/","scope":"Octopus vulgaris experiments","claim":"exploration and play-like object interaction after habituation"},
	"shark":{"url":"https://pmc.ncbi.nlm.nih.gov/articles/PMC9877065/","scope":"chondrichthyan cognition review","claim":"learning and spatial cognition reported in studied taxa"},
	"fish":{"url":"https://pubmed.ncbi.nlm.nih.gov/33595750/","scope":"fish cognition review","claim":"learning and spatial and social cognition in studied fish"}
}

static func cognition_sources(sid:String,group:String,shape:String) -> Array[String]:
	var result:Array[String]=[]
	if sid=="orca":
		result.append("orca")
	elif group=="toothed" and (shape=="dolphin" or sid=="pilot_whale"):
		result.append("dolphin")
		if sid in ["dolphin","pacific_white_sided_dolphin","indian_ocean_bottlenose","indian_ocean_humpback_dolphin"]:
			result.append("dolphin_cooperation")
	elif sid=="sperm_whale":
		result.append("sperm_whale_culture")
	elif group=="baleen":
		result.append("humpback")
	elif group=="cephalopod" and shape=="octopus":
		result.append("octopus")
	elif group=="shark" or sid in ["whale_shark","reef_manta_ray","oceanic_manta"]:
		result.append("shark")
	elif group in ["bony_fish","antarctic_fish","seahorse","clown"]:
		result.append("fish")
	if sid=="dolphin":
		result.append("dolphin_play")
	return result

# Context of each source for this particular catalogue resource. A
# same-species source still applies only to its studied population and
# behavior, not the entire species or the numerical game coefficients.
# Generic display names are not verified taxonomic identities.
static func source_scopes(sid:String,ids:Array[String]) -> Dictionary:
	var scopes:Dictionary={}
	for source_id in ids:
		var applicability:String="taxonomic_analogy"
		if source_id in ["fish","shark"]:
			applicability="taxonomic_review_context"
		elif (sid=="orca" and source_id=="orca") or (sid=="humpback_whale" and source_id=="humpback") or (sid=="sperm_whale" and source_id=="sperm_whale_culture"):
			applicability="same_species_limited_context"
		# Dolphin, octopus, common_octopus and Indian Ocean bottlenose
		# catalogue identities are generic/unresolved. Never upgrade their
		# research analogy to a verified species match based on display name.
		scopes[source_id]=applicability
	return scopes

# Evidence inspection is deliberately separate from the hot-path profile
# so auditing provenance creates no per-frame additional work.
static func evidence_for_spec(spec:Dictionary) -> Dictionary:
	var profile:Dictionary=for_spec(spec)
	var ids:Array[String]=cognition_sources(str(profile.speciesId),str(profile.classification),str(spec.get("shape","")))
	var scopes:Dictionary=source_scopes(str(profile.speciesId),ids)
	return {"speciesId":profile.speciesId,"classification":profile.classification,"sourceScopes":scopes,"reviewStatus":"no_specific_source" if ids.is_empty() else "qualitative_context_reviewed","modelEvidence":"game_approximation","numericCalibration":"not_empirical","independentReview":false}

# Explicit development comparison policy, not a biological identity.
# Never derive an ecotype from a selected ocean, biome, shape or genome.
# A release-default world remains unspecified; the environment override
# applies only to the diagnostic process and is not a persisted identity.
static func orca_population_model(spec:Dictionary) -> String:
	if spec.get("id","")!="orca":
		return "not_configured"
	var selected:String=OS.get_environment("NEONOCEAN_ORCA_ECOTYPE")
	return selected if selected in ORCA_MODELS else "unspecified"

# A saved individual label takes precedence over the process-only comparison.
# Absence is the legacy unspecified model, never inferred from geography.
static func valid_resident_population(c:Dictionary) -> bool:
	if not c.has(ORCA_FIELD):
		return true
	var value:Variant=c[ORCA_FIELD]
	return c.get("spec",{}).get("id","")=="orca" and value is String and (value=="unspecified" or value in ORCA_MODELS)

static func resident_population_model(c:Dictionary) -> String:
	if c.get("spec",{}).get("id","")!="orca":
		return "not_configured"
	if c.has(ORCA_FIELD):
		return str(c[ORCA_FIELD]) if valid_resident_population(c) else "unspecified"
	return orca_population_model(c.spec)

# Explicitly configured founders only. Descendants may use a consensus
# of present, explicitly labeled parents in this game model; this is a
# scenario label, not genetic inheritance or evidence of teaching.
static func initial_population_model(spec:Dictionary,parents:Array,creatures:Array,founder_model:String) -> String:
	if spec.get("id","")!="orca":
		return "not_configured"
	if parents.is_empty():
		return founder_model if founder_model in ORCA_MODELS else "unspecified"
	var known:Dictionary={}
	for c in creatures:
		if parents.has(c.get("uuid","")) and valid_resident_population(c) and c.get("spec",{}).get("id","")=="orca":
			known[c.uuid]=c.get(ORCA_FIELD,"unspecified")
	var consensus:String=""
	for uid in parents:
		var model:String=str(known.get(uid,"unspecified"))
		if model not in ORCA_MODELS or (not consensus.is_empty() and model!=consensus):
			return "unspecified"
		consensus=model
	return consensus if not consensus.is_empty() else "unspecified"

# Conservative scenario policy: do not combine two explicitly different
# known population strategies into one advanced hunt. Unspecified animals
# keep legacy behavior. This is a game constraint, not a biological law.
static func compatible_population_team(a:Dictionary,b:Dictionary) -> bool:
	var left:String=resident_population_model(a)
	var right:String=resident_population_model(b)
	return left not in ORCA_MODELS or right not in ORCA_MODELS or left==right

# Qualitative prey preference proxy; coefficients are gameplay parameters.
# The canonical food web, habitat and capture owners remain authoritative.
static func orca_preference_factor(model:String,prey:Dictionary) -> float:
	var group:String=str(Sense.profile(prey).classification)
	var fish:bool=group in ["bony_fish","antarctic_fish","seahorse","clown"]
	var marine_mammal:bool=group in ["pinniped","polar_seal","toothed","baleen","other_mammal"]
	if model=="north_pacific_resident":
		return 0.7 if fish else 1.4
	if model=="north_pacific_transient":
		return 0.7 if marine_mammal else (1.0 if group=="cephalopod" else 1.4)
	if model=="north_pacific_offshore":
		return 0.65 if group=="shark" else (0.85 if fish else 1.4)
	return 1.0

static func for_spec(spec:Dictionary) -> Dictionary:
	var sensory:Dictionary=Sense.profile(spec)
	var group:String=str(sensory.get("classification","unreviewed_custom"))
	var sid:String=str(spec.get("id",""))
	var mobile:bool=sensory.get("targetObservationPolicy","")=="bounded_game_proxy"
	var tier:String="lightweight" if mobile else "response_only"
	var cooperation:bool=false
	var exploration:bool=mobile
	var social_learning:bool=false
	if mobile and group=="toothed":
		tier="advanced"
		# Explicit simulator capability only; echolocation alone is not
		# evidence of cooperative hunting or teaching in every odontocete.
		cooperation=sid in ["orca","dolphin","pacific_white_sided_dolphin","indian_ocean_bottlenose","indian_ocean_humpback_dolphin"]
		social_learning=sid in ["orca","dolphin","pacific_white_sided_dolphin","indian_ocean_bottlenose","indian_ocean_humpback_dolphin","sperm_whale","pilot_whale"]
	elif mobile and group=="cephalopod" and str(spec.get("shape",""))=="octopus":
		tier="independent"
	elif mobile and group=="baleen":
		tier="social"
		social_learning=sid=="humpback_whale"
	elif mobile and (group=="shark" or sid in ["whale_shark","reef_manta_ray","oceanic_manta"]):
		tier="experience"
	if group in ["jelly","coral","anemone","worm","bivalve","macroalgae","seagrass","phyto"]:
		tier="response_only"
		exploration=false
		cooperation=false
		social_learning=false
	# Generic orca remains unspecified outside an explicit diagnostic policy.
	return {"version":VERSION,"speciesId":sid,"classification":group,"tier":tier,"cooperation":cooperation,"socialLearning":social_learning,"exploration":exploration,"objectInspection":mobile and sid in ["octopus","common_octopus"],"peerPlay":mobile and sid=="dolphin","parentDemonstration":mobile and sid in ["orca","dolphin"],"populationModel":orca_population_model(spec),"evidence":"game_approximation","sensorySources":sensory.get("sourceIds",[]).duplicate(),"cognitionSources":cognition_sources(sid,group,str(spec.get("shape",""))),"maxRecords":8 if tier!="response_only" else 0}
