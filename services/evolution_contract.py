"""Optional exact game-genome wire validation, aligned with Godot EvolutionModel.

Validation is read-only: never rewrite saved decimal projections or create an
alternative genome owner. Legacy rows without an exact projection are allowed.
"""
import math
from .cognition_contract import f64

BOUNDS={"hue":(-0.45,0.45),"size":(0.65,1.4),"speed":(0.7,1.3),"boldness":(0.0,1.0)}
VERSION=1

def bounded_number(value,lo,hi):
    return type(value) in (int,float) and lo<=value<=hi and math.isfinite(value)

def valid_genome(genome):
    return (isinstance(genome,dict) and set(genome)==set(BOUNDS)|{"mutated"}
            and type(genome["mutated"]) is bool
            and all(bounded_number(genome[k],*bounds) for k,bounds in BOUNDS.items()))

def exact_genome(row,key):
    """Return an exact detached projection when present, or the legacy value."""
    if not isinstance(row,dict):
        raise ValueError("genome row")
    genome=row.get(key)
    field=key+"F64"
    if field not in row:
        return genome
    wire=row[field]
    if not valid_genome(genome) or not isinstance(wire,dict) or set(wire)!=set(BOUNDS):
        raise ValueError("genome binary64 fields")
    decoded={"mutated":genome["mutated"]}
    for trait,bounds in BOUNDS.items():
        try:
            value=f64(wire[trait])
        except ValueError as exc:
            raise ValueError("genome binary64 encoding") from exc
        if not bounded_number(value,*bounds) or abs(value-genome[trait])>1e-12:
            raise ValueError("genome binary64 projection")
        decoded[trait]=value
    return decoded

def generation(value,lo=0,hi=1000000):
    return bounded_number(value,lo,hi) and value==int(value)

def validate(world,life):
    lineage=life["lineage"]
    exact_lineage={uid:exact_genome(row,"genome") for uid,row in lineage.items()}
    for row in world["creatures"]:
        resident=exact_genome(row,"genome")
        uid=row.get("uuid")
        record=lineage.get(uid) if isinstance(uid,str) else None
        if "genomeF64" in row or (isinstance(record,dict) and "genomeF64" in record):
            registered=exact_lineage.get(uid) if isinstance(uid,str) else None
            spec=row.get("spec")
            if (not valid_genome(resident) or not valid_genome(registered)
                    or resident!=registered or not isinstance(spec,dict)
                    or not isinstance(record,dict) or record.get("species_id")!=spec.get("id")):
                raise ValueError("resident lineage genome mismatch")
    for brood in life["broods"]:
        a=exact_genome(brood,"genome_a")
        b=exact_genome(brood,"genome_b")
        # Old unversioned gestations remain valid under their existing rules.
        if "geneticsVersion" not in brood:
            continue
        version=brood["geneticsVersion"]
        parents=brood.get("parents")
        spec=brood.get("spec")
        gen=brood.get("generation")
        if (not generation(version,VERSION,VERSION) or not isinstance(parents,list)
                or not 1<=len(parents)<=2 or not all(isinstance(p,str) and p for p in parents)
                or len(set(parents))!=len(parents) or not isinstance(spec,dict)
                or not isinstance(spec.get("id"),str) or not generation(gen,1)
                or not valid_genome(a) or not valid_genome(b)):
            raise ValueError("brood genetics contract")
        maximum=-1
        for i,uid in enumerate(parents):
            row=lineage.get(uid)
            parent=exact_lineage.get(uid)
            if (not isinstance(row,dict) or row.get("species_id")!=spec["id"]
                    or not generation(row.get("generation"),0,gen-1)
                    or not valid_genome(parent) or parent!=(a if i==0 else b)):
                raise ValueError("brood genetic parent source")
            maximum=max(maximum,int(row["generation"]))
        if gen!=maximum+1 or (len(parents)==1 and a!=b):
            raise ValueError("brood genetic generation")
