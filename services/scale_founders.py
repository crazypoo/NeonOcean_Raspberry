"""Conservative catalog-relative founder planning, not a real ocean capacity model."""
import json
from pathlib import Path
from .capacity_contract import RELEASE_RESIDENTS, SUGGESTED_INITIAL, PROXY_STOCKS, NATIVE_EXPLORATION_MAX, PROFILE_LIMITS, profile_population

POLICY=json.loads((Path(__file__).resolve().parents[1]/"godot/data/scale_founder_policy.json").read_text())
assert POLICY["releaseLimit"]==RELEASE_RESIDENTS and POLICY["recommendedInitial"]==SUGGESTED_INITIAL
RESERVE=POLICY["birthReserve"]
def runtime_limit_for_capacity(requested_capacity):
    return PROFILE_LIMITS.get(requested_capacity,RELEASE_RESIDENTS)

def active_profile():
    """Return the explicit launch profile used when bootstrap omits one."""
    return profile_population()

def plan(seed,requested,requested_capacity=RELEASE_RESIDENTS):
    if type(requested) is not int or not 1<=requested<=NATIVE_EXPLORATION_MAX:
        raise ValueError("initialCount")
    if type(requested_capacity) is not int or not 1<=requested_capacity<=NATIVE_EXPLORATION_MAX:
        raise ValueError("worldCapacity")
    baseline=sum(seed.values())
    runtime_limit=runtime_limit_for_capacity(requested_capacity)
    max_initial=runtime_limit-RESERVE
    feasible=min(max_initial,sum(min(POLICY["maxPerSpecies"],2*v) if k in POLICY["expandable"] else v for k,v in seed.items()))
    counts=dict(seed)
    reason=None
    if requested_capacity not in PROFILE_LIMITS or (requested_capacity == RELEASE_RESIDENTS and requested > RELEASE_RESIDENTS):
        reason="capacity_not_certified"
    elif requested>max_initial:
        reason="birth_reserve_required"
    elif requested<baseline:
        reason="below_habitat_baseline"
    else:
        # Pick lowest scaled ratio, exact integer cross multiplication and
        # stable species-ID tie break. Never increase a non-approved species.
        while sum(counts.values())<requested:
            candidates=[k for k in sorted(seed) if k in POLICY["expandable"] and counts[k]<min(POLICY["maxPerSpecies"],2*seed[k])]
            if not candidates:
                reason="resource_budget_insufficient"
                break
            selected=candidates[0]
            for k in candidates[1:]:
                if counts[k]*seed[selected]<counts[selected]*seed[k]:
                    selected=k
            counts[selected]+=1
    ready=reason is None
    if not ready:
        counts={}
    proxy=sum(v for k,v in counts.items() if k in PROXY_STOCKS)
    return {"version":1,"requestedInitial":requested,"recommendedInitial":SUGGESTED_INITIAL,"runtimeLimit":runtime_limit,"requestedCapacity":requested_capacity,"birthReserve":RESERVE,"maxInitial":max_initial,"maxFeasibleInitial":feasible,"baselineCount":baseline,"plannedSlots":sum(counts.values()),"individualCount":sum(counts.values())-proxy,"proxyCount":proxy,"ready":ready,"blockedReason":reason,"resourceModel":"catalog_relative_v1","population":counts}

def preview_fields(b):
    p=b.get("scalePlan")
    return {"scalePlan":{k:v for k,v in p.items() if k!="population"}} if p is not None else {}

def allowed(b):
    return b.get("scalePlan",{}).get("ready",True)
