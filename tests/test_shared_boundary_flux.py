import unittest
from copy import deepcopy
from services.shared_boundary_flux import preview
from test_shared_transfer_lab import data,snapshot,REPO

class BoundaryFluxTests(unittest.TestCase):
    def pair(self):
        pair=[snapshot(data(False),1),snapshot(data(False),2)]
        for s in pair:
            d=s["data"];n=d["ecology"]["nutrients"]
            d["regionalEnvironment"]["waterColumn"]=[{"id":"surface","minDepth":0,"maxDepth":100,
                "nutrients":n,"horizontalWeights":[0.125]*8}]
        return pair

    def test_forward_reverse_and_step_cap_conserve_index_without_mutation(self):
        a,b=self.pair();before=deepcopy((a,b))
        for flow in (32,-32):
            result=preview(a,b,REPO,flow,1,now=1001)
            self.assertAlmostEqual(result["fraction"],.1)
            self.assertAlmostEqual(result["movedNutrientIndex"],a["data"]["ecology"]["nutrients"]*.125*.1)
            self.assertAlmostEqual(result["beforeTotal"],result["afterTotal"])
            self.assertFalse(result["settlementAllowed"])
            self.assertFalse(result["ecologyWrites"])
            self.assertEqual(result["direction"],"left_to_right" if flow>0 else "right_to_left")
            self.assertEqual((a,b),before)
        self.assertEqual(preview(a,b,REPO,0,1,now=1001)["movedNutrientIndex"],0)
        self.assertEqual(preview(a,b,REPO,100,20,now=1001)["fraction"],.1)

    def test_reject_incompatible_bands_invalid_weights_stale_and_protection(self):
        for change,reason in (
            (lambda d:d["regionalEnvironment"]["waterColumn"][0].update(maxDepth=101),"depth bands"),
            (lambda d:d["regionalEnvironment"]["waterColumn"][0].update(horizontalWeights=[.2]*8),"normalization"),
            (lambda d:d["life"].update(mode="pet"),"incompatible descriptor"),
            (lambda d:d["regionalEnvironment"]["waterColumn"][0].update(nutrients=0),"nutrient total"),
        ):
            a,b=self.pair();change(b["data"])
            with self.assertRaises(ValueError):
                preview(a,b,REPO,32,1,now=1001)
        a,b=self.pair()
        with self.assertRaisesRegex(ValueError,"stale snapshot"):
            preview(a,b,REPO,32,1,now=1200)
        with self.assertRaises(ValueError):
            preview(a,b,REPO,float("nan"),1,now=1001)
