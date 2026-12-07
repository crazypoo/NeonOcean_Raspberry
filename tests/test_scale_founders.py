import json
import unittest
from pathlib import Path
from services.scale_founders import plan, POLICY

class ScaleFoundersTest(unittest.TestCase):
    def test_all_catalog_presets(self):
        path=Path(__file__).resolve().parents[1]/"godot/data/ocean_catalog_v1.json"
        for b in json.loads(path.read_text())["biomes"]:
            seed=b["seedPopulation"]
            n=sum(seed.values())
            self.assertEqual(plan(seed,n)["population"],seed)
            for target in (n,80,81,100,200,300,500,1000):
                p=plan(seed,target)
                self.assertEqual(p,plan(dict(reversed(list(seed.items()))),target))
                if p["ready"]:
                    self.assertEqual(sum(p["population"].values()),target)
                    self.assertEqual(p["individualCount"]+p["proxyCount"],target)
                    for sid,c in p["population"].items():
                        self.assertGreaterEqual(c,seed[sid])
                        self.assertLessEqual(c,2*seed[sid])
                        if sid not in POLICY["expandable"]:
                            self.assertEqual(c,seed[sid])
                else:
                    self.assertEqual(p["population"],{})
                    self.assertIsNotNone(p["blockedReason"])
            self.assertEqual(plan(seed,200)["blockedReason"],"capacity_not_certified")
    def test_no_silent_shrink(self):
        seed={"shark":1,"coral":4}
        self.assertEqual(plan(seed,10)["blockedReason"],"resource_budget_insufficient")
        self.assertEqual(plan(seed,9)["population"],{"shark":1,"coral":8})
        self.assertEqual(plan(seed,200,240)["blockedReason"],"capacity_not_certified")
        self.assertEqual(plan(seed,9)["maxFeasibleInitial"],9)
        for value in (True,0,1001,1.5):
            with self.assertRaises(ValueError): plan(seed,value)

    def test_supported_scale_profile_is_explicit(self):
        seed={"neon_fish":5,"clownfish":5}
        result=plan(seed,20,200)
        self.assertTrue(result["ready"])
        self.assertEqual(result["runtimeLimit"],220)
        self.assertEqual(result["maxInitial"],200)
        self.assertEqual(sum(result["population"].values()),20)
        self.assertEqual(plan(seed,20,240)["blockedReason"],"capacity_not_certified")
