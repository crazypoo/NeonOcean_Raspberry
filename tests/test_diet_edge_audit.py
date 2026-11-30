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
        self.assertEqual(len(verified),64)
        self.assertTrue(all(r["review"]=="source_context_verified" and r["source"].startswith("https://") for r in verified))
        self.assertTrue(all(r["review"]=="unverified_pair" and r["source"] is None for r in edges if r["evidence"]!="species_evidence"))
        catalog=json.loads((ROOT/"data/ocean_catalog_v1.json").read_text())["species"]
        for row in verified:
            for key in ("predator","prey"):
                self.assertEqual(catalog[row[key]]["identity"],"species",row)
                self.assertTrue(catalog[row[key]]["scientificName"],row)
        self.assertEqual(sum(r["evidence"]=="functional_group" for r in edges),149)
        self.assertEqual(sum(r["evidence"]=="game_approximation" for r in edges),1600)
        by_pair={(r["predator"],r["prey"]):r for r in verified}
        regions=json.loads(re.search(r"const REGIONS := (\{[\s\S]*?\n\})",(ROOT/"core/food_web.gd").read_text()).group(1))
        for row in edges:
            shared=sorted(k for k,ids in regions.items() if row["predator"] in ids and row["prey"] in ids)
            self.assertEqual(row["sharedModelBiomes"],shared,row)
        self.assertEqual(sum(bool(r["sharedModelBiomes"]) for r in edges),450)
        self.assertEqual(sum(not r["sharedModelBiomes"] for r in verified),16)
        for predator,preys in {"atlantic_cod":["capelin","arctic_cod","atlantic_herring","northern_shrimp"],"bowhead_whale":["arctic_copepod"],"emperor_penguin":["crystal_krill"]}.items():
            for prey in preys:
                self.assertTrue(by_pair[predator,prey]["scope"])

        for predator,preys in {"orca":["atlantic_herring","atlantic_mackerel","harbor_porpoise","gray_seal","pacific_halibut"],"greenland_shark":["atlantic_cod","harp_seal","arctic_cod","ringed_seal","bearded_seal","hooded_seal","haddock"],"emperor_penguin":["antarctic_krill","antarctic_squid"],"chinstrap_penguin":["antarctic_krill"],"gentoo_penguin":["antarctic_krill","antarctic_silverfish"]}.items():
            for prey in preys:
                self.assertTrue(by_pair[predator,prey]["scope"])
        self.assertIn("scavenged",by_pair["greenland_shark","ringed_seal"]["scope"])

        for predator,preys in {"harp_seal":["atlantic_herring","arctic_cod","capelin","atlantic_cod"],"orca":["harp_seal"],"gray_seal":["atlantic_herring","capelin","atlantic_cod"],"atlantic_bluefin_tuna":["atlantic_herring","atlantic_mackerel","capelin"],"california_sea_lion":["pacific_sardine"]}.items():
            for prey in preys:
                self.assertTrue(by_pair[predator,prey]["scope"])

    def test_stock_ids(self):
        specs=json.loads((ROOT/"data/species.json").read_text())
        stocks=json.loads(re.search(r"const BUILTIN_STOCKS=(\{[\s\S]*?\n\})",(ROOT/"core/ecobalance.gd").read_text()).group(1))
        self.assertEqual(set(stocks),{s["id"] for s in specs})
        self.assertTrue(all(set(v)<={"phyto","zoo","krill","seaweed","forage","benthos"} for v in stocks.values()))
