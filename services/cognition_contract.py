"""Bounded cognition save envelope validation; renderer remains the semantic owner."""
import math
import re
import struct

MAX_TICK=9007199254740990
TECHNIQUES=frozenset(f"orca_{prey}_{role}" for prey in ("fish","mammal","shark") for role in ("attack","drive","intercept"))
KINDS=frozenset(("visit","food","danger","team","observed")) | TECHNIQUES
ORCA_MODELS=frozenset(("unspecified","north_pacific_resident","north_pacific_transient","north_pacific_offshore"))
HEX=re.compile(r"[0-9a-f]{16}\Z")
TICK=re.compile(r"(?:0|[1-9][0-9]{0,15})\Z")

def number(value,lo,hi):
    return type(value) in (int,float) and lo<=value<=hi and math.isfinite(value)

def f64(value):
    if not isinstance(value,str) or HEX.fullmatch(value) is None:
        raise ValueError("cognition binary64 encoding")
    result=struct.unpack("<d",bytes.fromhex(value))[0]
    if not math.isfinite(result):
        raise ValueError("cognition nonfinite number")
    return result

def validate(section,world,ecology):
    # Optional durable scenario label lives with the resident, not the
    # process environment, genome, or geographical world configuration.
    for resident in world.get("creatures",[]):
        if isinstance(resident,dict) and "orca_population_model" in resident:
            model=resident["orca_population_model"]
            spec=resident.get("spec")
            if not isinstance(spec,dict) or spec.get("id")!="orca" or not isinstance(model,str) or model not in ORCA_MODELS:
                raise ValueError("invalid resident orca population model")
    if section is None:
        return
    if not isinstance(section,dict) or type(section.get("version")) not in (int,float) or section["version"] not in (1,2):
        raise ValueError("unsupported cognition schema")
    version=section["version"]
    if set(section)!=({"version","rows","clock"} if version==2 else {"version","rows"}):
        raise ValueError("cognition envelope")
    rows=section["rows"]
    if not isinstance(rows,dict) or len(rows)>1000:
        raise ValueError("cognition resident capacity")
    elapsed,eco_clock=world.get("elapsed",0),ecology.get("clock",0)
    if not number(elapsed,0,1e12) or not number(eco_clock,0,1e12):
        raise ValueError("cognition world clock")
    now=max(elapsed,eco_clock)
    if version==2:
        capture=f64(section["clock"])
        if not number(capture,0,1e12) or abs(capture-now)>max(1e-14,abs(now)*1e-14):
            raise ValueError("cognition capture clock")
        now=capture
    live={c["uuid"]:c for c in world["creatures"] if isinstance(c,dict) and isinstance(c.get("uuid"),str)}
    region_runtime=world.get("regionRuntime",{})
    max_tick=region_runtime.get("tick",0) if isinstance(region_runtime,dict) else None
    if not number(max_tick,0,MAX_TICK) or int(max_tick)!=max_tick:
        raise ValueError("cognition world tick")
    for uid,records in rows.items():
        if uid not in live or not isinstance(records,dict) or len(records)>8:
            raise ValueError("cognition resident or record capacity")
        for key,row in records.items():
            if not isinstance(row,dict) or set(row)!={"kind","region","at","tick","count","strength"}:
                raise ValueError("cognition record shape")
            kind,region,count=row["kind"],row["region"],row["count"]
            if not isinstance(kind,str) or kind not in KINDS or not number(region,0,23) or int(region)!=region or key!=f"{kind}:{int(region)}":
                raise ValueError("cognition record identity")
            if kind in TECHNIQUES and live[uid].get("spec",{}).get("id")!="orca":
                raise ValueError("cognition technique owner")
            if not number(count,1,255) or int(count)!=count:
                raise ValueError("cognition record count")
            at,strength,tick=row["at"],row["strength"],row["tick"]
            if version==2:
                at,strength=f64(at),f64(strength)
                if not isinstance(tick,str) or TICK.fullmatch(tick) is None:
                    raise ValueError("cognition tick encoding")
                tick=int(tick)
            if not number(tick,0,max_tick) or int(tick)!=tick or not number(at,0,now) or not number(strength,0,1):
                raise ValueError("cognition numeric bounds")

def detach_migrant_memory(source,destination,uid):
    """Discard only the emigrant's world-local experience on detached snapshots.

    Region IDs, decision ticks and ecology clocks are local to a world.
    Never import those receipts into another world or resurrect them on return.
    Durable resident population labels remain on the transferred resident.
    Validate both original owners before removing anything.
    """
    for data in (source,destination):
        validate(data.get("cognition"),data["world"],data["ecology"])
    section=source.get("cognition")
    if section is not None:
        section["rows"].pop(uid,None)
