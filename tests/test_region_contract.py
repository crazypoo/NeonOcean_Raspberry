import json
import unittest
from pathlib import Path
from services.region_contract import LAYOUT, valid_layout, cell, membership

class RegionContractTest(unittest.TestCase):
    def test_layout_cross_language(self):
        script=(Path(__file__).resolve().parents[1]/"godot/core/region_index.gd").read_text()
        definition=script.split("static func layout()",1)[1].split("static func valid_layout",1)[0]
        actual=json.loads(definition.split("return ",1)[1].strip())
        self.assertEqual(actual,LAYOUT)
        self.assertTrue(valid_layout(json.loads(json.dumps(LAYOUT))))
        for key in LAYOUT:
            bad=dict(LAYOUT);bad[key]=True
            self.assertFalse(valid_layout(bad))
            bad[key]=LAYOUT[key]+1
            self.assertFalse(valid_layout(bad))

    def test_boundary(self):
        self.assertEqual(cell(-640,0),0)
        self.assertEqual(cell(1920,720),23)
        self.assertEqual(cell(319.99,239.99),2)
        self.assertEqual(cell(320,240),11)
        self.assertEqual(cell(-10000,10000),16)
        with self.assertRaises(ValueError): cell(float("nan"),0)

    def test_roundtrip_partition(self):
        for count in (100,200,500,1000):
            rows=[{"uuid":str(i),"pos":{"$vec2":[-640+i*97%2561,i*73%721]}} for i in range(count)]
            old=membership(rows)
            self.assertEqual(len(old),count)
            self.assertEqual(old,membership(json.loads(json.dumps(rows))))
            self.assertTrue(all(0<=v<24 for v in old.values()))
            # A moved individual changes exactly its own cell; no new UUID.
            rows[0]["pos"]["$vec2"]=[640,400]
            new=membership(rows)
            self.assertEqual(set(old),set(new))
            self.assertEqual([k for k in old if old[k]!=new[k]],["0"])
            with self.assertRaises(ValueError): membership(rows+[rows[0]])

class RegionRuntimeTest(unittest.TestCase):
    def test_runtime_cursor_roundtrip(self):
        from services.region_contract import valid_runtime, MAX_TICK
        for tick in (0,1,500,2**32+1,MAX_TICK):
            raw={"version":1,"tick":tick,"lastServiced":[tick-1]*24}
            self.assertTrue(valid_runtime(json.loads(json.dumps(raw))))
        for raw in (
            {"version":True,"tick":1,"lastServiced":[0]*24},
            {"version":1,"tick":1,"lastServiced":[1]*24},
            {"version":1,"tick":1,"lastServiced":[False]*24},
            {"version":1,"tick":1,"lastServiced":[-2]*24},
            {"version":1,"tick":1,"lastServiced":[0]*23},
            {"version":1,"tick":MAX_TICK+1,"lastServiced":[0]*24},
            {"version":1,"tick":1.5,"lastServiced":[0]*24},
        ):
            self.assertFalse(valid_runtime(raw))
