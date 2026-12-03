"""Local-owner-only editor for an existing private shared observation policy.

No remote endpoint, phone ticket or automatic certificate enrollment. The
expected policy revision prevents stale admin edits from silently winning.
All writers using this command serialize on the same private lock.
"""
import argparse
import fcntl
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path
from . import shared_auto as auto, shared_contract as wire, shared_tls as tls
from .shared_status import private_root


def revision(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def pins(value):
    return tls.Trust(value["certificates"]).pins if value["certificates"] else {}


def inspect(path):
    path=Path(path)
    private_root(path.parent)
    value,_,_=auto.read_policy(path)
    return {"revision":revision(value),"enabled":value["enabled"],"peers":sorted(pins(value)),
            "ecologyWrites":False}


def change(path, expected, action, *, certificate=None, peer=None):
    path=Path(path)
    private_root(path.parent)
    if not wire.hex64(expected):
        raise ValueError("shared trust policy revision")
    fd=os.open(path.parent/".shared-trust-edit.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,"rb") as lock:
        st=os.fstat(lock.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError("shared trust edit lock")
        fcntl.flock(lock,fcntl.LOCK_EX)
        value,_,_=auto.read_policy(path)
        if revision(value)!=expected:
            raise ValueError("shared trust policy conflict")
        current=pins(value)
        updated={**value,"certificates":list(value["certificates"])}
        if action=="grant":
            if not isinstance(certificate,str) or len(certificate)>8192 or peer is not None:
                raise ValueError("shared trust certificate")
            incoming=wire.identity(tls.cert_key(certificate))
            if incoming in current:
                if certificate not in value["certificates"]:
                    raise ValueError("shared trust certificate replacement requires revocation")
            else:
                if len(current)>=wire.MAX_PEERS: raise ValueError("shared trust capacity")
                updated["certificates"].append(certificate)
        elif action=="revoke":
            if not wire.hex64(peer) or peer not in current or certificate is not None:
                raise ValueError("shared trust peer")
            updated["certificates"]=[pem for pem in value["certificates"] if wire.identity(tls.cert_key(pem))!=peer]
            if not updated["certificates"]: updated["enabled"]=False
        else:
            raise ValueError("shared trust action")
        new_pins=pins(updated)
        if updated!=value:
            raw=json.dumps(updated,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
            if len(raw)>32768: raise ValueError("shared policy size")
            out,name=tempfile.mkstemp(prefix=".shared-trust-",dir=path.parent)
            try:
                with os.fdopen(out,"wb") as stream:
                    stream.write(raw);stream.flush();os.fsync(stream.fileno())
                # Reject a concurrent external edit observed before replacement.
                if revision(auto.read_policy(path)[0])!=expected:
                    raise ValueError("shared trust policy conflict")
                os.replace(name,path)
                directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
                try: os.fsync(directory)
                finally: os.close(directory)
            finally:
                if os.path.exists(name): os.unlink(name)
        return {"revision":revision(updated),"enabled":updated["enabled"],
                "peers":sorted(new_pins),"ecologyWrites":False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy",type=Path,required=True)
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("inspect")
    grant=sub.add_parser("grant")
    grant.add_argument("--expected",required=True)
    grant.add_argument("--certificate",type=Path,required=True)
    revoke=sub.add_parser("revoke")
    revoke.add_argument("--expected",required=True)
    revoke.add_argument("--peer",required=True)
    args=parser.parse_args()
    if args.action=="inspect":
        result=inspect(args.policy)
    elif args.action=="grant":
        with args.certificate.open("rb") as stream:
            pem=stream.read(8193).decode("ascii")
        result=change(args.policy,args.expected,"grant",certificate=pem)
    else:
        result=change(args.policy,args.expected,"revoke",peer=args.peer)
    print(json.dumps(result,separators=(",",":")))


if __name__=="__main__":
    main()
