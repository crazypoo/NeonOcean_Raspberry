"""Derive existing V2 lanes from one owner-approved linear LAN roster.

No enrollment, certificate approval, remote writes or change to an existing
world. The supervisor calls this only while holding the local engine lock.
Both peers use the same ordered roster and base port. Each adjacent pair has
one resident lane (left to right) and one resource lane (right to left).
Dynamic authenticated addresses replace the initial address hints at runtime.
"""
import os
from pathlib import Path
from services import shared_auto, shared_identity as keys, shared_tls as tls
from services import shared_v2_frame as frame, shared_v2_store as v2
from services import shared_control as control, shared_contract as wire
from services import shared_settlement as settlement, shared_transaction as tx
from services.shared_independent_release import atomic_private
from services.worlds import Worlds
from services.world_store import WorldStore


def immutable(path,value,limit=32768):
    raw=tx.canonical(value)
    if len(raw)>limit: raise ValueError("shared provision file budget")
    # Called under the engine lock. Never overwrite a previously retained
    # lane or its caches when a manifest changes.
    if path.exists() or path.is_symlink():
        if frame.read_private(path,limit)!=value:
            raise ValueError("shared provision configuration changed")
    else:
        atomic_private(path,raw)


def plan(manifest,policy,network,owner,trust,root):
    if (not isinstance(manifest,dict) or set(manifest)!={"version","basePort","members"}
            or type(manifest["version"]) is not int or manifest["version"]!=1
            or type(manifest["basePort"]) is not int or not isinstance(manifest["members"],list)
            or not 2<=len(manifest["members"])<=wire.MAX_PEERS+1):
        raise ValueError("shared provision roster")
    rows=manifest["members"];base=manifest["basePort"]
    if not 1024<=base<=65535-2*(len(rows)-1)+1:
        raise ValueError("shared provision port range")
    identities=[];addresses=[]
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"peer","address"} or not wire.hex64(row["peer"]):
            raise ValueError("shared provision member")
        identities.append(row["peer"])
        addresses.append(shared_auto.peer.private_endpoint(row["address"],network))
    if len(set(identities))!=len(rows) or len(set(addresses))!=len(rows) or set(identities)!={owner,*trust.pins}:
        raise ValueError("shared provision trust roster")
    index=identities.index(owner)
    if addresses[index]!=policy["address"] or policy["port"] in range(base,base+2*(len(rows)-1)):
        raise ValueError("shared provision local address or port overlap")
    result=[]
    for other in (index-1,index+1):
        if not 0<=other<len(rows): continue
        peer=identities[other];edge=min(index,other);left=index==edge
        prefix=root/peer
        common={"version":2,"network":str(network),"address":addresses[index],"peerAddress":addresses[other]}
        resident={**common,"port":base+2*edge,"peerPort":base+2*edge}
        resource={**common,"port":base+2*edge+1,"peerPort":base+2*edge+1}
        if left:
            resident.update(discoverOfferPath=str(prefix/"resident-offer.json"),fetchTargetSnapshot=True,
                publishSourceSnapshot=True,cycleOffers=True,refundRefused=True,
                allowBreedingHandoff=True,allowForwardHandoff=True)
            resource.update(resourceAutoTargetPath=str(prefix/"resource-offer.json"),
                            resourceSourceIndex=1,resourceBoundary=True)
        else:
            resident.update(selectedBundlePath=str(prefix/"resident-bundle.json"),fetchSourceSnapshot=True,
                publishTargetSnapshot=True,cycleOffers=True,entrySide="left",ecologyCycle=True,
                forwardOffers=True,refuseExpiredEscrow=True)
            resource.update(resourceDiscoverPath=str(prefix/"resource-offer.json"),
                            resourceCycle=True,resourceSourceIndex=1,resourceBoundary=True)
        result.append((peer,resident,resource))
    return result


def configure(env,base,world,authority):
    """Return false when unconfigured. Refuse partial/manual config overlap."""
    name="NEONOCEAN_SHARED_TOPOLOGY"
    if not env.get(name): return False
    if (not control.managed_runtime_allowed(env) or env.get("NEONOCEAN_SHARED_OBSERVATION")=="0"
            or not authority or authority.get("kind")!="resident_escrow_v2"):
        return False
    if any(env.get(k) for k in ("NEONOCEAN_SHARED_V2_FRAME_CONFIG","NEONOCEAN_SHARED_V2_DELIVERY_CONFIG")):
        raise ValueError("shared provision manual configuration overlap")
    if not env.get("NEONOCEAN_SHARED_POLICY") or not env.get("NEONOCEAN_WORLD_MASTER"):
        raise ValueError("shared provision needs existing trust policy")
    path=Path(env[name])
    if not path.is_absolute(): raise ValueError("shared provision topology path")
    manifest=frame.read_private(path,32768)
    policy,_,network=shared_auto.read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))
    if not policy["enabled"]: return False
    identity_root=Path(env.get("NEONOCEAN_SHARED_ROOT",str(Path(base)/"shared-identity"))).resolve()
    key,owner,pub=keys.device(identity_root)
    trust=tls.Trust(policy["certificates"])
    worlds=Worlds(env["NEONOCEAN_WORLD_MASTER"]);scope=worlds.context()
    if worlds.transitioning() or worlds.world_root(scope["worldId"]).resolve()!=Path(world).resolve():
        raise ValueError("shared provision active world")
    store=WorldStore(world,readonly=True)
    try:
        store.db.execute("BEGIN")
        enrolled=v2.owner_scope(store,scope,key)
    finally: store.close()
    root=Path(world).resolve()/".shared-provision-v1"
    lanes=plan(manifest,policy,network,owner,trust,root)
    keys.private_dir(root)
    # Freeze topology and enrollment before any lane publication. Changes
    # need an explicit safe reprovision after outstanding escrow settles.
    immutable(root/"binding.json",{"manifest":manifest,"scope":enrolled["scope"],"owner":owner})
    pins={owner:pub}
    certs=[]
    rows=[]
    for peer,resident,resource in lanes:
        directory=keys.private_dir(root/peer)
        pem=trust.certificates[peer][1]
        certs.append(pem);pins[peer]=bytes.fromhex(trust.pins[peer])
        for kind,cfg in (("resident",resident),("resource",resource)):
            location=directory/(kind+".json")
            immutable(location,cfg,settlement.MAX_BYTES)
            rows.append({"peer":peer,"kind":kind,"config":str(location)})
    fc={"version":2,"confirmation":v2.CONFIRM,"identityRoot":str(identity_root),
        "worldRoot":str(Path(world).resolve()),"peerCertificates":certs}
    fp=root/"frame.json";dp=root/"delivery.json"
    immutable(fp,fc)
    immutable(dp,{"version":2,"lanes":rows,"dynamicPeerAddresses":True})
    from deployment import shared_combined_delivery as combined
    combined.group_configurations(dp,fp,frame.read_config(fp),pins)
    if worlds.transitioning() or worlds.context()!=scope or shared_auto.read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))[0]!=policy:
        raise ValueError("shared provision authority changed")
    env.update(NEONOCEAN_SHARED_V2_FRAME_CONFIG=str(fp),NEONOCEAN_SHARED_V2_DELIVERY_CONFIG=str(dp),
               NEONOCEAN_SHARED_RESOURCE_FRAME="1")
    return True
