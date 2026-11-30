"""Bounded read-only species food web V1; no live kill or population claims."""
import json
from functools import lru_cache
from . import ocean_catalog as oc

KINDS=("predation","grazing","filter","mutualism","cleaning","competition","defense","cooperation","scavenging","decomposition")
VIRTUAL={"detritus","microbial_decomposers","nutrients","sunlight","marine_snow"}
EXTENDED_KINDS=KINDS+("parasitism","habitat")
EXTENDED_VIRTUAL=VIRTUAL|{"fish_ectoparasites","reef_shelter","vegetation_shelter","anemone_shelter"}

@lru_cache(maxsize=1)
def load():
    path=oc.DATA_ROOT/"food_web_v1.json"
    if path.stat().st_size>256*1024: raise ValueError("food web size")
    data=json.loads(path.read_text(encoding="utf-8"))
    catalog=oc._load()
    ids=set(catalog["species"])
    if data.get("schemaVersion")!=1 or data.get("revision")!=1 or set(data["diet"])!=ids or set(data["feedingKind"])!=ids:
        raise ValueError("food web schema")
    for sid,prey in data["diet"].items():
        if not isinstance(prey,list) or len(set(prey))!=len(prey) or sid in prey or not set(prey)<=ids:
            raise ValueError("food web prey")
        if data["feedingKind"][sid] not in ("producer","predation","filter","grazing","detritus","unsupported"):
            raise ValueError("food web feeding kind")
        if data["feedingKind"][sid] in ("producer","unsupported") and prey:
            raise ValueError("food web producer")
    regions={b["id"]:set(b["seedPopulation"])|set(b["visitorSpecies"])|set(b.get("availableSpecies",[])) for b in catalog["biomes"]}
    if set(data["regions"])!=set(regions) or any(set(data["regions"][k])!=v or len(data["regions"][k])!=len(v) for k,v in regions.items()):
        raise ValueError("food web region")
    for k in ("mutualism","cleaning","competition"):
        pairs=data[k]
        if not isinstance(pairs,list) or any(not isinstance(p,list) or len(p)!=2 or p[0]==p[1] or not set(p)<=ids for p in pairs):
            raise ValueError("food web interaction")
        if len({tuple(sorted(p)) for p in pairs})!=len(pairs):
            raise ValueError("food web duplicate pair")
    for sid,targets in data["defense"].items():
        if sid not in ids or not set(targets)<=ids or sid in targets:
            raise ValueError("food web defense")
    if data.get("model")!="curated_gameplay_approximation" or not isinstance(data.get("unsupported"),list) or not all(oc.valid_id(x) for x in data["unsupported"]):
        raise ValueError("food web model")
    if not set(data["cooperative"])<=ids or not set(data["scavengers"])<=ids:
        raise ValueError("food web species")
    ext=data.get("extensions")
    if not isinstance(ext,dict) or ext.get("revision")!=1 or ext.get("parasiteNode")!="fish_ectoparasites" or not set(ext.get("parasiteHosts",[]))<=ids or len(set(ext["parasiteHosts"]))!=len(ext["parasiteHosts"]):
        raise ValueError("parasite extension")
    if not isinstance(ext.get("habitatProviders"),dict) or not set(ext["habitatProviders"])<=ids or not set(ext["habitatProviders"].values())<={"cave","weed","anemone"}:
        raise ValueError("habitat extension")
    if not isinstance(ext.get("unsupported"),list) or not all(oc.valid_id(x) for x in ext["unsupported"]):
        raise ValueError("extension unsupported")
    return data

def query(cmd):
    if set(cmd)!={"op","biomeId","offset","limit"} or cmd["op"] not in ("food_web","food_web_extended"):
        raise ValueError("food web request")
    d=load()
    biome,offset,limit=cmd["biomeId"],cmd["offset"],cmd["limit"]
    if not isinstance(biome,str) or (biome!="legacy" and biome not in d["regions"]) or type(offset) is not int or not 0<=offset<=10000 or type(limit) is not int or not 1<=limit<=20:
        raise ValueError("food web page")
    members=set(d["diet"] if biome=="legacy" else d["regions"][biome])
    rows=[]
    def add(source,target,kind):
        rows.append({"source":source,"target":target,"kind":kind})
    for predator in sorted(members):
        for prey in sorted(set(d["diet"][predator])&members):
            kind="grazing" if d["feedingKind"][prey]=="producer" else "filter" if d["feedingKind"][predator]=="filter" else "predation"
            add(prey,predator,kind)
    for key,kind in (("mutualism","mutualism"),("cleaning","cleaning"),("competition","competition")):
        for a,b in d[key]:
            if a in members and b in members: add(a,b,kind)
    for a,targets in d["defense"].items():
        for b in targets:
            if a in members and b in members: add(a,b,"defense")
    for a in d["cooperative"]:
        if a in members: add(a,a,"cooperation")
    for a in sorted(set(d["scavengers"])&members): add("detritus",a,"scavenging")
    add("detritus","microbial_decomposers","decomposition")
    add("microbial_decomposers","nutrients","decomposition")
    extended=cmd["op"]=="food_web_extended"
    if extended:
        ext=d["extensions"]
        for host in sorted(set(ext["parasiteHosts"])&members): add(ext["parasiteNode"],host,"parasitism")
        for provider,site in ext["habitatProviders"].items():
            if provider in members: add(provider,{"cave":"reef_shelter","weed":"vegetation_shelter","anemone":"anemone_shelter"}[site],"habitat")
    kinds=EXTENDED_KINDS if extended else KINDS
    rows.sort(key=lambda row:(kinds.index(row["kind"]),row["target"],row["source"]))
    return {"schemaVersion":1,"revision":2 if extended else d["revision"],"biomeId":biome,"total":len(rows),"offset":offset,"items":rows[offset:offset+limit],"model":d["model"],"unsupported":d["extensions"]["unsupported"] if extended else d["unsupported"]}

@lru_cache(maxsize=1)
def graph_blob():
    """Fingerprint exactly the canonical resource used by the offline client."""
    import hashlib
    raw=(oc.DATA_ROOT/"food_web_v1.json").read_bytes()
    return hashlib.sha1(b"blob "+str(len(raw)).encode("ascii")+b"\0"+raw).hexdigest()

def individual_scope(data, species):
    """Same committed snapshot as individual; presence is not a live encounter.
    Include visitors/introduced built-ins actually present, not every biome candidate.
    Legacy snapshots without the explicit food-web revision stay unscoped.
    """
    if data.get("foodWebRevision") != 1:
        return None
    d=load()
    if data.get("foodWebRevision") != d["revision"] or species not in d["diet"]:
        return None
    biome=data.get("bootstrap",{}).get("config",{}).get("biomeId","legacy")
    if biome!="legacy" and biome not in d["regions"]:
        return None
    residents=sorted({c["spec"]["id"] for c in data["world"]["creatures"] if c["spec"]["id"] in d["diet"]})
    if species not in residents or len(residents)>100:
        return None
    return {"schemaVersion":1,"revision":d["revision"],"sourceBlob":graph_blob(),
            "biomeId":biome,"speciesIds":residents}


def current_query(cmd,data,common):
    """Snapshot-scoped potential graph, not evidence of an actual encounter.

    Capture events denote recorded attempts/contacts, not confirmed consumption.
    Historical events with missing lineage or unsupported graph edges stay out.
    """
    if set(cmd) not in ({"op","offset","limit"},{"op","offset","limit","snapshotId","worldId","worldEpoch"}):
        raise ValueError("current food web request")
    offset,limit=cmd["offset"],cmd["limit"]
    if type(offset) is not int or not 0<=offset<=10000 or type(limit) is not int or not 1<=limit<=20:
        raise ValueError("current food web page")
    world_id,epoch=common.get("worldId","legacy"),common.get("worldEpoch",0)
    if offset>0 and "snapshotId" not in cmd:
        raise ValueError("current food web requires snapshot for pagination")
    if "snapshotId" in cmd and (type(cmd["snapshotId"]) is not int or type(cmd["worldEpoch"]) is not int or not isinstance(cmd["worldId"],str)):
        raise ValueError("snapshot stamp")
    if "snapshotId" in cmd and (cmd["snapshotId"],cmd["worldId"],cmd["worldEpoch"])!=(common["snapshotId"],world_id,epoch):
        return {"available":False,"error":"snapshot_changed"}
    d=load()
    if data.get("foodWebRevision")!=d["revision"]:
        return {"available":False,"error":"graph_unavailable"}
    world=data["world"]
    biome=data.get("bootstrap",{}).get("config",{}).get("biomeId","legacy")
    policy=world.get("habitat_policy","strict")
    if policy not in ("strict","free","fantasy"):
        raise ValueError("habitat policy")
    members={c["spec"]["id"] for c in world["creatures"] if c.get("health",0)>0}
    allowed=set(d["diet"]) if biome=="legacy" or policy!="strict" else set(d["regions"][biome])
    if biome!="legacy":
        profile=oc.query({"op":"ocean_biome","biomeId":biome})["biome"]
        if not profile["runtime"]["surfaceAccess"]:
            allowed-={c["spec"]["id"] for c in world["creatures"] if c["spec"].get("shape") in ("orca","whale","dolphin","seal","turtle","humpback","pilot","sperm","phyto","seaweed")}
    specs={c["spec"]["id"]:c["spec"] for c in world["creatures"] if c.get("health",0)>0}
    runtime=world.get("currentTrophicCandidates")
    rows={}
    def add(prey,pred,kind,observed=0):
        key=(prey,pred,kind)
        resident=prey in members and pred in members
        # This is a candidate relation, not a promise of stage/health/size eligibility.
        candidate=resident and (prey in runtime.get(pred,[]) if isinstance(runtime,dict) else prey in allowed and pred in allowed)
        if resident or observed:
            rows[key]={"source":prey,"target":pred,"kind":kind,"coResident":resident,
                       "policyCandidate":candidate,"observedContacts":observed}
    def kind(prey,pred):
        def role(sid):
            return d["feedingKind"].get(sid,specs.get(sid,{}).get("trophic",{}).get("role","custom"))
        return "grazing" if role(prey)=="producer" else "filter" if role(pred)=="filter" else "predation"
    for predator in sorted(members):
        prey_ids=d["diet"].get(predator,specs[predator].get("trophic",{}).get("prey",[]))
        for prey in sorted(set(prey_ids)&members):
            add(prey,predator,kind(prey,predator))
    lineage=data["life"]["lineage"]
    for event in data["life"]["events"]:
        if event.get("type")!="creature.eco.capture":
            continue
        p=lineage.get(event.get("uuid"),{}).get("species_id")
        q=lineage.get(event.get("target"),{}).get("species_id")
        if p not in d["diet"] or q not in d["diet"][p]:
            continue
        k=(q,p,kind(q,p))
        add(*k,observed=rows.get(k,{}).get("observedContacts",0)+1)
    ordered=[rows[k] for k in sorted(rows)]
    return {"available":True,"schemaVersion":1,"revision":3,"graphRevision":d["revision"],
            "sourceBlob":graph_blob(),"worldId":world_id,"worldEpoch":epoch,
            "snapshotId":common["snapshotId"],"policy":policy,"biomeId":biome,
            "speciesIds":sorted(members),"total":len(ordered),"offset":offset,
            "items":ordered[offset:offset+limit],"model":"snapshot_policy_candidates"}
