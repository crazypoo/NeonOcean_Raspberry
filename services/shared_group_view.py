"""Signed read-only multi-owner school observations.

The same current topology term and reciprocal live edge evidence are
required before projecting a connected component. This is not a quorum
commit, migration permission, native steering command or capture credit.
"""
import time
from threading import Lock
from . import shared_v2_capsule as cap, shared_contract as wire
from . import shared_group as group, shared_contact as contact

DOMAIN="shared-group-view-v1"
MAX_ROWS=16
TTL=30.0
ROW_FIELDS={"subject","species","peer","peerOwner","peerScope","group","request","localRank","peerRank","expiresAt"}

def round_id(record):
    return {"digest":record["digest"],"term":record["term"],"membershipEpoch":record["membershipEpoch"],
            "members":sorted(record["generations"])}

def rows(store,snapshot,auth,pins,round_value,now):
    data=snapshot["data"];output=[]
    if not contact.compatible(data,"group"): return [],False
    for resident in sorted(data["world"]["creatures"],key=lambda c:c["uuid"]):
        if not resident.get("sharedGroupLinks"): continue
        try:
            c=contact.resident(data,resident["uuid"],resident["spec"]["id"])
            if not contact.school_ready(data,c): continue
            links=group.live_links(c,now)
        except (ValueError,KeyError,TypeError): continue
        for peer,edge in sorted(links.items()):
            if peer not in round_value["members"] or peer not in pins or "localRank" not in edge: continue
            # Reconstruct the exact edge from the locally committed receipt,
            # rather than treating arbitrary persisted hints as membership.
            event=contact.existing(store.db,"contact_ack",edge["request"])
            if event is None: event=contact.existing(store.db,"contact_result",edge["request"])
            if event is None: continue
            d,b,result,historical=contact.verify(event,auth)
            if b["purpose"]!="group" or result is None or result["outcome"]!="hit" or any(pins.get(p)!=v for p,v in historical.items()): continue
            source=event["kind"]=="contact_ack"
            if c["uuid"]!=b["actor" if source else "victim"]: continue
            expected={**group.membership(b,d,source),"localRank":d["sourceRank"] if source else b["targetRank"],
                      "peerRank":b["targetRank"] if source else d["sourceRank"]}
            if edge!=expected: continue
            p=contact.boundary.point(c["pos"])
            if not contact.edge(p,contact.seam(b["source"],b["target"]),source): continue
            item={k:edge[k] for k in ROW_FIELDS-{"subject"}}
            item["subject"]=c["uuid"]
            if len(output)>=MAX_ROWS: return output,True
            output.append(item)
    return output,False

def issue(store,snapshot,auth,key,pins,round_value,recipient,nonce,now):
    records,truncated=rows(store,snapshot,auth,pins,round_value,now)
    body={"version":1,"owner":auth["owner"],"scope":auth["scope"],"recipient":recipient,
          "nonce":nonce,"round":round_value,"head":snapshot["snapshotId"],"issuedAt":now,
          "truncated":truncated,"rows":records}
    return cap.signed(DOMAIN,body,key)

def read(proof,owner,recipient,nonce,pins,round_value,now):
    body=cap.verify(DOMAIN,proof,owner,pins)
    if (set(body)!={"version","owner","scope","recipient","nonce","round","head","issuedAt","truncated","rows"}
            or type(body["version"]) is not int or body["version"]!=1
            or (body["owner"],body["recipient"],body["nonce"],body["round"])!=(owner,recipient,nonce,round_value)
            or not wire.hex64(body["scope"]) or not wire.hex64(nonce) or owner not in round_value["members"]
            or type(body["head"]) is not int or not 1<=body["head"]<=2147483646
            or not contact.numeric(body["issuedAt"],now-TTL,now+2)
            or type(body["truncated"]) is not bool or not isinstance(body["rows"],list) or len(body["rows"])>MAX_ROWS):
        raise ValueError("shared group view binding")
    seen=set()
    for row in body["rows"]:
        if (not isinstance(row,dict) or set(row)!=ROW_FIELDS
                or not contact.uid(row["subject"]) or not contact.uid(row["peer"]) or row["subject"]==row["peer"]
                or row["species"] not in contact.SCHOOL_SPECIES or row["peerOwner"]==owner
                or row["peerOwner"] not in round_value["members"]
                or not all(wire.hex64(row[k]) for k in ("peerScope","group","request"))
                or not contact.numeric(row["localRank"],0,210) or not contact.numeric(row["peerRank"],0,210)
                or not contact.numeric(row["expiresAt"],body["issuedAt"],body["issuedAt"]+group.LEASE)):
            raise ValueError("shared group view row")
        key=(row["subject"],row["peerOwner"])
        if key in seen: raise ValueError("shared group view duplicate")
        seen.add(key)
        members=sorted([[owner,body["scope"],row["subject"]],[row["peerOwner"],row["peerScope"],row["peer"]]])
        if row["group"]!=cap.hash_value({"domain":"shared-school-pair-v1","species":row["species"],"members":members}):
            raise ValueError("shared group view edge identity")
    return body

def project(views,round_value,now):
    # Inputs are already signature checked. Expired and incomplete views
    # never create new edges. Requiring both endpoints also excludes an
    # unacknowledged offer or an old one-sided renewal.
    views={o:b for o,b in views.items() if o in round_value["members"] and b["round"]==round_value
           and now-TTL<=b["issuedAt"]<=now+2}
    complete=set(views)==set(round_value["members"]) and not any(b["truncated"] for b in views.values())
    index={}
    for owner,b in views.items():
        for row in b["rows"]:
            if row["expiresAt"]<=now: continue
            a=(owner,b["scope"],row["subject"]);z=(row["peerOwner"],row["peerScope"],row["peer"])
            index[(a,z)]=row
    graph={};ranks={};species={}
    for (a,z),row in sorted(index.items()):
        rev=index.get((z,a))
        if rev is None or any(row[k]!=rev[k] for k in ("group","request","species","expiresAt")) or (row["localRank"],row["peerRank"])!=(rev["peerRank"],rev["localRank"]): continue
        graph.setdefault(a,set()).add(z);graph.setdefault(z,set()).add(a)
        ranks[a]=max(ranks.get(a,0),row["localRank"]);ranks[z]=max(ranks.get(z,0),row["peerRank"])
        species[a]=row["species"];species[z]=row["species"]
    # A duplicated UUID or inconsistent species is ambiguous, not a member.
    conflicts={a for a in graph if sum(z[2]==a[2] for z in graph)>1}
    for a in conflicts:
        for z in graph[a]: graph[z].discard(a)
        del graph[a]
    components=[];visited=set()
    for seed in sorted(graph):
        if seed in visited or not graph[seed]: continue
        todo=[seed];nodes=set()
        while todo:
            node=todo.pop()
            if node in nodes: continue
            nodes.add(node);todo.extend(graph[node]-nodes)
        visited.update(nodes)
        if len({species[n] for n in nodes})!=1: continue
        members=sorted(nodes)
        leader=min(members,key=lambda n:(-ranks[n],n[2],n[0],n[1]))
        edge_ids=sorted({index[(a,z)]["request"] for a in nodes for z in graph[a] if z in nodes})
        components.append({"id":cap.hash_value({"species":species[seed],"members":members}),
                           "species":species[seed],"members":len(nodes),"owners":len({n[0] for n in nodes}),
                           "leader":leader[2],"leaderOwner":leader[0],"evidenceDigest":cap.hash_value(edge_ids)})
    return {"version":1,"complete":complete,"observedOwners":len(views),"expectedOwners":len(round_value["members"]),
            "components":components,"writes":False}

class Cache:
    def __init__(self):
        self.lock=Lock();self.round=None;self.views={}
    def retain(self,round_value,*bodies):
        with self.lock:
            if self.round!=round_value: self.round=round_value;self.views={}
            for b in bodies:
                prior=self.views.get(b["owner"])
                if prior is None or (b["head"],b["issuedAt"])>=(prior[0]["head"],prior[0]["issuedAt"]):
                    self.views[b["owner"]]=(b,time.monotonic())
    def summary(self,local_round,online,now=None):
        stamp=time.time() if now is None else now
        with self.lock:
            rv=self.round
            if rv is None or local_round is None or any(local_round.get(k)!=rv[k] for k in ("digest","term","membershipEpoch")):
                return None
            bodies={o:b for o,(b,t) in self.views.items() if o in online and time.monotonic()-t<TTL}
        result=project(bodies,rv,stamp)
        # Keep the private status mailbox small; no raw peer roster exported.
        result["componentCount"]=len(result["components"])
        result["components"]=result["components"][:8]
        return result
