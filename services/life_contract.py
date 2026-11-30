"""Optional life metadata shared by legacy and current snapshot validation."""
import math

def numeric(value,lo=None,hi=None):
    return type(value) in (int,float) and (lo is None or value>=lo) and (hi is None or value<=hi) and math.isfinite(value)

HEALTH_CAUSES=frozenset(("heat","cold","salinity","hypoxia","water_quality","starvation","disease","predation","combat","air_deprivation","stress","acclimation","acidification","age"))
def validate_life_extensions(row):
    if not isinstance(row,dict): raise ValueError("life record")
    if "health_history" in row:
        h=row["health_history"]
        if not isinstance(h,dict) or set(h)!={"damage","burden","recovery","last"} or not isinstance(h["last"],str) or h["last"] not in HEALTH_CAUSES|{""} or not numeric(h["recovery"],0,1e9):
            raise ValueError("health history")
        for key,limit in (("damage",1e9),("burden",100)):
            values=h[key]
            if not isinstance(values,dict) or not set(values)<=HEALTH_CAUSES or any(not numeric(v,0,limit) for v in values.values()):
                raise ValueError("health causes")
    if "companion_name" in row:
        name=row["companion_name"]
        if not isinstance(name,str) or len(name)>32 or name!=name.strip() or any(ord(ch)<32 or 127<=ord(ch)<=159 for ch in name):
            raise ValueError("companion name")
    for key in ("favorite","environment_risk","air_risk"):
        if key in row and type(row[key]) is not bool: raise ValueError("life flag")
    for key in ("companion_seconds","reproductive_ready_at","age_at_death","age_at_removal"):
        if key in row and not numeric(row[key],0,1e15): raise ValueError("life time")



STOCK_KEYS=frozenset(("phyto","zoo","krill","seaweed","forage","benthos"))
def validate_life_summary(row):
    """Derived wire metadata. Missing additions are valid for older saves."""
    if not isinstance(row,dict): raise ValueError("life summary")
    if row.get("stage") not in ("juvenile","subadult","adult","elder"):
        raise ValueError("summary stage")
    scale=row.get("ageScale")
    if not numeric(scale,1,365) or int(scale)!=scale or not numeric(row.get("reproductionScale"),1,30) or row["reproductionScale"]!=min(30,scale):
        raise ValueError("summary clocks")
    low,high=row.get("remainingLow"),row.get("remainingHigh")
    if not numeric(low,0,1e15) or not numeric(high,low,1e15):
        raise ValueError("summary lifetime")
    for key,allowed in (
        ("referenceKind",("representative","species_model")),
        ("dietStage",("standard","juvenile_mixed")),
        ("ageEvidence",("source_context","game_approximation")),
        ("dietEvidence",("stage_proxy","adult_proxy","standard")),
        ("temperatureEvidence",("game_approximation",))):
        if key in ("referenceKind","dietStage") or key in row:
            if row.get(key) not in allowed: raise ValueError("summary "+key)
    if "stageFoodStocks" in row:
        values=row["stageFoodStocks"]
        if not isinstance(values,list) or len(values)>6 or any(not isinstance(v,str) or v not in STOCK_KEYS for v in values) or len(set(values))!=len(values):
            raise ValueError("summary stock keys")
    if "stageHuntAllowed" in row and type(row["stageHuntAllowed"]) is not bool:
        raise ValueError("summary hunting flag")

    if "milkDependent" in row:
        if type(row["milkDependent"]) is not bool:
            raise ValueError("summary milk flag")
        if row["milkDependent"] and (row["stage"] not in ("juvenile","subadult") or row.get("stageHuntAllowed") is not False or row.get("stageFoodStocks")!=[]):
            raise ValueError("summary milk dependency")

    if "nursingFraction" in row:
        fraction=row["nursingFraction"]
        if not numeric(fraction,0,1) or type(row.get("milkDependent")) is not bool or row["milkDependent"]!=(fraction==1) or (fraction>0 and row["stage"] not in ("juvenile","subadult")):
            raise ValueError("summary nursing fraction")
