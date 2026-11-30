import copy
import json
import unittest
from deployment.perf_report import PREFIX, compare, parse_log, validate


def sample():
    return {"schemaVersion": 1, "kind": "headless-tick", "seed": 17, "ticks": 3600,
            "initialSpecies": {"fish": 100}, "resourceHashes": {str(i): "a"*64 for i in range(3)},
            "backend": "gdscript", "extended": False, "decisionInterval": 3, "parallel": False,
            "indexedNeighborsRequested": False, "indexedNeighborsEnabled": False, "indexedNeighborTicks": 0, "indexFixture": False, "elapsedMs": 6000, "tickUs": {"p50": 100, "p95": 200, "p99": 300, "max": 400},
            "passed": True}


class PerfReportTests(unittest.TestCase):
    def test_log_and_errors(self):
        line = PREFIX + json.dumps(sample())
        self.assertEqual(parse_log("header\n"+line), sample())
        for log in ("", line+"\n"+line, line+"\nSCRIPT ERROR: fail"):
            with self.assertRaises(ValueError):
                parse_log(log)

    def test_invalid(self):
        for change in ({"passed": False}, {"initialSpecies": {"fish": 99}}, {"resourceHashes": {}},
                       {"tickUs": {"p50": 100, "p95": 90, "p99": 300, "max": 400}},
                       {"elapsedMs": float("nan")}):
            with self.assertRaises(ValueError):
                validate(dict(sample(), **change))

    def test_index_evidence(self):
        with self.assertRaises(ValueError):
            validate(dict(sample(), indexedNeighborTicks=1))
        with self.assertRaises(ValueError):
            validate(dict(sample(), indexFixture=True, indexedNeighborsRequested=True))
        self.assertEqual(validate(dict(sample(), indexFixture=True, indexedNeighborsRequested=True,
                                       indexedNeighborsEnabled=True, indexedNeighborTicks=3600))["indexedNeighborTicks"], 3600)

    def test_comparison(self):
        a = sample()
        b = copy.deepcopy(a)
        b["tickUs"]["p95"] = 230
        self.assertFalse(compare(a, b)["passed"])
        self.assertTrue(compare(a, b, 20)["passed"])
        b["decisionInterval"] = 4
        with self.assertRaises(ValueError):
            compare(a, b)


if __name__ == "__main__":
    unittest.main()
