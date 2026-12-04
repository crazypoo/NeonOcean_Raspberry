"""Owner-local batch bootstrap of a pinned shared-ocean roster.

The private provisioning bundle is an authorization supplied by the local
owner/installer, never a LAN advertisement. Applying it is one-shot and
compare-and-swap protected. It does not bypass membership or term consensus.
"""
import argparse
import fcntl
import hashlib
import ipaddress
import os
import stat
from pathlib import Path
from . import shared_contract as wire, shared_identity as keys, shared_tls as tls
from . import shared_auto, shared_discovery as dns, shared_peer as peer
from . import shared_trust_policy as trust_policy
from . import shared_settlement as settlement, shared_transaction as tx
from .shared_independent_release import atomic_private

LIMIT=65536


def desired(bundle,local_owner,local_der):
    if (not isinstance(bundle,dict) or set(bundle)!={"version","owner","expectedPolicyRevision","address","network","port","certificates"}
            or type(bundle["version"]) is not int or bundle["version"]!=1
            or bundle["owner"]!=local_owner
            or bundle["expectedPolicyRevision"] is not None and not wire.hex64(bundle["expectedPolicyRevision"])):
        raise ValueError("shared enrollment bundle")
    net=ipaddress.IPv4Network(bundle["network"],strict=True)
    if not dns.private_ipv4(str(net.network_address)) or not dns.private_ipv4(str(net.broadcast_address)):
        raise ValueError("shared enrollment private LAN")
    address=peer.private_endpoint(bundle["address"],net)
    port=bundle["port"];certs=bundle["certificates"]
    if type(port) is not int or not 1<=port<=65535 or not isinstance(certs,list) or not 2<=len(certs)<=wire.MAX_PEERS+1:
        raise ValueError("shared enrollment capacity")
    import ssl
    seen=set();others=[];own=False
    for pem in certs:
        identity=wire.identity(tls.cert_key(pem))
        if identity in seen: raise ValueError("shared enrollment duplicate identity")
        seen.add(identity)
        if identity==local_owner:
            if ssl.PEM_cert_to_DER_cert(pem)!=local_der: raise ValueError("shared enrollment local certificate")
            own=True
        else: others.append((identity,pem))
    if not own: raise ValueError("shared enrollment owner missing")
    policy={"enabled":True,"address":address,"network":str(net),"port":port,
            "certificates":[pem for _,pem in sorted(others)]}
    # Exercise the same trust capacity and exact-pin validation as runtime.
    tls.Trust(policy["certificates"])
    if len(tx.canonical(policy))>32768: raise ValueError("shared enrollment policy budget")
    return policy


def policy_at(path):
    try: return shared_auto.read_policy(path)[0]
    except FileNotFoundError: return None


def revision(value):
    return None if value is None else trust_policy.revision(value)


def apply(identity_root,policy_path,bundle_path):
    """One local transaction, serialized with supported trust edits.

    Durable intent is written before policy replacement. An interrupted
    application can finish if the expected or target policy still matches.
    A consumed bundle is never reapplied after a later local revocation.
    """
    bundle=settlement.private_read(Path(bundle_path),limit=LIMIT)
    return apply_value(identity_root,policy_path,bundle,guard=lambda:settlement.private_read(Path(bundle_path),limit=LIMIT)==bundle)


def apply_value(identity_root,policy_path,bundle,*,guard=lambda:True):
    """Local authenticated callers may apply an in-memory owner bundle."""
    key,owner,_,_,der=tls.certificate(identity_root)
    target=desired(bundle,owner,der)
    policy_path=Path(policy_path);parent=keys.private_dir(policy_path.parent)
    ident=hashlib.sha256(b"NeonOcean-owner-enrollment-v1\n"+tx.canonical(bundle)).hexdigest()
    directory=keys.private_dir(parent/"enrollment-receipts")
    marker=directory/(ident+".json")
    fd=os.open(parent/".shared-trust-edit.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,"rb") as lock:
        st=os.fstat(lock.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError("shared enrollment edit lock")
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc: raise ValueError("shared enrollment busy") from exc
        if not guard(): raise ValueError("shared enrollment authorization changed")
        current=policy_at(policy_path)
        expected=bundle["expectedPolicyRevision"]
        opening={"version":1,"owner":owner,"bundle":ident,"expected":expected,
                 "target":revision(target),"state":"pending"}
        complete={**opening,"state":"applied"}
        try: previous=settlement.private_read(marker,limit=4096)
        except FileNotFoundError: previous=None
        if previous==complete: return False
        if previous is not None and previous!=opening:
            raise ValueError("shared enrollment receipt binding")
        if previous is None:
            if revision(current)!=expected: raise ValueError("shared enrollment policy conflict")
            atomic_private(marker,tx.canonical(opening))
        elif revision(current) not in (expected,revision(target)):
            raise ValueError("shared enrollment interrupted policy conflict")
        changed=current!=target
        if changed:
            if not guard() or revision(current)!=expected or policy_at(policy_path)!=current:
                raise ValueError("shared enrollment policy changed")
            atomic_private(policy_path,tx.canonical(target))
        if policy_at(policy_path)!=target: raise ValueError("shared enrollment publication")
        atomic_private(marker,tx.canonical(complete))
        return changed


def prepare(identity_root,policy_path,bundle_path,address,network,port,cert_paths):
    """Create an owner-specific bundle from explicitly selected certificates."""
    _,owner,_,cert,der=tls.certificate(identity_root)
    policy_path=Path(policy_path)
    certs=[cert.read_text()]
    for path in cert_paths:
        with Path(path).open("rb") as stream: pem=stream.read(8193).decode("ascii")
        certs.append(pem)
    bundle={"version":1,"owner":owner,"expectedPolicyRevision":revision(policy_at(policy_path)),
            "address":address,"network":network,"port":port,"certificates":certs}
    desired(bundle,owner,der)
    path=Path(bundle_path);keys.private_dir(path.parent)
    if path.exists() or path.is_symlink(): raise ValueError("shared enrollment bundle already exists")
    settlement.put_once(path.parent,path.name,bundle,limit=LIMIT)
    return bundle


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ("identity-root","policy","bundle"): parser.add_argument("--"+arg,type=Path,required=True)
    sub=parser.add_subparsers(dest="action",required=True)
    make=sub.add_parser("prepare")
    make.add_argument("--address",required=True);make.add_argument("--network",required=True)
    make.add_argument("--port",type=int,default=5000);make.add_argument("--peer-cert",type=Path,action="append",required=True)
    sub.add_parser("apply")
    args=parser.parse_args()
    if args.action=="prepare":
        prepare(args.identity_root,args.policy,args.bundle,args.address,args.network,args.port,args.peer_cert)
        print("Shared enrollment bundle prepared")
    else: print("Shared enrollment applied" if apply(args.identity_root,args.policy,args.bundle) else "Shared enrollment already applied")


if __name__=="__main__": main()
