"""Versioned deterministic spatial layout. No new ecological state."""
import math
LAYOUT={"version":1,"originX":-640,"originY":0,"cellWidth":320,"cellHeight":240,"columns":8,"rows":3}

def valid_layout(value):
    return isinstance(value,dict) and value.keys()==LAYOUT.keys() and all(
        type(value[k]) in (int,float) and value[k]==v for k,v in LAYOUT.items())

def cell(x,y):
    if type(x) not in (int,float) or type(y) not in (int,float) or not math.isfinite(x) or not math.isfinite(y):
        raise ValueError("region position")
    col=math.floor(max(0,min(7,(x+640)/320)))
    row=math.floor(max(0,min(2,y/240)))
    return row*8+col

def membership(rows):
    result={}
    for item in rows:
        uid=item["uuid"]
        if not isinstance(uid,str) or not uid or uid in result:
            raise ValueError("region identity")
        result[uid]=cell(*item["pos"]["$vec2"])
    return result
