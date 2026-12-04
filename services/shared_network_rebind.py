"""Owner-local DHCP rebind within the exact approved private IPv4 network.

Only kernel-reported local interface/address information is used. Discovery
packets, remote addresses and default routes do not authorize a new network.
A durable interface binding is learned only from the configured address.
No certificates, owner flags, ports or membership records are modified.
"""
import fcntl
import ipaddress
import json
import os
import re
import stat
import subprocess
from pathlib import Path
from . import shared_auto, shared_control, shared_discovery, shared_identity
from . import shared_settlement as settlement, shared_transaction as tx
from .shared_independent_release import atomic_private

NAME="shared-network-interface-v1.json"
LIMIT=32768


def inventory():
    result=subprocess.run(["ip","-j","-4","address","show"],capture_output=True,timeout=2,check=True)
    if len(result.stdout)>65536: raise ValueError("shared network inventory budget")
    rows=json.loads(result.stdout)
    if not isinstance(rows,list) or len(rows)>64: raise ValueError("shared network inventory")
    return rows


def endpoints(rows,network):
    result=set()
    for row in rows:
        if not isinstance(row,dict): continue
        name=row.get("ifname");flags=row.get("flags",[])
        if (not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,15}",name)
                or not isinstance(flags,list) or "UP" not in flags or "LOWER_UP" not in flags
                or "LOOPBACK" in flags): continue
        mac=row.get("address")
        if not isinstance(mac,str) or not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}",mac) or mac=="00:00:00:00:00:00": continue
        infos=row.get("addr_info",[])
        if not isinstance(infos,list): continue
        for item in infos:
            if not isinstance(item,dict) or item.get("family")!="inet" or item.get("scope")!="global" or item.get("tentative") or item.get("deprecated") or item.get("dadfailed"): continue
            try:
                ip=ipaddress.IPv4Address(item["local"])
                prefix=item["prefixlen"]
                if type(prefix) is not int or ipaddress.IPv4Network((ip,prefix),strict=False)!=network: continue
                if ip in (network.network_address,network.broadcast_address) or not shared_discovery.private_ipv4(str(ip)): continue
            except (ValueError,KeyError,TypeError): continue
            result.add((name,mac,str(ip)))
    return sorted(result)


def binding_path(policy_path):
    return Path(policy_path).parent/NAME


def binding(policy_path):
    try: value=settlement.private_read(binding_path(policy_path),limit=4096)
    except FileNotFoundError: return None
    if (not isinstance(value,dict) or set(value)!={"version","network","interface","mac"}
            or type(value["version"]) is not int or value["version"]!=1
            or not isinstance(value["network"],str)
            or not isinstance(value["interface"],str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,15}",value["interface"])
            or not isinstance(value["mac"],str) or not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}",value["mac"])):
        raise ValueError("shared network interface binding")
    return value


def select(policy,record,rows):
    net=ipaddress.IPv4Network(policy["network"],strict=True)
    if not shared_discovery.private_ipv4(str(net.network_address)) or not shared_discovery.private_ipv4(str(net.broadcast_address)):
        raise ValueError("shared network outside private LAN")
    candidates=endpoints(rows,net)
    current=[r for r in candidates if r[2]==policy["address"]]
    if record is None or record["network"]!=str(net):
        # An explicit owner network change can be learned only when the
        # new configured address actually exists on exactly one interface.
        if len(current)!=1: return None,None
        name,mac,address=current[0]
        return address,{"version":1,"network":str(net),"interface":name,"mac":mac}
    matches=[r for r in candidates if r[:2]==(record["interface"],record["mac"])]
    if len(current)==1 and current[0] in matches: return policy["address"],record
    if current or len(matches)!=1: return None,record
    return matches[0][2],record


def refresh(policy_path,*,allow=True,rows=None):
    """CAS update only the address, under the shared trust editor lock.

    A missing/ambiguous address is not a reason to rewrite or enable policy.
    The caller may close stale sessions; independent life keeps running.
    """
    if not allow: return False
    policy_path=Path(policy_path)
    opening,_,_=shared_auto.read_policy(policy_path)
    if not opening["enabled"]: return False
    rows=inventory() if rows is None else rows
    parent=shared_identity.private_dir(policy_path.parent)
    fd=os.open(parent/".shared-trust-edit.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,"rb") as lock:
        st=os.fstat(lock.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError("shared network policy lock")
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return False
        current,_,_=shared_auto.read_policy(policy_path)
        if current!=opening or not current["enabled"]: return False
        previous=binding(policy_path)
        address,record=select(current,previous,rows)
        if address is None: return False
        if record!=previous: atomic_private(binding_path(policy_path),tx.canonical(record))
        if address==current["address"]: return False
        updated={**current,"address":address}
        if shared_auto.read_policy(policy_path)[0]!=current: return False
        atomic_private(policy_path,tx.canonical(updated))
        return True


def configured_available(policy_path,policy,rows=None):
    """Recheck the local address against the enrolled interface, not DNS."""
    record=binding(policy_path)
    address,observed=select(policy,record,inventory() if rows is None else rows)
    return address==policy["address"] and observed is not None
