import itertools
import json
import os
import tempfile
import unittest
from pathlib import Path
from services import shared_runtime as runtime, shared_topology as topology, shared_auto

def calibration_fixture(body=0.0, digest=0.0, gut=0.0, mineral=0.0):
    # Synthetic opening-only calibration receipt matching native field names
    # and tolerances; not a claim of real Godot science acceptance.
    material={"digestOpening":digest,"gutOpening":gut,"mineralOpening":mineral,
              "digestIn":0,"gutIn":0,"mineralIn":0,"digestOut":0,"gutOut":0,"mineralOut":0,
              "externalInput":0,"externalOutput":0,"bodyInput":0,"totalOpening":digest+gut+mineral}
    structural=dict.fromkeys(("founders","births","growth","immigration","shrinkage","deaths","removals","emigration","explicitDeathExport","digestFunding","parentTransfer","unfundedBirth","recycledShrinkage","predationTransfer","carcassTransfer"),0)
    structural["opening"]=body
    total=body+digest+gut+mineral
    gate=dict.fromkeys(("input","output","residual","poolMaxResidual","stockResidual","detritusResidual","fiveResidual","bodyResidual","transferMismatch","unclassifiedGrowth","unclassifiedShrinkage","unclassifiedDeath","explicitDeathExport"),0)
    gate.update(mode="parallel_calibration",passed=True,opening=total,current=total,tolerance=.005,bodyTolerance=.002,poolTolerance=.002,
                poolChecks={k:{"residual":0,"tolerance":t} for k,t in (("digest",.002),("gut",.002),("mineral",.002),("stock",.001),("detritus",.001),("five",.005))})
    return {"materialLedger":material,
            "resourceLedger":dict.fromkeys(("stockOpening","stockAdded","stockRemoved","detritusOpening","detritusAdded","detritusScavenged","detritusMineralized","detritusOverflow"),0),
            "stocks":dict.fromkeys(("phyto","zoo","krill","seaweed","forage","benthos"),0),
            "bodyShadow":structural,"bodyShadowCurrent":body,"bodyShadowMasses":{},"sixPoolGate":gate}


class SharedRuntimeTests(unittest.TestCase):
    def fixture(self):
        return {"snapshotId":5,"headSnapshotId":5,"savedAt":1000,"recovered":False,
                "data":{"bootstrap":{"config":{"oceanId":"atlantic","biomeId":"atlantic_shelf"}},
                        "world":{"installed_specs":{},"creatures":[]},
                        "ecology":{"nutrients":0,"detritus":[]},
                        "life":{"mode":"pet","time_scale":10},
                        "balance":calibration_fixture(),
                        "lifeProfileVersion":1,"foodWebRevision":1}}
    def test_projection_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);data=root/"godot"/"data";data.mkdir(parents=True)
            for name in runtime.CATALOGS: (data/name).write_text("{}")
            value=self.fixture()
            sid,desc=runtime.project(value,root,1001)
            self.assertEqual(sid,5)
            self.assertEqual(desc["mode"],"pet")
            self.assertEqual(desc["clockRatio"],10)
            self.assertEqual(desc["ledger"],"five-parallel-six-calibration")
            (data/runtime.CATALOGS[0]).write_text('{"revision":2}')
            self.assertNotEqual(runtime.project(value,root,1001)[1]["resourceDigest"],desc["resourceDigest"])
            for changes in ({"recovered":True},{"headSnapshotId":6},{"savedAt":800},{"savedAt":1002}):
                with self.assertRaises(ValueError): runtime.project(dict(value,**changes),root,1001)
            value["data"]["balance"]["sixPoolGate"]["mode"]="unknown"
            with self.assertRaises(ValueError): runtime.project(value,root,1001)
    def test_topology_order_and_local_identity_stability(self):
        desc={"ocean":"atlantic","biome":"atlantic_shelf","engine":"lab","ledger":"five","resourceDigest":"f"*64,"mode":"pet","clockRatio":10}
        rows=[{"peer":p*64,"activation":str(i)*64,"descriptor":desc,"capacity":100} for i,p in enumerate("abc",1)]
        t=topology.topology(rows,"a"*64)
        for order in itertools.permutations(rows): self.assertEqual(topology.topology(list(order),"a"*64),t)
        before=topology.topology(rows[:2],"a"*64)
        self.assertEqual(before["regions"][0]["id"],t["regions"][0]["id"])
        self.assertEqual(t["declaredCapacity"],300)
        self.assertFalse(t["ecologyWrites"])
        self.assertTrue(all(not e["migrationAllowed"] for e in t["edges"]))
        self.assertEqual(topology.position(t["regions"][1],0,50),[1280,50])
        self.assertEqual(topology.visible(t["regions"],[1279,0,2,100]),[r["id"] for r in t["regions"][:2]])
        with self.assertRaises(ValueError): topology.topology([rows[0],rows[0]],"a"*64)
        with self.assertRaises(ValueError): topology.position(t["regions"][0],1281,0)
    def test_bounded_local_worker_metrics_record_degraded_cadence_not_phone_data(self):
        from services import shared_status
        wall=[0.0];cpu=[0.0]
        metrics=shared_auto.CycleMetrics(lambda:wall[0],lambda:cpu[0])
        for _ in range(130):
            start=metrics.begin();wall[0]+=0.125;cpu[0]+=0.0625
            result=metrics.finish(start)
        self.assertEqual(result["samples"],120)
        self.assertEqual(result["p95CycleMs"],125)
        self.assertEqual(result["maxCycleMs"],125)
        self.assertFalse(result["cadenceDegraded"])
        start=metrics.begin();wall[0]+=3;cpu[0]+=1
        result=metrics.finish(start)
        self.assertEqual(result["overruns"],1)
        self.assertEqual(result["cycleMs"],3000)
        self.assertEqual(result["cpuMs"],1000)
        self.assertTrue(result["cadenceDegraded"])
        self.assertNotIn("localPerformance",shared_status.summary({"members":0,"ecologyWrites":False,"localPerformance":result}))

    def test_policy_permissions_and_explicit_private_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"policy.json"
            cfg={"enabled":True,"address":"192.168.1.2","network":"192.168.1.0/24","port":18543,"certificates":["test PEM fixture"]}
            p.write_text(json.dumps(cfg));p.chmod(0o600)
            self.assertEqual(shared_auto.read_policy(p)[0],cfg)
            p.chmod(0o644)
            with self.assertRaises(ValueError): shared_auto.read_policy(p)
            p.chmod(0o600)
            p.write_text(json.dumps(dict(cfg,address="8.8.8.8")))
            with self.assertRaises(ValueError): shared_auto.read_policy(p)
            link=Path(tmp)/"link";link.symlink_to(p)
            with self.assertRaises(OSError): shared_auto.read_policy(link)

    def test_slow_discovery_does_not_block_manager_and_old_scope_is_discarded(self):
        import threading
        import ipaddress
        from types import SimpleNamespace
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            manager=shared_auto.Auto(tmp,tmp,tmp,tmp)
            server=SimpleNamespace(stop=threading.Event(),port=18543)
            manager.server=server
            started=threading.Event();release=threading.Event()
            network=ipaddress.IPv4Network("192.168.1.0/24")
            def browse(net):
                started.set()
                if not release.wait(3): raise TimeoutError("test discovery not released")
                return [{"address":"192.168.1.3","port":18543}]
            with patch.object(shared_auto.dns,"browse",side_effect=browse) as discovery, patch.object(manager,"connect_candidate") as connect:
                try:
                    manager.scan_tick("192.168.1.2",network,10)
                    self.assertTrue(started.wait(1))
                    worker=manager.scan[0]
                    manager.scan_tick("192.168.1.2",network,12)
                    self.assertTrue(worker.is_alive())
                    self.assertEqual(discovery.call_count,1)
                    manager.server=SimpleNamespace(stop=threading.Event(),port=18543)
                    manager.scan_tick("192.168.1.2",network,14)
                    self.assertIs(manager.scan[0],worker)
                    release.set();worker.join(1)
                    self.assertFalse(worker.is_alive())
                    manager.next_scan=30
                    manager.scan_tick("192.168.1.2",network,15)
                    connect.assert_not_called()
                    self.assertIsNone(manager.scan)
                finally:
                    release.set()
                    if manager.scan is not None: manager.scan[0].join(1)

    def test_completed_discovery_result_consumed_once_and_expired_result_ignored(self):
        import threading
        import ipaddress
        from types import SimpleNamespace
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            manager=shared_auto.Auto(tmp,tmp,tmp,tmp)
            manager.server=SimpleNamespace(stop=threading.Event(),port=18543)
            network=ipaddress.IPv4Network("192.168.1.0/24")
            rows=[{"address":"192.168.1.3","port":18543}]
            with patch.object(shared_auto.dns,"browse",return_value=rows), patch.object(manager,"connect_candidate") as connect:
                manager.scan_tick("192.168.1.2",network,10)
                manager.scan[0].join(1)
                self.assertFalse(manager.scan[0].is_alive())
                manager.scan_tick("192.168.1.2",network,12)
                connect.assert_called_once_with(manager.server,"192.168.1.2",rows,12)
                manager.scan_tick("192.168.1.2",network,13)
                self.assertEqual(connect.call_count,1)
                manager.scan_tick("192.168.1.2",network,15)
                manager.scan[0].join(1)
                manager.next_scan=40
                manager.scan_tick("192.168.1.2",network,24)
                self.assertEqual(connect.call_count,1)
                self.assertIsNone(manager.scan)

    def test_discovery_failure_does_not_close_existing_session(self):
        import threading
        import ipaddress
        from types import SimpleNamespace
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            manager=shared_auto.Auto(tmp,tmp,tmp,tmp)
            server=SimpleNamespace(stop=threading.Event(),port=18543)
            manager.server=server
            network=ipaddress.IPv4Network("192.168.1.0/24")
            with patch.object(shared_auto.dns,"browse",side_effect=OSError("unavailable")), patch.object(manager,"connect_candidate") as connect:
                manager.scan_tick("192.168.1.2",network,10)
                manager.scan[0].join(1)
                self.assertFalse(manager.scan[0].is_alive())
                manager.scan_tick("192.168.1.2",network,12)
                self.assertIs(manager.server,server)
                connect.assert_called_once_with(server,"192.168.1.2",[],12)


    def test_committed_native_calibration_gate_never_promotes_shadow(self):
        import copy
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);catalog=root/"godot"/"data";catalog.mkdir(parents=True)
            for name in runtime.CATALOGS: (catalog/name).write_text("{}")
            base=self.fixture()
            self.assertEqual(runtime.project(base,root,1001)[1]["ledger"],"five-parallel-six-calibration")
            for key,value in (("mode","six_authoritative"),("passed",False),("passed",1),("residual",.01),
                              ("bodyResidual",.01),("unclassifiedDeath",.01),("tolerance",100),
                              ("poolTolerance",100),("bodyTolerance",100),("poolMaxResidual",.01),
                              ("input",float("inf")),("current",1)):
                with self.subTest(key=key,value=value):
                    bad=copy.deepcopy(base);bad["data"]["balance"]["sixPoolGate"][key]=value
                    with self.assertRaises(ValueError): runtime.project(bad,root,1001)
            for pool in ("digest","gut","mineral","stock","detritus","five"):
                bad=copy.deepcopy(base);bad["data"]["balance"]["sixPoolGate"]["poolChecks"][pool]["residual"]=.01
                with self.assertRaises(ValueError): runtime.project(bad,root,1001)
            bad=copy.deepcopy(base);bad["data"]["balance"]["materialLedger"]["digestIn"]=1000000
            with self.assertRaises(ValueError): runtime.project(bad,root,1001)
            bad=copy.deepcopy(base);del bad["data"]["balance"]["sixPoolGate"]["passed"]
            with self.assertRaises(ValueError): runtime.project(bad,root,1001)


    def test_inventory_drift_rejected_even_with_unchanged_passed_receipt(self):
        import copy
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);catalog=root/"godot"/"data";catalog.mkdir(parents=True)
            for name in runtime.CATALOGS: (catalog/name).write_text("{}")
            base=self.fixture()
            runtime.project(base,root,1001)
            for edit in ("stock","mineral","detritus","body","funding","transfer","net_zero_stock_mineral"):
                with self.subTest(edit=edit):
                    bad=copy.deepcopy(base)
                    d=bad["data"];b=d["balance"]
                    if edit=="stock": b["stocks"]["krill"]=1
                    elif edit=="mineral": d["ecology"]["nutrients"]=.014
                    elif edit=="detritus": d["ecology"]["detritus"]=[{"amount":1}]
                    elif edit=="body": b["bodyShadowMasses"]["orphan"]=1
                    elif edit=="funding": b["bodyShadow"]["digestFunding"]=1
                    elif edit=="transfer": b["materialLedger"]["bodyInput"]=1
                    else:
                        d["ecology"]["nutrients"]=.014
                        b["materialLedger"]["mineralOpening"]=2
                        b["materialLedger"]["totalOpening"]=2
                        b["sixPoolGate"]["opening"]=2
                        b["sixPoolGate"]["current"]=2
                        b["stocks"]["krill"]=1
                    with self.assertRaises(ValueError): runtime.project(bad,root,1001)
