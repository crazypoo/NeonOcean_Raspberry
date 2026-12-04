import copy
import unittest
from services import shared_feeding_plan as feeding, shared_stock_plan as stock
from test_shared_stock_plan import fixture, claim

UID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


def pair():
    a, b = fixture(100), fixture(20)
    a["world"]["installed_specs"] = {}
    b["world"]["installed_specs"] = {}
    b["life"]["lineage"] = {UID: {"uuid": UID}}
    b["world"]["creatures"] = [{"uuid": UID, "spec": {"id": "blue_whale", "metabolism": {"assimilation": .75}},
        "stage": "adult", "protected": False, "action": "feed", "health": 90, "satiety": 60,
        "structural_mass": 64, "digest": 10, "digest_mass": 2, "gut_waste": 3}]
    b["balance"]["consumed"] = 0
    b["balance"]["materialLedger"].update(digestOpening=2, gutOpening=3, totalOpening=25)
    return a,b


class SharedFeedingPlanTests(unittest.TestCase):
    def test_live_adult_demand_matches_local_feeding_pass(self):
        _,b=pair()
        b["life"]["lineage"][UID]["species_id"]="blue_whale"
        c=b["world"]["creatures"][0]
        c["digest"]=.5
        original=copy.deepcopy(b)
        self.assertEqual(feeding.live_stock_demand(b),{"phyto":0.,"zoo":0.,"krill":2.})
        self.assertEqual(feeding.live_stock_targets(b),{"phyto":25.,"zoo":25.,"krill":37.})
        self.assertEqual(b,original)
        for edit in ({"stage":"juvenile"},{"protected":True},{"satiety":88},{"digest":2.5},{"brooding":True}):
            x=copy.deepcopy(original);x["world"]["creatures"][0].update(edit)
            self.assertEqual(feeding.live_stock_targets(x)["krill"],25.)
        b["world"]["installed_specs"]["blue_whale"]={}
        self.assertEqual(feeding.live_stock_targets(b)["krill"],25.)
        b=copy.deepcopy(original)
        b["world"]["creatures"][0]["spec"]["id"]="humpback_whale"
        b["life"]["lineage"][UID]["species_id"]="humpback_whale"
        self.assertAlmostEqual(feeding.live_stock_demand(b)["krill"],2./3.)
        self.assertAlmostEqual(feeding.live_stock_demand(b)["zoo"],2./3.)
        b["world"]["creatures"][0]["structural_mass"]=1e6
        self.assertEqual(feeding.live_stock_targets(b)["krill"],50.)

    def test_live_stock_invitation_rechecks_demand_without_changing_physiology(self):
        from services import shared_resource_auto as auto, shared_resource_v2 as resource
        _,b=pair()
        b["life"]["lineage"][UID]["species_id"]="blue_whale"
        b["world"]["creatures"][0]["digest"]=.5
        b["balance"]["stocks"]["krill"]+=5
        b["balance"]["resourceLedger"]["stockOpening"]+=5
        b["balance"]["materialLedger"]["totalOpening"]+=5
        before=copy.deepcopy(b)
        rows=auto.choose(b,{"phyto":0,"zoo":0,"krill":100},"a"*64)
        self.assertEqual(rows,[{"id":"a"*64,"stock":"krill","amount":4.}])
        body={"kind":"stock","autoStock":True,"rows":rows,"mass":4.,"sourceIndex":0}
        resource.check_auto_policy(b,body,"admission")
        self.assertEqual(b,before)
        b["world"]["creatures"][0]["satiety"]=100
        with self.assertRaisesRegex(ValueError,"target demand"):
            resource.check_auto_policy(b,body,"admission")
        self.assertIsNone(auto.choose(b,{"phyto":0,"zoo":0,"krill":100},"b"*64))
        # Already-debited escrow is independent of later hunger changes.
        resource.check_auto_policy(b,body,"credit")
        self.assertEqual(b["world"]["creatures"][0]["satiety"],100)
        self.assertEqual(b["balance"]["stocks"]["krill"],25.)

    def test_conserved_transfer_and_ingestion(self):
        a,b = pair()
        before = copy.deepcopy((a,b))
        p = feeding.feed(a,b,UID,claim("a",4))
        x,y = p["sourceAfter"],p["targetAfter"]
        self.assertEqual(x["balance"]["stocks"]["krill"],96)
        self.assertEqual(y["balance"]["stocks"]["krill"],20)
        c = y["world"]["creatures"][0]
        self.assertEqual((c["digest"],c["digest_mass"],c["gut_waste"]),(13,5,4))
        self.assertEqual(y["balance"]["consumed"],4)
        self.assertEqual(y["balance"]["materialLedger"]["externalInput"],4)
        self.assertEqual(x["balance"]["materialLedger"]["externalOutput"],4)
        self.assertEqual(y["balance"]["resourceLedger"]["stockAdded"],4)
        self.assertEqual(y["balance"]["resourceLedger"]["stockRemoved"],4)
        self.assertEqual(stock.reconcile(a)+stock.reconcile(b),stock.reconcile(x)+stock.reconcile(y))
        self.assertFalse(p["applyAllowed"])
        self.assertFalse(p["consumptionApplied"])
        self.assertEqual((a,b),before)

    def test_species_policy_and_duplicate_owner(self):
        for edit in ({"stage":"juvenile"},{"protected":True},{"satiety":80},{"spec":{"id":"orca"}}):
            a,b = pair()
            b["world"]["creatures"][0].update(edit)
            with self.assertRaisesRegex(ValueError,"ineligible"):
                feeding.feed(a,b,UID,claim("a",4))
        a,b = pair()
        a["world"]["creatures"].append(copy.deepcopy(b["world"]["creatures"][0]))
        a["balance"]["materialLedger"].update(digestOpening=2,gutOpening=3,totalOpening=105)
        with self.assertRaisesRegex(ValueError,"owner conflict"):
            feeding.feed(a,b,UID,claim("a",4))

    def test_reject_overflow_and_no_double_input(self):
        a,b = pair()
        b["world"]["creatures"][0]["gut_waste"] = 25
        b["balance"]["materialLedger"].update(gutOpening=25,totalOpening=47)
        with self.assertRaisesRegex(ValueError,"reserve capacity"):
            feeding.feed(a,b,UID,claim("a",4))
        a,b = pair()
        b["world"]["creatures"][0]["digest"] = 99
        p = feeding.feed(a,b,UID,claim("a",4))
        self.assertEqual(p["receipt"]["assimilated"],1)
        self.assertEqual(p["receipt"]["gut"],3)
        self.assertEqual(p["targetAfter"]["balance"]["materialLedger"]["externalInput"],4)

    def test_source_budget_and_inactive_lineage(self):
        a,b = pair()
        b["balance"]["importUsed"] = 3599
        with self.assertRaisesRegex(ValueError,"import_budget"):
            feeding.feed(a,b,UID,claim("a",4))
        a,b = pair()
        b["life"]["lineage"][UID]["death_at"] = 5
        with self.assertRaisesRegex(ValueError,"inactive"):
            feeding.feed(a,b,UID,claim("a",4))


    def test_actual_supply_is_bounded_by_native_demand_without_ingestion(self):
        a,b=pair()
        b["world"]["creatures"][0]["digest"]=.5
        before=copy.deepcopy((a,b))
        row=feeding.supply_request(a,b,UID,"a"*64)
        self.assertEqual(row,claim("a",2))
        self.assertEqual((a,b),before)
        out=stock.batch(a,b,[row])
        self.assertEqual(out["targetAfter"]["balance"]["stocks"]["krill"],22)
        self.assertEqual(out["targetAfter"]["world"],b["world"])
        for edit in ({"digest":2.5},{"protected":True},{"satiety":80}):
            x,y=copy.deepcopy(before)
            y["world"]["creatures"][0].update(edit)
            with self.assertRaises(ValueError): feeding.supply_request(x,y,UID,"a"*64)


    def test_native_optional_digest_index_defaults_to_zero(self):
        a,b=pair()
        whale=b["world"]["creatures"][0]
        whale.pop("digest")
        before=copy.deepcopy((a,b))
        # A native founder can omit the index entirely. Compare exactly
        # with the explicit-zero form without inventing reserve mass.
        explicit=copy.deepcopy(b)
        explicit["world"]["creatures"][0]["digest"]=0.0
        self.assertEqual(feeding.supply_request(a,b,UID,"a"*64),claim("a",2.5))
        self.assertEqual(feeding.supply_request(a,b,UID,"a"*64),
                         feeding.supply_request(a,explicit,UID,"a"*64))
        self.assertEqual(feeding.feed(a,b,UID,claim("a",4)),
                         feeding.feed(a,explicit,UID,claim("a",4)))
        self.assertEqual((a,b),before)
        for bad in (None,True,float("nan"),-1,101):
            whale["digest"]=bad
            with self.assertRaises(ValueError):
                feeding.supply_request(a,b,UID,"a"*64)

    def test_supply_uses_remaining_import_window_without_reopening_it(self):
        a,b=pair()
        b["world"]["creatures"][0]["digest"]=.5
        b["balance"]["importUsed"]=3599.25
        before=copy.deepcopy((a,b))
        row=feeding.supply_request(a,b,UID,"a"*64)
        self.assertEqual(row,claim("a",.75))
        out=stock.batch(a,b,[row])
        self.assertTrue(out["receipts"][0]["accepted"])
        self.assertEqual(out["targetAfter"]["balance"]["importUsed"],3600)
        self.assertEqual(out["targetAfter"]["world"],b["world"])
        self.assertEqual((a,b),before)
        b["balance"]["importUsed"]=3600
        with self.assertRaises(ValueError):
            feeding.supply_request(a,b,UID,"a"*64)
        # A genuine next simulated hour can use a fresh import budget;
        # a malformed or future saved window must never be reset silently.
        b["ecology"]["clock"]=(b["balance"]["importWindow"]+1)*3600
        self.assertEqual(feeding.supply_request(a,b,UID,"a"*64),claim("a",2))
        for bad in (True,-1,3,0.5,float("nan")):
            b["balance"]["importWindow"]=bad
            with self.assertRaises(ValueError):
                feeding.supply_request(a,b,UID,"a"*64)

