"""Explicit Linux CI test with actual Avahi service; not ordinary unittest discovery."""
import ipaddress
import json
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from services import shared_auto as auto, shared_discovery as dns, shared_peer as peer, shared_tls as tls
from test_shared_transport import descriptor

def interface():
    rows=json.loads(subprocess.check_output(["ip","-j","-4","addr","show","scope","global"]))
    for row in rows:
        for item in row.get("addr_info",[]):
            address=item["local"]
            net=ipaddress.IPv4Network(f"{address}/{item['prefixlen']}",strict=False)
            if dns.private_ipv4(address) and dns.private_ipv4(str(net.network_address)) and dns.private_ipv4(str(net.broadcast_address)) and address not in (str(net.network_address),str(net.broadcast_address)):
                return address,net
    raise RuntimeError("No eligible private CI interface")

def run():
    address,net=interface()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        paths=[root/"a",root/"b"]
        certs=[tls.certificate(p)[3].read_text() for p in paths]
        owners=[]
        try:
            for i,path in enumerate(paths):
                trust=tls.Trust([certs[1-i]])
                manager=auto.Auto(path,path,path,path)
                manager.context,manager.identity=tls.context(path,trust,False)
                manager.server=peer.Server(path,trust,address,net,descriptor(),ordered=True,projection_enabled=True)
                manager.server.update_projection(1,[])
                manager.listener=threading.Thread(target=manager.server.serve,kwargs={"advertise":True},daemon=True)
                owners.append(manager);manager.listener.start()
            low,high=sorted(owners,key=lambda o:o.identity[1])
            deadline=time.monotonic()+35
            expected={"address":address,"port":high.server.port}
            while time.monotonic()<deadline:
                for owner in owners: owner.server.update_projection(1,[])
                rows=dns.browse(net,timeout=3)
                if expected in rows:
                    low.connect_candidate(low.server,address,[expected],time.monotonic())
                if all(o.status()["members"]==1 for o in owners):
                    print("SHARED actual Avahi DNS-SD and pinned TLS: PASS",flush=True)
                    return
                time.sleep(.5)
            raise AssertionError("DNS-SD/TLS session unavailable on actual private interface")
        finally:
            for owner in owners: owner.close()

if __name__=="__main__": run()
