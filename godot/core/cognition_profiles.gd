extends RefCounted
## Cognition is a decision aid, not an additional physiology/social owner.
## All strengths/cadences are gameplay approximations, not intelligence rankings.
const Sense=preload("res://core/micro_perception.gd")
const VERSION:int=1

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
		cooperation=true
		social_learning=true
	elif mobile and group=="cephalopod":
		tier="independent"
	elif mobile and group=="baleen":
		tier="social"
		social_learning=true
	elif mobile and group=="shark":
		tier="experience"
	if group in ["jelly","coral","anemone","worm","bivalve","macroalgae","seagrass","phyto"]:
		tier="response_only"
		exploration=false
		cooperation=false
		social_learning=false
	# The generic orca resource does not identify an ecotype. Do not
	# invent resident/transient taxonomy or infer it from location.
	return {"version":VERSION,"speciesId":sid,"classification":group,"tier":tier,"cooperation":cooperation,"socialLearning":social_learning,"exploration":exploration,"populationModel":"unspecified" if sid=="orca" else "not_configured","evidence":"game_approximation","sensorySources":sensory.get("sourceIds",[]).duplicate(),"maxRecords":8 if tier!="response_only" else 0}
