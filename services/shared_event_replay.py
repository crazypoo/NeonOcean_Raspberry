"""Bounded durable observation replay; never an ecological transaction.

The local observation worker is the only writer. Private atomic snapshots
retain stable sequences across worker restarts within one activation and
policy revision. An explicit observation_gap distinguishes missing samples
from real join/leave observations. No push delivery or remote authority.
"""
import hashlib
import math
import os
import secrets
import stat
import time
from pathlib import Path
from . import shared_events as events, shared_control as control
from . import shared_transaction as tx, shared_settlement as settlement
from . import shared_identity as keys, shared_auto
from .shared_independent_release import atomic_private
from .worlds import Worlds

OP="shared_event_replay_v1"
KEEP=128
PAGE=16
LIMIT=128*1024
MAX_SEQUENCE=2**53-1
KINDS=events.KINDS|{"observation_gap"}

def policy_digest(policy):
    return hashlib.sha256(tx.canonical(policy)).hexdigest()

def integer(v,lo,hi):
    return type(v) is int and lo<=v<=hi

def hexstr(v,n):
    return isinstance(v,str) and len(v)==n and all(c in "0123456789abcdef" for c in v)

def path_for(master):
    return Path(master)/".shared-observation-history"/"events.json"

def validate(value):
    fields={"version","scope","controlRevision","policyDigest","stream","sequence","events"}
    if not isinstance(value,dict) or set(value)!=fields or not integer(value["version"],1,1):
        raise ValueError("shared replay schema")
    scope=value["scope"]
    if not isinstance(scope,dict) or set(scope)!={"worldId","worldEpoch"} or not isinstance(scope["worldId"],str) or not integer(scope["worldEpoch"],0,2147483646):
        raise ValueError("shared replay scope")
    if not integer(value["controlRevision"],0,2147483646) or not hexstr(value["policyDigest"],64) or not hexstr(value["stream"],32) or not integer(value["sequence"],0,MAX_SEQUENCE):
        raise ValueError("shared replay identity")
    rows=value["events"]
    if not isinstance(rows,list) or len(rows)!=min(KEEP,value["sequence"]):
        raise ValueError("shared replay retention")
    for i,row in enumerate(rows,value["sequence"]-len(rows)+1):
        if not isinstance(row,dict) or set(row)!={"id","sequence","kind","before","after","sampledAt"} or row["sequence"]!=i or type(row["sequence"]) is not int or row["id"]!=events.event_id(value["stream"],i) or row["kind"] not in KINDS:
            raise ValueError("shared replay event")
        stamp=row["sampledAt"]
        if type(stamp) not in (int,float) or not math.isfinite(stamp) or stamp<=0:
            raise ValueError("shared replay timestamp")
        bound=1 if row["kind"] in ("layout_changed","observation_gap") else 4
        if not all(integer(row[k],0,bound) for k in ("before","after")) or (row["kind"]=="observation_gap" and (row["before"],row["after"])!=(0,1)):
            raise ValueError("shared replay values")
    return value

def read(master):
    path=path_for(master)
    st=path.parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
        raise ValueError("shared replay directory")
    return validate(settlement.private_read(path,limit=LIMIT))

def binding(scope,revision,policy):
    return {"scope":dict(scope),"controlRevision":revision,"policyDigest":policy_digest(policy)}

class Replay:
    def __init__(self,master):
        self.master=Path(master)
        self.value=None
        self.previous=None
        self.gap=False

    def suspend(self):
        if self.value is not None: self.gap=True
        self.previous=None

    def sample(self,scope,revision,policy,status,now=None):
        if scope is None or status.get("available") is not True:
            self.suspend()
            return
        now=time.time() if now is None else now
        expected=binding(scope,revision,policy)
        if self.value is None:
            try: self.value=read(self.master)
            except FileNotFoundError: pass
            if self.value is not None: self.gap=True
        opening=self.value
        changed=opening is None or any(opening[k]!=v for k,v in expected.items())
        value={"version":1,**expected,"stream":secrets.token_hex(16),"sequence":0,"events":[]} if changed else {**opening,"events":list(opening["events"])}
        current=(status["members"],tuple(sorted(r["region"] for r in status["regions"])),status.get("displayLayout"))
        def append(kind,before,after):
            seq=value["sequence"]+1
            value["sequence"]=seq
            value["events"].append({"sequence":seq,"id":events.event_id(value["stream"],seq),"kind":kind,
                                    "before":before,"after":after,"sampledAt":now})
        if not changed and self.gap:
            append("observation_gap",0,1)
        elif not changed and self.previous is not None:
            old=self.previous
            if old[0]!=current[0]: append("members_changed",old[0],current[0])
            if old[1]!=current[1]: append("regions_changed",len(old[1]),len(current[1]))
            if old[2]!=current[2]: append("layout_changed",int(old[2] is not None),int(current[2] is not None))
        value["events"]=value["events"][-KEEP:]
        if value!=opening:
            validate(value)
            raw=tx.canonical(value)
            if len(raw)>LIMIT: raise ValueError("shared replay file budget")
            path=path_for(self.master)
            keys.private_dir(path.parent)
            # Single supervisor worker; do not overwrite an unexpected
            # replacement or silently resurrect a previous stream.
            try: retained=read(self.master)
            except FileNotFoundError: retained=None
            if retained!=opening: raise ValueError("shared replay concurrent replacement")
            atomic_private(path,raw)
        self.value=value
        self.previous=current
        self.gap=False

def page(value,after=None):
    validate(value)
    oldest=value["sequence"]-len(value["events"])+1
    if after is None:
        start=oldest-1;reset=False;truncated=oldest>1
    else:
        if not isinstance(after,dict) or set(after)!={"stream","sequence"} or not hexstr(after["stream"],32) or not integer(after["sequence"],0,MAX_SEQUENCE):
            raise ValueError("shared replay cursor")
        reset=after["stream"]!=value["stream"]
        if not reset and after["sequence"]>value["sequence"]:
            raise ValueError("shared replay future cursor")
        start=oldest-1 if reset else max(oldest-1,after["sequence"])
        truncated=oldest>1 and (reset or after["sequence"]<oldest-1)
    rows=[row for row in value["events"] if row["sequence"]>start][:PAGE]
    last=rows[-1]["sequence"] if rows else start
    return {"stream":value["stream"],"events":rows,"cursor":{"stream":value["stream"],"sequence":last},
            "head":value["sequence"],"reset":reset,"truncated":truncated,"more":last<value["sequence"]}

def command(master,cmd,scope,owner,env=os.environ):
    base={"op","worldId","worldEpoch"}
    if not isinstance(owner,str) or not owner or not isinstance(cmd,dict) or set(cmd) not in (base,base|{"after"}) or cmd["op"]!=OP or any(type(cmd.get(k)) is not type(v) or cmd[k]!=v for k,v in scope.items()):
        raise ValueError("shared replay owner request")
    result={"version":1,**scope,"ecologyWrites":False}
    try:
        if not control.configured(env): raise ValueError("shared replay unavailable")
        worlds=Worlds(master);opening=control.read(master)
        policy,_,_=shared_auto.read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))
        if opening["paused"] or not policy["enabled"] or worlds.transitioning() or worlds.context()!=scope:
            raise ValueError("shared replay activation")
        value=read(master)
        if any(value[k]!=v for k,v in binding(scope,opening["revision"],policy).items()):
            raise ValueError("shared replay authority")
        output=page(value,cmd.get("after"))
        if worlds.transitioning() or worlds.context()!=scope or not control.revision_allowed(master,opening) or shared_auto.read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))[0]!=policy:
            raise ValueError("shared replay authority changed")
        return {**result,"available":True,**output}
    except (OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError):
        return {**result,"available":False}
