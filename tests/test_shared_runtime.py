import itertools
import json
import os
import tempfile
import unittest
from pathlib import Path
from services import shared_runtime as runtime, shared_topology as topology, shared_auto

class SharedRuntimeTests(unittest.TestCase):
    def fixture(self):
        return {"snapshotId":5,"headSnapshotId":5,"savedAt":1000,"recovered":False,
                "data":{"bootstrap":{"config":{"oceanId":"atlantic","biomeId":"atlantic_shelf"}},
                        "world":{"installed_specs":{}},
                        "life":{"mode":"pet","time_scale":10},
                        "balance":{"materialLedger":{},"sixPoolGate":{"mode":"parallel_calibration"}},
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
