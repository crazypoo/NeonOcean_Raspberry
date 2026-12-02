"""Read-only ADAPTATION evidence for the existing isolated lifecycle soak.

Never author genomes, alter save files, or grant OTA / hardware certification.
"""
import math
from services import adaptation_contract, evolution_contract

def require(ok,message):
    if not ok:
        raise ValueError("adaptation soak: "+message)

def finite(value):
    return type(value) in (float,int) and math.isfinite(value)

def inspect(previous,current):
    data=current["data"]
    world,life=data["world"],data["life"]
    require(life["mode"]=="natural","natural mode required")
    require(data["ecology"].get("environment_enabled") is True,"environment disabled")
    require(isinstance(data.get("adaptation"),dict),"missing adaptation envelope")
    adaptation_contract.validate(data["adaptation"],world)
    evolution_contract.validate(world,life)
    lineage=life["lineage"]
    for c in world["creatures"]:
        require("genomeF64" in c and c["uuid"] in lineage and "genomeF64" in lineage[c["uuid"]],"missing exact resident/lineage genome")
        require(evolution_contract.valid_genome(evolution_contract.exact_genome(c,"genome")),"invalid exact resident genome")
    for row in life["broods"]:
        require("geneticsVersion" in row and "genome_aF64" in row and "genome_bF64" in row,"missing exact brood source")
    gate=data["balance"].get("sixPoolGate")
    require(isinstance(gate,dict) and gate.get("passed") is True,"six-pool gate failed or missing")
    require(gate.get("mode")=="parallel_calibration","unexpected conservation gate mode")
    # Recheck the persisted numeric receipts, not just the boolean.
    for key in ("opening","input","output","current","residual","tolerance","bodyTolerance","poolTolerance","poolMaxResidual"):
        require(finite(gate.get(key)),"invalid six-pool field "+key)
    require(min(gate["tolerance"],gate["bodyTolerance"],gate["poolTolerance"])>0,"invalid conservation tolerance")
    require(abs(gate["residual"])<=gate["tolerance"],"six-pool residual")
    calculated=gate["current"]-(gate["opening"]+gate["input"]-gate["output"])
    require(abs(calculated-gate["residual"])<=max(1e-8,abs(calculated)*1e-8),"six-pool receipt mismatch")
    require(gate["poolMaxResidual"]>=0 and gate["poolMaxResidual"]<=gate["poolTolerance"],"pool maximum residual")
    for key in ("bodyResidual","transferMismatch","unclassifiedGrowth","unclassifiedShrinkage","unclassifiedDeath"):
        require(finite(gate.get(key)) and abs(gate[key])<=min(gate["bodyTolerance"],gate["tolerance"]),"body accounting "+key)
    checks=gate.get("poolChecks")
    require(isinstance(checks,dict) and set(checks)=={"digest","gut","mineral","stock","detritus","five"},"missing component pools")
    for key,row in checks.items():
        require(isinstance(row,dict) and finite(row.get("residual")) and finite(row.get("tolerance")) and row["tolerance"]>0 and abs(row["residual"])<=min(row["tolerance"],gate["tolerance"]),"component conservation "+key)
    if previous is not None:
        old=previous["data"]["life"]
        for key in ("births","deaths","mutations"):
            require(finite(life.get(key)) and life[key]>=old[key],"counter regressed "+key)
        # Surviving retained lineage includes deceased individuals. Compare
        # exact immutable sources; archives may legitimately remove old rows.
        for uid in old["lineage"].keys() & lineage.keys():
            a,b=old["lineage"][uid],lineage[uid]
            if "genomeF64" in a:
                require("genomeF64" in b and evolution_contract.exact_genome(a,"genome")==evolution_contract.exact_genome(b,"genome"),"retained genome changed "+uid)
    generations={}
    for row in lineage.values():
        gen=row.get("generation")
        if evolution_contract.generation(gen):
            generations[str(int(gen))]=generations.get(str(int(gen)),0)+1
    return {"adaptationRows":len(data["adaptation"]["rows"]),"retainedGenerations":generations,
            "exactResidentGenomes":len(world["creatures"]),"pendingBroods":len(life["broods"]),
            "sixPoolResidual":gate["residual"],"sixPoolTolerance":gate["tolerance"],
            "sixPoolPassed":True,"scope":"persisted_snapshot_acceptance_not_empirical_or_physical_certification"}


def multigeneration_receipt(initial,final):
    """Strict end gate for an explicitly requested multigeneration soak.

    A successful short runtime smoke or a nonempty lineage is insufficient.
    This proves retained events in this run, not a complete uncensored
    lifetime, independently calibrated selection or physical certification.
    """
    old=initial["data"]["life"];new=final["data"]["life"]
    births=new["births"]-old["births"];deaths=new["deaths"]-old["deaths"]
    require(type(births) in (int,float) and births>=2 and deaths>=1,"multigeneration birth/death evidence absent")
    lineage=new["lineage"]
    witnessed=[]
    for uid,row in lineage.items():
        if uid in old["lineage"] or not evolution_contract.generation(row.get("generation"),2):
            continue
        parents=row.get("parents",[])
        if not isinstance(parents,list) or not 1<=len(parents)<=2:
            continue
        if any(p not in lineage for p in parents):
            continue
        if any(p not in old["lineage"] and evolution_contract.generation(lineage[p].get("generation"),1)
               and lineage[p].get("species_id")==row.get("species_id") and lineage[p].get("born_at") is not None
               for p in parents) and row.get("born_at") is not None:
            witnessed.append(uid)
    require(bool(witnessed),"no retained second-generation birth with newly born parent")
    return {"birthDelta":births,"deathDelta":deaths,"newMultigenerationDescendants":len(witnessed),
            "passed":True,"scope":"retained_actual_run_events"}
