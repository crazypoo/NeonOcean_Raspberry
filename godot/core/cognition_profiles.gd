extends RefCounted
## Cognition is a decision aid, not an additional physiology/social owner.
## All strengths/cadences are gameplay approximations, not intelligence rankings.
const Sense=preload("res://core/micro_perception.gd")
const VERSION:int=1
# Reviewed qualitative references, not numerical tuning sources.
const SOURCES:Dictionary={
	"orca":{"url":"https://www.fisheries.noaa.gov/species/killer-whale/science","scope":"Orcinus orca populations","claim":"population-dependent learned hunting tactics and diet"},
	"dolphin":{"url":"https://pmc.ncbi.nlm.nih.gov/articles/PMC1157020/","scope":"Shark Bay bottlenose dolphin population","claim":"socially transmitted foraging technique"},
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
	# The generic orca resource does not identify an ecotype. Do not
	# invent resident/transient taxonomy or infer it from location.
	return {"version":VERSION,"speciesId":sid,"classification":group,"tier":tier,"cooperation":cooperation,"socialLearning":social_learning,"exploration":exploration,"objectInspection":mobile and sid in ["octopus","common_octopus"],"peerPlay":mobile and sid=="dolphin","parentDemonstration":mobile and sid in ["orca","dolphin"],"populationModel":"unspecified" if sid=="orca" else "not_configured","evidence":"game_approximation","sensorySources":sensory.get("sourceIds",[]).duplicate(),"cognitionSources":cognition_sources(sid,group,str(spec.get("shape",""))),"maxRecords":8 if tier!="response_only" else 0}
