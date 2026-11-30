import json,re,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]/"godot"
class DietAudit(unittest.TestCase):
    def test_exact_edge_coverage(self):
        graph=json.loads(re.search(r"const DIET := (\{[\s\S]*?\n\})",(ROOT/"core/food_web.gd").read_text()).group(1))
        audit=json.loads((ROOT/"data/diet_edge_audit_v1.json").read_text())
        edges=audit["edges"]
        self.assertEqual(len(edges),1813)
        self.assertEqual(len({(r["predator"],r["prey"]) for r in edges}),1813)
        self.assertEqual({(r["predator"],r["prey"]) for r in edges},{(p,q) for p,qs in graph.items() for q in qs})
        verified=[r for r in edges if r["evidence"]=="species_evidence"]
        self.assertEqual(len(verified),24)
        self.assertTrue(all(r["review"]=="source_context_verified" and r["source"].startswith("https://") for r in verified))
        self.assertTrue(all(r["review"]=="unverified_pair" and r["source"] is None for r in edges if r["evidence"]!="species_evidence"))
    def test_stock_ids(self):
        specs=json.loads((ROOT/"data/species.json").read_text())
        stocks=json.loads(re.search(r"const BUILTIN_STOCKS=(\{[\s\S]*?\n\})",(ROOT/"core/ecobalance.gd").read_text()).group(1))
        self.assertEqual(set(stocks),{s["id"] for s in specs})
        self.assertTrue(all(set(v)<={"phyto","zoo","krill","seaweed","forage","benthos"} for v in stocks.values()))
