"""Bounded, target-owner-authoritative shelter contest and arrival lease."""
from copy import deepcopy
import math
from . import shared_boundary_encounter as boundary

SPECIES=frozenset(("octopus","common_octopus","giant_pacific_octopus","clownfish","crab","hermit_crab","seahorse","japanese_spider_crab","american_lobster","caribbean_spiny_lobster"))
LEASE_SECONDS=60.0

def valid_site_id(value):
    return isinstance(value,str) and 1<=len(value)<=128 and all(c.isalnum() or c in "_-" for c in value)

def number(v,lo,hi):
    return type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi

def strength(row,home):
    # Bounded adult gameplay score; not native size-factor equivalence.
    scale=row["spec"].get("scale")
    bold=row.get("genome",{}).get("boldness")
    aggression=row.get("personality",{}).get("aggression")
    if not all(number(v,lo,hi) for v,lo,hi in ((scale,0.01,3),(bold,0,1),(aggression,0,1),(row.get("health"),0,100),(row.get("energy"),0,100))):
        raise ValueError("territory strength bounds")
    return float(scale)*20+float(row["health"])*0.24+float(row["energy"])*0.24+float(bold)*16+float(aggression)*6+(9 if home else 0)

def ready(data,row):
    t=data["territory"];uid=row["uuid"]
    return (data["ecology"].get("territory_enabled") is True and row["spec"]["id"] in SPECIES
            and row.get("action") in ("cruise","idle","territory")
            and number(row.get("health"),55,100) and number(row.get("energy"),35,100)
            and not row.get("environment_risk") and not row.get("sharedRendezvous")
            and uid not in t.get("retreats",{}) and float(t.get("cooldowns",{}).get(uid,0))<=t["clock"]
            and not any(uid in (x.get("owner"),x.get("challenger")) for x in t.get("contests",{}).values()))

def actor_ready(data,row):
    return (ready(data,row) and number(row.get("energy"),55,100)
            and number(row.get("genome",{}).get("boldness"),0.18,1)
            and number(row.get("personality",{}).get("territoriality"),0.5,1)
            and not any(row["uuid"] in (s.get("owner"),s.get("source")) for s in data["territory"]["sites"]))

def defender_site(data,row):
    if not ready(data,row): return None
    matches=[]
    for site in data["territory"]["sites"]:
        if (site.get("owner")!=row["uuid"] or not valid_site_id(site.get("id"))
                or site.get("kind") not in boundary.PREFERRED.get(row["spec"]["shape"],())
                or site.get("remoteLease") or site["id"] in data["territory"].get("contests",{})): continue
        p=boundary.point(row["pos"]);center=boundary.point(site["pos"]);radius=site.get("radius")
        if number(radius,20,180) and math.dist(p,center)<=radius and min(center[0],1280-center[0])<=radius:
            matches.append(site)
    return matches[0] if len(matches)==1 else None

def resolve(data,row,d,b,now):
    site=defender_site(data,row)
    if site is None or site["id"]!=b["territorySite"]: return data,"miss"
    center=boundary.point(site["pos"]);radius=site["radius"]
    if (center[0] if b["source"]<b["target"] else 1280-center[0])>radius: return data,"miss"
    if d["territoryStrength"]<=strength(row,True): return data,"miss"
    after=deepcopy(data);after.pop("commitJournal",None)
    t=after["territory"];clock=float(t["clock"])
    out=next(s for s in t["sites"] if s["id"]==site["id"])
    out["owner"]="";out["away_since"]=-1.0
    out["remoteLease"]={"version":2,"request":b["id"],"device":b["source"],"subject":b["actor"],
                        "sourceScope":b["sourceScope"],"targetScope":b["targetScope"],"defender":b["victim"],
                        "species":b["actorSpecies"],"until":clock+LEASE_SECONDS,
                        "expiresAt":now+LEASE_SECONDS}
    defender=next(c for c in after["world"]["creatures"] if c["uuid"]==row["uuid"])
    defender["energy"]=max(0.0,float(defender["energy"])-8.0)
    defender["stress"]=min(100.0,float(defender["stress"])+8.0)
    x=min(1268.0,center[0]+radius+120.0) if b["source"]<b["target"] else max(12.0,center[0]-radius-120.0)
    t["retreats"][row["uuid"]]={"pos":{"$vec2":[x,boundary.point(row["pos"])[1]]},"until":clock+8.0}
    t["cooldowns"][row["uuid"]]=clock+25.0
    t["clashes"]=int(t.get("clashes",0))+1
    after["world"].get("lifeSummaries",{}).pop(row["uuid"],None)
    return after,"hit"

def leases(data):
    return {s["id"]:s["remoteLease"] for s in data["territory"]["sites"] if s.get("remoteLease")}

def validate_change(current,after,event):
    before=leases(current)
    for id,lease in leases(after).items():
        if before.get(id)==lease: continue
        if not event or event.get("kind")!="contact_result":
            raise ValueError("territory lease requires signed result")
        b=event["attempt"]["body"]["offer"]["body"]
        if b.get("purpose")!="territory" or b.get("territorySite")!=id or b["id"]!=lease.get("request"):
            raise ValueError("territory lease result binding")


def reservation(data,actor,side,*,now=None):
    """An existing paid contest grants a bounded arrival opportunity,
    never ownership of a foreign resident or permission to duplicate it."""
    import time
    from . import shared_contract as wire
    stamp=time.time() if now is None else now
    if (data["life"]["mode"]!="natural" or data["balance"]["boundaryMode"]!="open"
            or data["ecology"].get("environment_enabled") is not True or data["ecology"].get("territory_enabled") is not True
            or side not in ("left","right")): return None
    t=data["territory"]
    found=[]
    for site in t["sites"]:
        lease=site.get("remoteLease",{})
        if not isinstance(lease,dict) or lease.get("version")!=2 or site.get("owner") or site["id"] in t.get("contests",{}): continue
        if lease.get("subject")!=actor["uuid"] or lease.get("species")!=actor["spec"]["id"]: continue
        if not all(wire.hex64(lease.get(k)) for k in ("request","device","sourceScope","targetScope")): continue
        if not number(lease.get("expiresAt"),stamp,stamp+LEASE_SECONDS) or lease["expiresAt"]<=stamp or not number(lease.get("until"),t["clock"],t["clock"]+LEASE_SECONDS) or lease["until"]<=t["clock"]: continue
        if site["kind"] not in boundary.PREFERRED.get(actor["spec"]["shape"],()): continue
        x,y=boundary.point(site["pos"])
        radius=site["radius"]
        if not number(radius,20,180) or (x if side=="left" else 1280-x)>radius: continue
        ax,ay=boundary.point(actor["pos"])
        if math.hypot(ax-x,ay-y)>boundary.EDGE: continue
        found.append((site,lease))
    return found[0] if len(found)==1 else None

def claim_candidate(data,actor,side,now=None):
    row=reservation(data,actor,side,now=now)
    if row is None: return None
    site,lease=row
    return {"kind":"territory","target":lease["defender"],"actorSpecies":lease["species"],
            "targetSpecies":lease["species"],"site":site["id"],"claimRequest":lease["request"]}

def offer_binding(data,offer,source_scope=None):
    value=offer.get("interaction",{})
    if "claimRequest" not in value: return True
    site=next((s for s in data["territory"]["sites"] if s["id"]==value["site"]),{})
    lease=site.get("remoteLease",{})
    return (lease.get("version")==2 and not site.get("owner")
            and (lease.get("request"),lease.get("device"),lease.get("targetScope"),lease.get("subject"),lease.get("defender"),lease.get("species"))==
                (value["claimRequest"],offer["source"],offer["targetScope"],offer["subject"],value["target"],value["actorSpecies"])
            and (source_scope is None or lease.get("sourceScope")==source_scope))

def arrival_claim(data,offer,source_scope):
    # Recompute from committed target state in credit and migration
    # validation. Wall expiry is independently checked by native claim.
    value=offer.get("interaction",{})
    if "claimRequest" not in value or not offer_binding(data,offer,source_scope): return None
    site=next(s for s in data["territory"]["sites"] if s["id"]==value["site"])
    lease=site["remoteLease"]
    return {"version":1,"request":lease["request"],"site":site["id"],
            "transfer":offer["id"],"source":offer["source"],"sourceScope":source_scope,
            "targetScope":offer["targetScope"],"expiresAt":lease["expiresAt"]}

def validate_claims(current,after,event):
    before={c["uuid"]:c for c in current["world"]["creatures"]}
    for c in after["world"]["creatures"]:
        marker=c.get("sharedTerritoryClaim")
        previous=before.get(c["uuid"],{}).get("sharedTerritoryClaim")
        if marker is None or marker==previous: continue
        if not event or event["kind"]!="import" or event["subject"]!=c["uuid"]:
            raise ValueError("territory arrival claim requires exact import")
        body=event["capsule"]["body"]
        expected=arrival_claim(current,body["offer"]["body"],body["sourceScope"])
        if expected is None or marker!=expected:
            raise ValueError("territory arrival claim binding")
