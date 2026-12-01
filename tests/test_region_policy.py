"""Independent reference checks and golden inputs shared with Godot.
These tests do not execute GDScript or replace native ecological validation.
"""
import json
import math
import random
import unittest
from pathlib import Path

def allocate(stock, demand, weights):
    supply=max(0.0,stock-35.0)
    total_demand=math.fsum(demand)
    covered=min(supply,total_demand)
    available=max(0.0,supply-covered)
    weight=math.fsum(weights)
    existing=[covered*d/total_demand if total_demand else 0.0 for d in demand]
    surplus=[available*w/weight if weight else 0.0 for w in weights]
    return [a+b for a,b in zip(existing,surplus)],surplus

class RegionPolicyReferenceTest(unittest.TestCase):
    def test_shared_golden_cases(self):
        path=Path(__file__).resolve().parents[1]/"godot/data/scale_region_policy_fixture.json"
        fixture=json.loads(path.read_text())
        self.assertEqual(fixture["version"],1)
        for case in fixture["cases"]:
            with self.subTest(case=case["id"]):
                allowance,surplus=allocate(case["stock"],case["demand"],case["weights"])
                self.assertEqual(allowance,case["allowance"])
                self.assertEqual(surplus,case["surplus"])

    def test_10000_regional_resource_budgets(self):
        rng=random.Random(731)
        for _ in range(10000):
            stock=rng.uniform(0,1000)
            demand=[rng.uniform(0,40) for _ in range(24)]
            weights=[rng.choice((0.0,rng.random())) for _ in range(24)]
            allowance,surplus=allocate(stock,demand,weights)
            cap=max(0,stock-35)
            self.assertLessEqual(math.fsum(allowance),cap+1e-9)
            self.assertLessEqual(math.fsum(surplus),max(0,cap-math.fsum(demand))+1e-9)
            if math.fsum(demand)>=cap:
                self.assertEqual(math.fsum(surplus),0.0)
            for a,s,w in zip(allowance,surplus,weights):
                self.assertGreaterEqual(a,s)
                self.assertGreaterEqual(s,0.0)
                if w==0:
                    self.assertEqual(s,0.0)

if __name__=="__main__":
    unittest.main()
