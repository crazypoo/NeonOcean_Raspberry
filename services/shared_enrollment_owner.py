"""Owner-authenticated BLE scene commands for provisioning pinned rosters.

The phone transports public certificates, never the device private key.
Local scene dispatch supplies a bonded owner identity. The command is not
registered in the LAN read or write whitelist. The radio additionally
requires an actual owner binding before dispatch.
"""
import ipaddress
import os
import re
from pathlib import Path
from . import shared_enrollment as enrollment
from . import shared_network_rebind as network, shared_discovery as discovery
from . import shared_tls as tls, shared_control as control, shared_contract as wire

OPS={"shared_enrollment_info_v1","shared_enrollment_apply_v1",
     "shared_enrollment_recovery_seal_v1","shared_enrollment_recovery_install_v1"}


def configuration(env):
    if (not control.managed_runtime_allowed(env)
            or env.get("NEONOCEAN_SHARED_OWNER_ENROLLMENT")!="1"
            or env.get("NEONOCEAN_SHARED_OBSERVATION")=="0"
            or env.get("NEONOCEAN_SHARED_TOPOLOGY")):
        raise ValueError("shared owner enrollment unavailable")
    root=Path(env["NEONOCEAN_SHARED_ENROLLMENT_ROOT"])
    policy=Path(env["NEONOCEAN_SHARED_ENROLLMENT_POLICY"])
    if not root.is_absolute() or not policy.is_absolute(): raise ValueError("shared enrollment path")
    return root,policy


def available(env):
    try: configuration(env);return True
    except (OSError,ValueError,KeyError,TypeError): return False


def local_endpoint(current,rows):
    if current is not None:
        net=ipaddress.IPv4Network(current["network"],strict=True)
        # Existing policy chooses the network and configured local address.
        matches=[r for r in network.endpoints(rows,net) if r[2]==current["address"]]
        if len(matches)!=1: raise ValueError("shared enrollment configured address unavailable")
        return current["address"],str(net),current["port"]
    choices=set()
    for row in rows:
        if not isinstance(row,dict): continue
        for info in row.get("addr_info",[]):
            if not isinstance(info,dict) or type(info.get("prefixlen")) is not int: continue
            try:
                net=ipaddress.IPv4Network((info["local"],info["prefixlen"]),strict=False)
                if not discovery.private_ipv4(str(net.network_address)) or not discovery.private_ipv4(str(net.broadcast_address)): continue
                for interface,mac,address in network.endpoints(rows,net):
                    choices.add((interface,mac,address,str(net)))
            except (ValueError,KeyError,TypeError): continue
    if len(choices)!=1: raise ValueError("shared enrollment requires one private LAN endpoint")
    _,_,address,net=next(iter(choices))
    return address,net,5000


def coordination(root,policy,owner,key,scope,env,current):
    """Owner-facing diagnostic, never an authorization or remote write."""
    from . import shared_membership as membership, shared_term_journal as journal, shared_status
    if current is None or not current["enabled"]: return {"state":"unconfigured","online":0}
    approved={owner,*tls.Trust(current["certificates"]).pins} if current["certificates"] else {owner}
    if len(approved)<2: return {"state":"unconfigured","online":0}
    try:
        state=membership.read(key.parent,owner)
        if state is None: return {"state":"awaiting_membership","online":0}
        if owner not in state["members"]: return {"state":"retired","online":0}
        if membership.read_seal(key.parent,state) is not None: return {"state":"recovery_sealed","online":0}
        if state["pending"] is not None or state["members"]!=sorted(approved) or membership.staged_history(key.parent,state):
            return {"state":"transition_pending","online":0}
        master=env.get("NEONOCEAN_WORLD_MASTER")
        if master and not control.allowed(master): return {"state":"paused","online":0}
        epoch=state["epoch"]
        if not journal.activated(key.parent,owner,approved,epoch):
            return {"state":"awaiting_cohort","online":0}
        waiting={"state":"awaiting_quorum","online":0}
        if (not master or env.get("NEONOCEAN_SHARED_MEMBERSHIP_EPOCH")!=epoch
                or env.get("NEONOCEAN_SHARED_V2_FRAME")!="1" or not env.get("NEONOCEAN_RUNTIME_DIR")):
            return waiting
        record=journal.read(key.parent,owner,approved)
        if record is None or record.get("membershipEpoch")!=epoch or not journal.active_hold(key.parent,owner,record):
            return waiting
        mesh=wire.mesh_digest(wire.roster_digest(approved))
        runtime=env["NEONOCEAN_RUNTIME_DIR"];revision=control.read(master)["revision"]
        neighbors=shared_status.active_neighbor_addresses(runtime,scope,revision,current["network"],owner,approved-{owner},mesh=mesh)
        if not any(shared_status.active_neighbor_authority(runtime,scope,revision,current["network"],owner,approved-{owner},p,
                    mesh=mesh,retained=record,require_retained=True) for p in neighbors): return waiting
        return {"state":"coordinating","online":len(record["generations"]),"epoch":epoch}
    except (OSError,ValueError,KeyError,TypeError,AttributeError): return {"state":"unavailable","online":0}


def command(cmd,scope,actor,env=os.environ,*,rows=None):
    if (not isinstance(actor,str) or not re.fullmatch(r"(public|random):(?:[0-9A-F]{2}:){5}[0-9A-F]{2}",actor)
            or not isinstance(cmd,dict) or cmd.get("op") not in OPS
            or any(type(cmd.get(k)) is not type(v) or cmd[k]!=v for k,v in scope.items())):
        raise ValueError("shared enrollment owner scope")
    root,policy=configuration(env)
    base={"op","worldId","worldEpoch"}
    current=enrollment.policy_at(policy)
    address,net,port=local_endpoint(current,network.inventory() if rows is None else rows)
    key,owner,pub,cert,der=tls.certificate(root)
    from . import shared_membership as membership
    if cmd["op"]=="shared_enrollment_info_v1":
        if set(cmd)!=base: raise ValueError("shared enrollment info fields")
        pins=tls.Trust(current["certificates"]).certificates if current and current["certificates"] else {}
        return {"version":1,"owner":owner,"certificate":cert.read_text(),
                "peerPins":{identity:pin.hex() for identity,(pin,_) in sorted(pins.items())},
                "coordination":coordination(root,policy,owner,key,scope,env,current),
                "recovery":membership.recovery_status(key.parent,key,owner,pub),
                "policyRevision":enrollment.revision(current),"enabled":bool(current and current["enabled"]),
                "address":address,"network":net,"port":port,**scope}
    if cmd["op"] in ("shared_enrollment_recovery_seal_v1","shared_enrollment_recovery_install_v1"):
        fields={"owner","expectedPolicyRevision"}|({"parent","choice"} if cmd["op"].endswith("seal_v1") else {"certificate"})
        if set(cmd)!=base|fields or cmd["owner"]!=owner or current is None or not current["enabled"]:
            raise ValueError("shared membership recovery request")
        master=env.get("NEONOCEAN_WORLD_MASTER")
        if not master: raise ValueError("shared membership recovery master")
        approved={owner,*tls.Trust(current["certificates"]).pins}
        with control.transaction_admission(master,policy) as admitted:
            if (not admitted or configuration(env)!=(root,policy)
                    or enrollment.policy_at(policy)!=current or cmd["expectedPolicyRevision"]!=enrollment.revision(current)):
                raise ValueError("shared membership recovery policy changed")
            if cmd["op"].endswith("seal_v1"):
                membership.seal(key.parent,owner,approved,cmd["parent"],cmd["choice"])
            else:
                body=membership.verify_certificate(cmd["certificate"])
                if body["version"]!=2 or body["old"]!=sorted(approved): raise ValueError("shared membership recovery roster")
                membership.activate(key.parent,owner,cmd["certificate"],approved)
        return {"version":1,"owner":owner,"recovery":membership.recovery_status(key.parent,key,owner,pub),**scope}
    if set(cmd)!=base|{"owner","expectedPolicyRevision","certificates"} or cmd["owner"]!=owner:
        raise ValueError("shared enrollment apply fields")
    # The phone supplies all selected peer public certificates, but cannot
    # choose the device IP, subnet, port, paths, or enable a global opt-out.
    certs=cmd["certificates"]
    if not isinstance(certs,list) or not 1<=len(certs)<=wire.MAX_PEERS:
        raise ValueError("shared enrollment peers")
    bundle={"version":1,"owner":owner,"expectedPolicyRevision":cmd["expectedPolicyRevision"],
            "address":address,"network":net,"port":port,"certificates":[cert.read_text(),*certs]}
    target=enrollment.desired(bundle,owner,der)
    changed=enrollment.apply_value(root,policy,bundle,guard=lambda:configuration(env)==(root,policy))
    after=enrollment.policy_at(policy)
    if after!=target: raise ValueError("shared enrollment consumed or conflicting bundle")
    return {"version":1,"owner":owner,"policyRevision":enrollment.revision(after),
            "enabled":True,"changed":changed,"members":len(certs)+1,"restartRequired":True,**scope}
