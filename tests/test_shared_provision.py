import ipaddress
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from deployment import shared_provision as provision, shared_v2_delivery as delivery
from services.shared_transaction import canonical


class SharedProvisionTests(unittest.TestCase):
    def test_three_peers_agree_on_adjacent_lanes(self):
        ids=[x*64 for x in "abc"]
        members=[{"peer":peer,"address":"192.168.1."+str(i+10)} for i,peer in enumerate(ids)]
        manifest={"version":1,"basePort":5100,"members":members}
        net=ipaddress.IPv4Network("192.168.1.0/24")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            plans=[]
            for i,owner in enumerate(ids):
                trust=SimpleNamespace(pins={p:None for p in ids if p!=owner})
                policy={"address":members[i]["address"],"port":5000}
                lanes=provision.plan(manifest,policy,net,owner,trust,root/owner)
                plans.append({p:(r,x) for p,r,x in lanes})
                for peer,r,x in lanes:
                    for kind,cfg in (("resident",r),("resource",x)):
                        file=root/(owner+peer+kind)
                        provision.immutable(file,cfg,8192)
                        validated,_=delivery.config(file)
                        self.assertEqual(validated,cfg)
            self.assertEqual(len(plans[0]),1)
            self.assertEqual(len(plans[1]),2)
            self.assertEqual(len(plans[2]),1)
            for i in range(2):
                lres,lstock=plans[i][ids[i+1]]
                rres,rstock=plans[i+1][ids[i]]
                self.assertEqual(lres["port"],rres["port"])
                self.assertEqual(lstock["port"],rstock["port"])
                self.assertIn("discoverOfferPath",lres)
                self.assertTrue(rres["ecologyCycle"])
                self.assertIn("resourceAutoTargetPath",lstock)
                self.assertIn("resourceDiscoverPath",rstock)
                self.assertEqual(lstock["resourceSourceIndex"],rstock["resourceSourceIndex"])
            self.assertNotEqual(plans[1][ids[0]][0]["port"],plans[1][ids[2]][0]["port"])
            marker=root/"binding.json"
            provision.immutable(marker,manifest)
            provision.immutable(marker,manifest)
            with self.assertRaises(ValueError): provision.immutable(marker,{**manifest,"basePort":5200})
            self.assertEqual(marker.read_bytes(),canonical(manifest))
            trust=SimpleNamespace(pins={ids[1]:None,ids[2]:None})
            policy={"address":members[0]["address"],"port":5000}
            for bad in ({**manifest,"basePort":5000},{**manifest,"members":members[:2]},
                        {**manifest,"members":[members[0],members[1],members[1]]}):
                with self.assertRaises(ValueError): provision.plan(bad,policy,net,ids[0],trust,root)
    def test_no_implicit_authority_or_unconfigured_activation(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={"NEONOCEAN_SHARED_TOPOLOGY":str(Path(tmp)/"roster")}
            self.assertFalse(provision.configure(env,tmp,tmp,None))
            self.assertNotIn("NEONOCEAN_SHARED_V2_FRAME_CONFIG",env)
            env["NEONOCEAN_SHARED_OBSERVATION"]="0"
            self.assertFalse(provision.configure(env,tmp,tmp,{"kind":"resident_escrow_v2"}))
