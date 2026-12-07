import json
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch
from services import capacity_contract as capacity

class CapacityContractTests(unittest.TestCase):
    def test_reservation_boundaries(self):
        for live,reserved,lineage,expected in [(0,0,0,100),(99,1,99,0),(100,0,100,0),(50,10,4090,0),(50,5,4090,1),(101,0,101,0),(-1,0,0,0)]:
            self.assertEqual(capacity.available(live,reserved,lineage),expected)

    def test_cross_language_constants(self):
        root=Path(__file__).resolve().parents[1]
        script=(root/"godot/core/capacity_contract.gd").read_text()
        native=(root/"native/capacity_limits.h").read_text()
        for field in ("RELEASE_RESIDENTS","RELEASE_FOOD","LINEAGE","FAVORITES","SUGGESTED_INITIAL","NATIVE_EXPLORATION_MAX"):
            self.assertEqual(int(re.search(r"const "+field+r":=(\d+)",script).group(1)),getattr(capacity,field))
        for field,value in (("initial_capacity",capacity.RELEASE_RESIDENTS),("capacity",capacity.NATIVE_EXPLORATION_MAX),("initial_food_capacity",capacity.RELEASE_FOOD),("lineage_capacity",capacity.LINEAGE)):
            self.assertEqual(int(re.search(r"constexpr int "+field+r"=(\d+);",native).group(1)),value)

    def test_atomic_admission_budget(self):
        self.assertFalse(capacity.admits(99,1,99))
        self.assertTrue(capacity.admits(99,1,99,credit=1))
        self.assertFalse(capacity.admits(100,0,100))
        self.assertFalse(capacity.admits(90,0,4096))
        self.assertTrue(capacity.admits(90,0,4096,lineage_increment=0))
        self.assertFalse(capacity.admits(90,1,4096,lineage_increment=0))
        self.assertFalse(capacity.admits(99,1,99,credit=2))

    def test_wire_counts_without_grant(self):
        for n in (100,200,300,500,1000):
            self.assertEqual(json.loads(json.dumps({"nativeExplorationMax":n}))["nativeExplorationMax"],n)
        self.assertEqual(capacity.RELEASE_RESIDENTS,100)

    def test_explicit_scale_profiles_are_bounded_and_opt_in(self):
        self.assertEqual(capacity.runtime_limit(100),100)
        self.assertEqual(capacity.runtime_limit(200),220)
        self.assertEqual(capacity.runtime_limit(300),320)
        self.assertEqual(capacity.runtime_limit(500),520)
        self.assertEqual(capacity.runtime_limit(1000),1000)
        self.assertEqual(capacity.runtime_limit(240),100)
        self.assertEqual(capacity.available(200,0,200,capacity.runtime_limit(200)),20)
        self.assertTrue(capacity.admits(219,0,219,limit=capacity.runtime_limit(200)))
        self.assertFalse(capacity.admits(220,0,220,limit=capacity.runtime_limit(200)))

    def test_environment_profile_flows_into_default_admission(self):
        with patch.dict(os.environ, {"NEONOCEAN_SCALE_POPULATION": "200"}):
            self.assertEqual(capacity.available(219, 0, 219), 1)
            self.assertTrue(capacity.admits(219, 0, 219))
            self.assertFalse(capacity.admits(220, 0, 220))

    def test_world_snapshot_profile_overrides_process_default(self):
        snapshot = {"bootstrap": {"config": {"worldCapacity": 200}}}
        with patch.dict(os.environ, {"NEONOCEAN_SCALE_POPULATION": "100"}):
            self.assertEqual(capacity.world_limit(snapshot), 220)
            self.assertEqual(capacity.world_limit({"bootstrap": {"runtimeCapacity": 300}}), 320)
        with self.assertRaisesRegex(ValueError, "world capacity profile"):
            capacity.world_limit({"bootstrap": {"config": {"worldCapacity": 240}}})
        with self.assertRaisesRegex(ValueError, "world capacity mismatch"):
            capacity.world_limit({"bootstrap": {"config": {"worldCapacity": 200}, "runtimeCapacity": 300}})
