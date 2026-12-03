import unittest
from copy import deepcopy
from services.shared_boundary_flux import preview, prepare, cells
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


    def test_ledger_compatible_candidates_preserve_all_other_inventory(self):
        from services.shared_ledger_gate import require_inventory
        from services.shared_stock_plan import SCALE
        from services.shared_transfer_plan import hash_snapshot
        a,b=self.pair()
        # Nonuniform facing cells exercise exact spatial conservation.
        a["data"]["regionalEnvironment"]["waterColumn"][0]["horizontalWeights"]=[0.05]*7+[0.65]
        b["data"]["regionalEnvironment"]["waterColumn"][0]["horizontalWeights"]=[0.30]+[0.1]*7
        before=deepcopy((a,b))
        for flow in (32,-32,0):
            result=prepare(a,b,REPO,flow,1,now=1001)
            self.assertFalse(result["applyAllowed"])
            self.assertFalse(result["nativeRestoreVerified"])
            self.assertFalse(result["ecologyWrites"])
            self.assertAlmostEqual(result["movedMineralMass"],result["movedNutrientIndex"]/SCALE)
            for label,opening in (("left",a),("right",b)):
                current=result[label+"After"]
                require_inventory(current)
                self.assertEqual(hash_snapshot(current),result[label+"AfterDigest"])
                self.assertEqual(current["world"],opening["data"]["world"])
                self.assertEqual(current["life"],opening["data"]["life"])
                for key in ("stocks","resourceLedger","bodyShadow","bodyShadowMasses"):
                    self.assertEqual(current["balance"][key],opening["data"]["balance"][key])
                self.assertEqual(current["ecology"]["detritus"],opening["data"]["ecology"]["detritus"])
                _,grid=cells({"data":current})
                for row,wanted in zip(grid,result[label+"Cells"]):
                    for actual,expected in zip(row,wanted):
                        self.assertAlmostEqual(actual,expected)
                if flow==0: self.assertEqual(current,opening["data"])
            before_total=sum(s["data"]["balance"]["sixPoolGate"]["current"] for s in (a,b))
            after_total=sum(result[label+"After"]["balance"]["sixPoolGate"]["current"] for label in ("left","right"))
            self.assertAlmostEqual(before_total,after_total)
            self.assertEqual((a,b),before)


    def test_local_flux_rechecks_current_seam_and_depth(self):
        from services.shared_boundary_flux import local_candidate
        from services.shared_ledger_gate import require_inventory
        a,b=self.pair()
        before=deepcopy((a,b))
        p=preview(a,b,REPO,32,1,now=1001)
        rows=[{"id":"surface","minDepth":0,"maxDepth":100,"amount":p["bands"][0]["amount"]}]
        for direction,snapshot in (("debit",a),("credit",b)):
            result=local_candidate(snapshot["data"],rows,source_index=0,direction=direction)
            require_inventory(result["data"])
            self.assertFalse(result["ecologyWrites"])
            paired=prepare(a,b,REPO,32,1,now=1001)
            self.assertEqual(result["data"],paired["leftAfter" if direction=="debit" else "rightAfter"])
        moved=deepcopy(a["data"])
        moved["regionalEnvironment"]["waterColumn"][0]["horizontalWeights"]=[1.,0.,0.,0.,0.,0.,0.,0.]
        with self.assertRaisesRegex(ValueError,"donor cell fraction"):
            local_candidate(moved,rows,source_index=0,direction="debit")
        altered=deepcopy(rows);altered[0]["maxDepth"]=101
        with self.assertRaisesRegex(ValueError,"band binding"):
            local_candidate(b["data"],altered,source_index=0,direction="credit")
        self.assertEqual((a,b),before)
