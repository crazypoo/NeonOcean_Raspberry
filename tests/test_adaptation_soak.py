import copy
import struct
import unittest
from tools.adaptation_soak import inspect, multigeneration_receipt

def exact(g):
    return {k:struct.pack("<d",v).hex() for k,v in g.items() if k!="mutated"}

def fixture():
    g={"hue":0.0,"size":1.0,"speed":1.0,"boldness":0.5,"mutated":False}
    c={"uuid":"a","spec":{"id":"neon_fish"},"health":100.0,"genome":g,"genomeF64":exact(g)}
    row={"species_id":"neon_fish","generation":0,"genome":copy.deepcopy(g),"genomeF64":exact(g)}
    gate={k:0.0 for k in ("opening","input","output","current","residual","poolMaxResidual","bodyResidual","transferMismatch","unclassifiedGrowth","unclassifiedShrinkage","unclassifiedDeath")}
    gate.update(passed=True,mode="parallel_calibration",tolerance=.005,bodyTolerance=.002,poolTolerance=.002,
                poolChecks={k:{"residual":0.0,"tolerance":.002} for k in ("digest","gut","mineral","stock","detritus","five")})
    return {"data":{"world":{"creatures":[c]},"life":{"mode":"natural","lineage":{"a":row},"broods":[],"births":0,"deaths":0,"mutations":0},
                    "adaptation":{"version":2,"rows":{}},"ecology":{"environment_enabled":True},"balance":{"sixPoolGate":gate}}}

class AdaptationSoakTests(unittest.TestCase):
    def test_valid(self):
        a=fixture()
        self.assertEqual(inspect(a,copy.deepcopy(a))["exactResidentGenomes"],1)
    def test_rejects_receipt_tampering(self):
        for key,value in (("passed",False),("current",1.0),("residual",1.0),("unclassifiedDeath",.1),("bodyTolerance",0)):
            with self.subTest(key=key):
                a=fixture()
                a["data"]["balance"]["sixPoolGate"][key]=value
                with self.assertRaises(ValueError): inspect(None,a)
    def test_rejects_component_and_missing_genome(self):
        a=fixture()
        a["data"]["balance"]["sixPoolGate"]["poolChecks"]["digest"]["residual"]=.1
        with self.assertRaises(ValueError): inspect(None,a)
        a=fixture()
        del a["data"]["world"]["creatures"][0]["genomeF64"]
        with self.assertRaises(ValueError): inspect(None,a)
    def test_rejects_consistent_but_changed_inherited_genome(self):
        a=fixture();b=copy.deepcopy(a)
        for row in (b["data"]["world"]["creatures"][0],b["data"]["life"]["lineage"]["a"]):
            row["genome"]["speed"]=1.2
            row["genomeF64"]=exact(row["genome"])
        with self.assertRaises(ValueError): inspect(a,b)
    def test_rejects_counter_and_policy(self):
        a=fixture();b=copy.deepcopy(a)
        a["data"]["life"]["births"]=1
        with self.assertRaises(ValueError): inspect(a,b)
        b["data"]["life"]["mode"]="pet"
        with self.assertRaises(ValueError): inspect(None,b)

    def test_multigeneration_requires_actual_new_events(self):
        a=fixture();b=copy.deepcopy(a)
        with self.assertRaises(ValueError): multigeneration_receipt(a,b)
        life=b["data"]["life"]
        life.update(births=2,deaths=1)
        life["lineage"]["b"]={"species_id":"neon_fish","generation":1,"parents":["a"],"born_at":1}
        with self.assertRaises(ValueError): multigeneration_receipt(a,b)
        life["lineage"]["c"]={"species_id":"neon_fish","generation":2,"parents":["b"],"born_at":2}
        self.assertEqual(multigeneration_receipt(a,b)["newMultigenerationDescendants"],1)
        prior=copy.deepcopy(a)
        prior["data"]["life"]["lineage"]["b"]=life["lineage"]["b"]
        with self.assertRaises(ValueError): multigeneration_receipt(prior,b)
