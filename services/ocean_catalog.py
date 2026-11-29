"""Read-only versioned ocean catalog; no world creation or location inference."""
import json
import math
import re
from pathlib import Path
from copy import deepcopy
from functools import lru_cache

DATA_ROOT = Path(__file__).resolve().parents[1] / "godot" / "data"
MAX_BYTES = 128 * 1024
OCEANS = {"pacific", "atlantic", "indian", "arctic", "southern"}
LOCALES = {"en", "zh-Hans", "zh-Hant"}
HABITATS = {"reef", "kelp", "deep", "shelf", "seagrass", "ice", "pelagic"}
ROLES = {"producer", "grazer", "forage", "predator", "filter_feeder", "scavenger"}
def require(condition, label):
    if not condition:
        raise ValueError("ocean catalog: " + label)

def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", value) is not None

def number(value, minimum, maximum):
    return type(value) in (int, float) and math.isfinite(value) and minimum <= value <= maximum

def interval(value, minimum, maximum):
    return isinstance(value, list) and len(value) == 2 and all(number(v, minimum, maximum) for v in value) and value[0] <= value[1]

def names(value):
    return isinstance(value, dict) and set(value) == LOCALES and all(isinstance(v, str) and 0 < len(v) <= 100 for v in value.values())

def refs(value, sources):
    return isinstance(value, list) and bool(value) and all(isinstance(v, str) and v in sources for v in value) and len(set(value)) == len(value)

def keyed(rows):
    require(isinstance(rows, list) and all(isinstance(v, dict) and valid_id(v.get("id")) for v in rows), "row IDs")
    out = {row["id"]: row for row in rows}
    require(len(out) == len(rows), "duplicate IDs")
    return out

def validate(data, bundled_ids):
    require(isinstance(data, dict) and data.get("schemaVersion") == 1 and data.get("catalogVersion") == 1, "version")
    require(data.get("geometryStatus") == "reference_only_no_polygons", "geometry status")
    sources = data["sources"]
    require(isinstance(sources, dict) and all(valid_id(k) and isinstance(v, str) and v.startswith("https://") for k,v in sources.items()), "sources")
    oceans, biomes = keyed(data["oceans"]), keyed(data["biomes"])
    require(set(oceans) == OCEANS and len(biomes) == 15, "five basins, fifteen habitats")
    species, candidates, virtual = data["species"], data["candidates"], data["virtualNodes"]
    require(set(species) == set(bundled_ids), "bundled species mismatch")
    require(not (set(species) & set(candidates) or set(virtual) & (set(species) | set(candidates))), "node collision")
    require(set(virtual) == {"marine_snow", "detritus", "microbial_decomposers", "nutrients", "sunlight"}, "virtual nodes")
    for group in (species,candidates):
        for key,row in group.items():
            require(valid_id(key) and row.get("id") == key and row.get("role") in ROLES and refs(row.get("sourceIds"),sources), "species " + key)
            require(row.get("scientificName") is None or isinstance(row.get("scientificName"),str), "taxon")
    for row in candidates.values():
        require(row.get("status") == "planned", "planned asset status")
    policy_version = data.get("reproductionPolicyVersion")
    require(policy_version is None or (type(policy_version) is int and policy_version == 1), "reproduction policy version")
    for row in species.values():
        require(row.get("identity") in {"species","genus_group","functional_group","representative"}, "identity")
        if policy_version is not None:
            p = row.get("reproduction")
            require(isinstance(p,dict) and set(p)=={"kind","habitat","simulationOffspring","singleEpisode","protandry","availability"}, "reproduction fields")
            require(p["kind"] in ("egg","live","bud","male_brood") and p["habitat"] in ("water","shore","ice","freshwater","deep","unknown"), "reproduction strategy")
            counts=p["simulationOffspring"]
            require(isinstance(counts,list) and len(counts)==2 and all(type(n) is int and 1<=n<=5 for n in counts) and counts[0]<=counts[1], "reproduction offspring")
            require(type(p["singleEpisode"]) is bool and type(p["protandry"]) is bool and p["availability"]==("conditional" if p["habitat"]=="water" else "blocked_missing_habitat_or_evidence"), "reproduction availability")
    for key,o in oceans.items():
        require(names(o.get("names")) and o.get("defaultBiome") in biomes and biomes[o["defaultBiome"]]["oceanId"] == key, "ocean default")
        require(sum(b["oceanId"] == key for b in biomes.values()) == 3, "ocean biome count")
        require(refs(o.get("featuredSpecies"),{**species,**candidates}), "featured species")
    for key,b in biomes.items():
        require(b.get("oceanId") in oceans and names(b.get("names")) and b.get("habitat") in HABITATS and refs(b.get("sourceIds"),sources), "biome " + key)
        require(b.get("activation") == "catalog_only", "unsafe activation")
        runtime=b.get("runtime")
        if runtime is not None:
            require(isinstance(runtime,dict) and runtime.get("revision")==1 and type(runtime.get("ready")) is bool and type(runtime.get("surfaceAccess")) is bool and runtime.get("model")=="provisional_game_environment", "runtime profile")
            require(runtime["surfaceAccess"]==(b["depthMeters"][0]==0) and runtime.get("daySeconds")==86400 and runtime.get("yearSeconds")==31557600 and number(runtime.get("seasonAmplitude"),0,1) and number(runtime.get("marineSnow"),0,1), "runtime environment")
            require((runtime["ready"] and runtime.get("blockedReason") is None and b["seedCapacity"]>0) or (not runtime["ready"] and isinstance(runtime.get("blockedReason"),str)), "runtime readiness")
        require(interval(b.get("depthMeters"),0,11000), "depth")
        env = b["environment"]
        require(interval(env.get("temperatureC"),-2,40) and interval(env.get("salinityPSU"),0,45) and number(env.get("light"),0,1) and number(env.get("seaIceFraction"),0,1), "environment")
        seed, visitors, planned = b["seedPopulation"], b["visitorSpecies"], b["plannedSpecies"]
        require(isinstance(seed,dict) and all(k in species and type(v) is int and 1 <= v <= 20 for k,v in seed.items()), "seed")
        require(sum(seed.values()) == b["seedCapacity"] and b["seedCapacity"] <= 80, "seed capacity")
        require(isinstance(visitors,list) and all(v in species for v in visitors) and len(set(visitors)) == len(visitors) and not set(visitors)&set(seed), "visitors")
        require(isinstance(planned,list) and (not planned or refs(planned,candidates)), "planned species")
        available=b.get("availableSpecies",[])
        require(isinstance(available,list) and (not available or refs(available,species)) and not set(available)&(set(seed)|set(visitors)), "available regional species")
        nodes = set(seed) | set(visitors) | set(planned) | set(available) | set(virtual)
        paths = b["foodPaths"]
        require(isinstance(paths,list) and len(paths) >= 2, "food paths")
        for p in paths:
            chain = p["nodes"]
            require(isinstance(chain,list) and 2 <= len(chain) <= 8 and len(set(chain)) == len(chain) and all(n in nodes for n in chain) and p.get("status") == "illustrative" and p.get("relation") == "resource_to_consumer", "food path")
        cycle = b["materialCycle"]
        require(cycle.get("nodes") == ["detritus","microbial_decomposers","nutrients"] and set(cycle.get("organicInputs",[])) == {"feces","carcasses","uneaten_food"}, "nutrient cycle")
        require(cycle.get("externalEnergy") == ("marine_snow" if b["habitat"] == "deep" else "sunlight"), "energy input")
        require(b.get("resourcePack") == b["oceanId"]+"_pack" and {"world_bootstrap","region_specific_food_web","species_habitat_review"} <= set(b["requirements"]), "requirements")
        if b["habitat"] == "deep":
            require(env["light"] <= 0.05 and not any(species[s]["role"] == "producer" for s in seed) and {"depth_layers","marine_snow_flux"} <= set(b["requirements"]), "deep habitat")
        if b["oceanId"] in {"arctic","southern"}:
            require("polar_temperature_profiles" in b["requirements"], "polar temperature")
        require(not ("clownfish" in seed and b["oceanId"] not in {"pacific","indian"}), "clownfish range")
        require(not ("blue_whale" in nodes and b["oceanId"] == "arctic"), "blue whale range")
    return data

@lru_cache(maxsize=1)
def _load():
    path = DATA_ROOT / "ocean_catalog_v1.json"
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("ocean catalog size")
    data = json.loads(path.read_text(encoding="utf-8"))
    bundled = json.loads((DATA_ROOT / "species.json").read_text(encoding="utf-8"))
    return validate(data, {row["id"] for row in bundled})

def query(command):
    data = _load()
    op = command.get("op")
    common = {"catalogVersion":data["catalogVersion"],"schemaVersion":data["schemaVersion"]}
    if op == "ocean_catalog" and set(command) == {"op"}:
        return deepcopy(dict(common, oceans=data["oceans"], geometryStatus=data["geometryStatus"]))
    if op == "ocean_biomes" and set(command) == {"op","oceanId"}:
        ocean = command["oceanId"]
        require(isinstance(ocean,str) and ocean in OCEANS,"ocean id")
        fields = ("id","oceanId","names","habitat","activation","seedCapacity","requirements")
        return deepcopy(dict(common, oceanId=ocean, biomes=[dict({k:b[k] for k in fields},runtime=b.get("runtime")) for b in data["biomes"] if b["oceanId"] == ocean]))
    if op == "ocean_biome" and set(command) == {"op","biomeId"}:
        key = command["biomeId"]
        require(valid_id(key),"biome id")
        b = next((b for b in data["biomes"] if b["id"] == key),None)
        require(b is not None,"unknown biome")
        used = set(b["seedPopulation"]) | set(b["visitorSpecies"]) | set(b.get("availableSpecies",[]))
        planned = set(b["plannedSpecies"])
        source_keys = set(b["sourceIds"])
        for s in used: source_keys.update(data["species"][s]["sourceIds"])
        for s in planned: source_keys.update(data["candidates"][s]["sourceIds"])
        return deepcopy(dict(common,biome=b,species={s:data["species"][s] for s in sorted(used)},candidates={s:data["candidates"][s] for s in sorted(planned)},virtualNodes=data["virtualNodes"],sources={s:data["sources"][s] for s in sorted(source_keys)}))
    raise ValueError("invalid ocean catalog command")
