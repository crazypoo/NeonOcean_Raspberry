import copy
import unittest
from services import shared_stock_plan as stock


def fixture(krill=100, used=0):
    inventory = dict.fromkeys(stock.STOCKS, 0.0)
    inventory["krill"] = krill
    r = dict.fromkeys(stock.RESOURCE, 0.0)
    r["stockOpening"] = krill
    m = dict.fromkeys(stock.MATERIAL, 0.0)
    m["totalOpening"] = krill
    return {"life": {"mode": "natural"},
            "world": {"creatures": []},
            "ecology": {"environment_enabled": True, "clock": 3600, "nutrients": 0, "detritus": []},
            "balance": {"boundaryMode": "open", "sixPoolGate": {"mode": "parallel_calibration"},
                        "stocks": inventory, "resourceLedger": r, "materialLedger": m,
                        "stockImported": 0, "importWindow": 1, "importUsed": used}}


def claim(char, amount, kind="krill"):
    return {"id": char*64, "stock": kind, "amount": amount}


class SharedStockPlanTests(unittest.TestCase):
    def test_competition_order_and_conservation(self):
        a, b = fixture(100), fixture(20)
        original = copy.deepcopy((a,b))
        requests = [claim("b", 70), claim("a", 60)]
        out = stock.batch(a,b,requests)
        self.assertEqual(out, stock.batch(a,b,list(reversed(requests))))
        self.assertEqual(out["moved"], 60)
        self.assertEqual(out["receipts"][1]["reason"], "insufficient_source")
        self.assertEqual(out["sourceAfter"]["balance"]["stocks"]["krill"], 40)
        self.assertEqual(out["targetAfter"]["balance"]["stocks"]["krill"], 80)
        self.assertEqual(out["sourceAfter"]["balance"]["materialLedger"]["externalOutput"], 60)
        self.assertEqual(out["targetAfter"]["balance"]["materialLedger"]["externalInput"], 60)
        self.assertFalse(out["consumptionApplied"])
        self.assertFalse(out["ecologyWrites"])
        self.assertEqual((a,b),original)

    def test_target_capacity_and_import_budget(self):
        a,b = fixture(100),fixture(980)
        rejected = stock.batch(a,b,[claim("a",21)])
        self.assertEqual(rejected["receipts"][0]["reason"],"target_capacity")
        self.assertEqual(rejected["sourceAfter"],a)
        self.assertEqual(rejected["targetAfter"],b)
        b = fixture(0,3595)
        out = stock.batch(a,b,[claim("a",6),claim("b",5)])
        self.assertEqual(out["receipts"][0]["reason"],"import_budget")
        self.assertEqual(out["moved"],5)
        self.assertEqual(out["targetAfter"]["balance"]["importUsed"],3600)

    def test_invalid_requests_and_corrupt_opening(self):
        a,b = fixture(),fixture(0)
        for requests in ([claim("a",10),claim("a",10)], [claim("a",float("nan"))],
                         [claim("a",10,"benthos")], [claim("a",True)]):
            with self.assertRaises(ValueError):
                stock.batch(a,b,requests)
        a["balance"]["materialLedger"]["totalOpening"] += 1
        with self.assertRaisesRegex(ValueError,"conservation"):
            stock.batch(a,b,[claim("a",10)])

    def test_window_and_policy(self):
        a,b = fixture(),fixture(0,3599)
        b["ecology"]["clock"] = 7200
        out = stock.batch(a,b,[claim("a",10)])
        self.assertEqual(out["targetAfter"]["balance"]["importWindow"],2)
        self.assertEqual(out["targetAfter"]["balance"]["importUsed"],10)
        b["balance"]["importWindow"] = 3
        with self.assertRaisesRegex(ValueError,"window"):
            stock.batch(a,b,[claim("a",10)])
        b["balance"]["importWindow"] = 2
        b["life"]["mode"] = "pet"
        with self.assertRaisesRegex(ValueError,"policy"):
            stock.batch(a,b,[claim("a",10)])
