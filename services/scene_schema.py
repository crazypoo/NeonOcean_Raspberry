"""Bounded, data-only scene schema."""
import math
import re
from copy import deepcopy
PRESETS=("mixed_ocean","classic","coral_reef","open_ocean","deep_ocean","polar_ocean","seabed")
CATEGORIES=("feeding","life","territory","eco","other")
KINDS=("cave","shell","weed","rock","coral","wreck","chest","anemone")
MAX_SCENE=16384
def check(ok,message):
    if not ok:
        raise ValueError(message)
def ident(v):
    return isinstance(v,str) and re.fullmatch(r"[a-z][a-z0-9_]{0,47}",v) is not None
def color(v):
    return isinstance(v,str) and re.fullmatch(r"#[0-9a-fA-F]{6}",v) is not None
def obj(v,keys):
    check(isinstance(v,dict) and set(v)==set(keys),"invalid fields")
def number(v,lo,hi,integer=False):
    check(type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi and (not integer or type(v) is int),"number out of range")
def validate_scene(s):
    obj(s,("schemaVersion","id","name","visual","environment","rules","population","decorations"))
    check(type(s["schemaVersion"]) is int and s["schemaVersion"]==1 and ident(s["id"]),"scene identity")
    check(isinstance(s["name"],str) and 1<=len(s["name"])<=80,"scene name")
    v=s["visual"]
    obj(v,("background","glow","brightness","bubbles","seaweed","scale","dayNight","expressions"))
    check(color(v["background"]),"background")
    for k,lo,hi in (("glow",0,2),("brightness",.2,1),("bubbles",0,64),("seaweed",0,32),("scale",0,2)):
        number(v[k],lo,hi,k in ("bubbles","seaweed","scale"))
    check(type(v["dayNight"]) is bool,"dayNight")
    cats=v["expressions"]
    check(isinstance(cats,list) and all(isinstance(x,str) and x in CATEGORIES for x in cats) and len(set(cats))==len(cats),"expressions")
    e=s["environment"]
    obj(e,("currentX","currentY","temperature","salinity","aeration","light"))
    for k,lo,hi in (("currentX",-35,35),("currentY",-20,20),("temperature",0,40),("salinity",0,45),("aeration",0,1),("light",0,1)):
        number(e[k],lo,hi)
    r=s["rules"]
    obj(r,("mode","breeding","genetics","predation","lethal","territory","symbiosis","environment"))
    check(r["mode"] in ("view","pet","natural") and all(type(v) is bool for k,v in r.items() if k!="mode"),"rules")
    p=s["population"]
    check(isinstance(p,dict) and len(p)<=64 and all(ident(k) for k in p),"population")
    for n in p.values():
        number(n,0,100,True)
    check(sum(p.values())<=100,"population cap")
    d=s["decorations"]
    check(isinstance(d,list) and len(d)<=32,"decorations")
    ids=set()
    for item in d:
        obj(item,("id","kind","x","y","scale","rotation","z","color","radius"))
        check(ident(item["id"]) and item["id"] not in ids and item["kind"] in KINDS and color(item["color"]),"decoration")
        ids.add(item["id"])
        for k,lo,hi in (("x",0,1),("y",0,1),("scale",.2,3),("rotation",-180,180),("z",-10,10),("radius",0,180)):
            number(item[k],lo,hi,k=="z")
        check((20<=item["radius"]<=180) if item["kind"] in ("cave","shell","weed","anemone") else item["radius"]==0,"shelter radius")
        check(not item["id"].startswith("anemone_"),"reserved dynamic site prefix")
    return deepcopy(s)
def patch_scene(scene,patch):
    check(isinstance(patch,dict) and set(patch)<={"name","visual","environment","rules","population","decorations"},"patch fields")
    s=deepcopy(scene)
    for k,v in patch.items():
        if k in ("visual","environment","rules"):
            check(isinstance(v,dict) and set(v)<=set(s[k]),"patch object")
            s[k].update(v)
        else:
            s[k]=v
    return validate_scene(s)
