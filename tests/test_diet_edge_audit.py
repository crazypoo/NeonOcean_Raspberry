import json,re,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]/"godot"
class DietAudit(unittest.TestCase):
    def test_exact_edge_coverage(self):
        graph=json.loads(re.search(r"const DIET := (\{[\s\S]*?\n\})",(ROOT/"core/food_web.gd").read_text()).group(1))
        audit=json.loads((ROOT/"data/diet_edge_audit_v1.json").read_text())
        edges=audit["edges"]
        self.assertEqual(len(edges),1814)
        self.assertEqual(sum(r.get("origin","original")=="original" for r in edges),1813)
        self.assertEqual(sum(r.get("origin")=="added" for r in edges),1)
        active=[r for r in edges if r.get("runtimeStatus","active")=="active"]
        self.assertEqual(len(active),1750)
        self.assertEqual(len({(r["predator"],r["prey"]) for r in edges}),1814)
        self.assertEqual({(r["predator"],r["prey"]) for r in active},{(p,q) for p,qs in graph.items() for q in qs})
        verified=[r for r in edges if r["evidence"]=="species_evidence"]
        self.assertEqual(len(verified),72)
        self.assertTrue(all(r["review"]=="source_context_verified" and r["source"].startswith("https://") for r in verified))
        self.assertTrue(all(r["review"] in {"unverified_pair","local_context_reviewed_proxy"} and r["source"] is None for r in edges if r["evidence"]!="species_evidence" and r.get("runtimeStatus")!="removed" and r.get("origin")!="added" and r["review"]!="source_group_verified"))
        catalog=json.loads((ROOT/"data/ocean_catalog_v1.json").read_text())["species"]
        for row in verified:
            for key in ("predator","prey"):
                self.assertEqual(catalog[row[key]]["identity"],"species",row)
                self.assertTrue(catalog[row[key]]["scientificName"],row)
        self.assertEqual(sum(r["evidence"]=="functional_group" for r in edges),397)
        self.assertEqual(sum(r["evidence"]=="game_approximation" for r in edges),1281)
        removed=[r for r in edges if r.get("runtimeStatus")=="removed"]
        expected_removed={("crown_of_thorns","cold_water_coral"),("sperm_whale","powder_blue_tang")}
        polar={"greenland_shark","beluga","narwhal","emperor_penguin","adelie_penguin","chinstrap_penguin","gentoo_penguin","leopard_seal","southern_elephant_seal"}
        reef={"seychelles_anemonefish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","longnose_butterflyfish","queen_angelfish","stoplight_parrotfish"}
        expected_removed|={(r["predator"],r["prey"]) for r in edges if r["predator"] in polar and r["prey"] in reef}
        additional={"sperm_whale":["seychelles_anemonefish","regal_angelfish","moorish_idol","humphead_wrasse","longnose_butterflyfish","queen_angelfish","stoplight_parrotfish"],"humpback_whale":["seychelles_anemonefish"],"walrus":["queen_conch","giant_clam"],"sea_otter":["queen_conch","giant_clam"],"whale_shark":["arctic_copepod","antarctic_krill","crystal_krill"],"reef_manta_ray":["arctic_copepod","antarctic_krill","crystal_krill"],"oceanic_manta":["arctic_copepod","antarctic_krill","crystal_krill"],"north_atlantic_right_whale":["antarctic_krill","crystal_krill"],"bowhead_whale":["antarctic_krill","crystal_krill"]}
        expected_removed|={(p,q) for p,qs in additional.items() for q in qs}
        self.assertEqual({(r["predator"],r["prey"]) for r in removed},expected_removed)
        self.assertTrue(all(q not in graph[p] for p,qs in additional.items() for q in qs))
        for row in removed:
            if row["prey"] in additional.get(row["predator"],[]):
                self.assertEqual(row["reviewedAt"],"2026-11-30")
                self.assertIn(row["conflictRule"],{"deep_whale_vs_reef","benthic_predator_vs_tropical_mollusc","filter_feeder_vs_polar_range"})
                self.assertFalse(row["sharedModelBiomes"])
        supported_groups=[r for r in edges if r["review"]=="source_group_verified"]
        self.assertEqual(len(supported_groups),311)
        self.assertTrue(all(r["evidence"]=="functional_group" and r["source"].startswith("https://") and r["scope"] for r in supported_groups))
        for q in ("ringed_seal","bearded_seal","harp_seal","hooded_seal"):
            row=next(r for r in edges if r["predator"]=="greenland_shark" and r["prey"]==q)
            self.assertEqual(row["feedingEvidenceMode"],"consumption_origin_unresolved")
            self.assertIn(q,graph["greenland_shark"])
        for row in removed:
            if row["predator"] in polar and row["prey"] in reef:
                self.assertEqual(row["reviewedAt"],"2026-11-30")
                self.assertEqual(row["conflictRule"],"polar_foraging_vs_tropical_reef")
                self.assertFalse(row["sharedModelBiomes"])
        self.assertTrue(all(q not in reef for p in polar for q in graph[p]))
        self.assertTrue(all(r["evidence"]=="unsupported" and r["review"]=="model_conflict_adjudicated" and r["source"].startswith("https://") and r["supportingSource"].startswith("https://") for r in removed))
        self.assertEqual(sum(r["evidence"]=="unsupported" for r in edges),64)
        added=next(r for r in edges if r.get("origin")=="added")
        self.assertEqual((added["predator"],added["prey"],added["evidence"],added["review"]),("humphead_wrasse","crown_of_thorns","functional_group","source_group_verified"))
        self.assertIn("indian_reef",added["sharedModelBiomes"])
        self.assertTrue(added["source"].startswith("https://"))
        by_pair={(r["predator"],r["prey"]):r for r in verified}
        regions=json.loads(re.search(r"const REGIONS := (\{[\s\S]*?\n\})",(ROOT/"core/food_web.gd").read_text()).group(1))
        for row in edges:
            shared=sorted(k for k,ids in regions.items() if row["predator"] in ids and row["prey"] in ids)
            self.assertEqual(row["sharedModelBiomes"],shared,row)
        self.assertEqual(sum(bool(r["sharedModelBiomes"]) for r in active),500)
        self.assertEqual(sum(not r["sharedModelBiomes"] for r in verified),0)
        for predator,preys in {"atlantic_cod":["capelin","arctic_cod","atlantic_herring","northern_shrimp"],"bowhead_whale":["arctic_copepod"],"emperor_penguin":["crystal_krill"]}.items():
            for prey in preys:
                self.assertTrue(by_pair[predator,prey]["scope"])

        for predator,preys in {"orca":["atlantic_herring","atlantic_mackerel","harbor_porpoise","gray_seal","pacific_halibut"],"greenland_shark":["atlantic_cod","harp_seal","arctic_cod","ringed_seal","bearded_seal","hooded_seal","haddock"],"emperor_penguin":["antarctic_krill","antarctic_squid"],"chinstrap_penguin":["antarctic_krill"],"gentoo_penguin":["antarctic_krill","antarctic_silverfish"]}.items():
            for prey in preys:
                self.assertTrue(by_pair[predator,prey]["scope"])
        self.assertIn("scavenged",by_pair["greenland_shark","ringed_seal"]["scope"])
        for predator,preys in {"humpback_whale":["antarctic_krill","pacific_sardine"],"sperm_whale":["giant_squid"]}.items():
            for prey in preys:
                self.assertTrue(by_pair[predator,prey]["scope"])
                self.assertEqual(by_pair[predator,prey]["reviewedAt"],"2026-11-30")
        self.assertIn("pacific_kelp",by_pair["humpback_whale","pacific_sardine"]["sharedModelBiomes"])

        for predator,preys in {"harp_seal":["atlantic_herring","arctic_cod","capelin","atlantic_cod"],"orca":["harp_seal"],"gray_seal":["atlantic_herring","capelin","atlantic_cod"],"atlantic_bluefin_tuna":["atlantic_herring","atlantic_mackerel","capelin"],"california_sea_lion":["pacific_sardine"]}.items():
            for prey in preys:
                self.assertTrue(by_pair[predator,prey]["scope"])


    def test_batch_policy_complete_and_reproducible(self):
        policy=json.loads((ROOT/"data/diet_batch_policy_v1.json").read_text())
        report=json.loads((ROOT/"data/diet_batch_review_v1.json").read_text())
        audit=json.loads((ROOT/"data/diet_edge_audit_v1.json").read_text())["edges"]
        education=json.loads((ROOT/"data/species_education_v1.json").read_text())
        catalog=json.loads((ROOT/"data/ocean_catalog_v1.json").read_text())["species"]
        prey_classes={sid:category for category,ids in policy["preyClasses"].items() for sid in ids}
        self.assertEqual(sum(map(len,policy["preyClasses"].values())),120)
        self.assertEqual(set(prey_classes),set(catalog))
        for predator,profile in policy["predatorProfiles"].items():
            self.assertIn(predator,catalog)
            self.assertTrue(set(profile["classes"])<=set(policy["preyClasses"]))
            self.assertTrue(profile["scope"] and profile["sourceURLs"])
            if profile["sourceKind"]=="existing_species_education":
                self.assertEqual(profile["sourceIds"],education["entries"][predator]["factSources"]["diet"])
                self.assertEqual(profile["sourceURLs"],[education["sources"][sid]["url"] for sid in profile["sourceIds"]])
                self.assertEqual(profile["scope"],education["entries"][predator]["facts"]["diet"]["en"])
        seen={}
        for predator,buckets in report["byPredator"].items():
            for decision,preys in buckets.items():
                for prey in preys:
                    pair=(predator,prey)
                    self.assertNotIn(pair,seen)
                    seen[pair]=decision
        self.assertEqual(set(seen),{(r["predator"],r["prey"]) for r in audit})
        counts={}
        promoted=0
        for row in audit:
            pair=(row["predator"],row["prey"])
            profile=policy["predatorProfiles"].get(pair[0])
            local=bool(row["sharedModelBiomes"])
            if row.get("runtimeStatus")=="removed":
                expected="exclude_model_conflict"
            elif row["evidence"]=="species_evidence":
                expected="retain_species_evidence"
            elif row["review"]=="source_group_verified":
                expected="retain_source_group"
                if row.get("batchPolicy")=="diet_batch_policy_v1":
                    promoted+=1
                    self.assertTrue(local and profile and prey_classes[pair[1]] in profile["classes"],pair)
                    self.assertEqual(row["source"],profile["sourceURLs"][0])
                    self.assertEqual(row["reviewedAt"],policy["reviewDate"])
                    self.assertIn("No specific prey species",row["scope"])
            elif row["review"]=="local_context_reviewed_proxy":
                expected="retain_local_reviewed_proxy"
                self.assertTrue(local and row.get("localReview")=="diet_local_review_v1")
            elif not local:
                expected="retain_nonlocal_gameplay_proxy"
            else:
                expected="retain_local_unmatched_proxy" if profile else "retain_local_no_profile_proxy"
                self.assertFalse(profile and prey_classes[pair[1]] in profile["classes"],pair)
            self.assertEqual(seen[pair],expected,pair)
            counts[expected]=counts.get(expected,0)+1
        self.assertEqual(counts,report["counts"])
        self.assertEqual(promoted,report["promotedThisBatch"])
        self.assertEqual(promoted,173)
        self.assertEqual(report["scientificEvidence"],{"species":72,"sourceBackedGroup":311,"unverifiedPairs":1367,"excluded":64})


    def test_focused_local_review_complete(self):
        audit=json.loads((ROOT/"data/diet_edge_audit_v1.json").read_text())["edges"]
        local=json.loads((ROOT/"data/diet_local_review_v1.json").read_text())
        report=json.loads((ROOT/"data/diet_batch_review_v1.json").read_text())
        expected={}
        counts={"group":0,"exact":0,"proxy":0}
        for predator,profile in local["profiles"].items():
            for kind,preys in (("group",profile["group"]),("exact",profile["exact"]),("proxy",profile["proxy"])):
                for prey in preys:
                    pair=(predator,prey)
                    self.assertNotIn(pair,expected)
                    expected[pair]=(kind,profile)
                    counts[kind]+=1
        self.assertEqual(len(expected),253)
        self.assertEqual(len(local["profiles"]),70)
        self.assertEqual(counts,local["counts"])
        self.assertEqual(counts,{"group":129,"exact":5,"proxy":119})
        marked={(r["predator"],r["prey"]):r for r in audit if r.get("localReview")=="diet_local_review_v1"}
        self.assertEqual(set(marked),set(expected))
        self.assertFalse(any(r["review"]=="unverified_pair" and r["sharedModelBiomes"] for r in audit))
        for pair,(kind,profile) in expected.items():
            row=marked[pair]
            self.assertTrue(row["sharedModelBiomes"],pair)
            self.assertNotEqual(row.get("runtimeStatus"),"removed")
            self.assertEqual(row["reviewedAt"],local["reviewDate"])
            if kind=="proxy":
                self.assertEqual(row["review"],"local_context_reviewed_proxy")
                self.assertIsNone(row["source"])
                self.assertEqual(row["contextSource"],profile["source"])
                self.assertEqual(row["scope"],profile["hold"])
                self.assertTrue(row["scope"])
            else:
                self.assertEqual(row["source"],profile["source"])
                self.assertTrue(row["source"].startswith("https://"))
                self.assertEqual(row["review"],"source_context_verified" if kind=="exact" else "source_group_verified")
                self.assertEqual(row["evidence"],"species_evidence" if kind=="exact" else "functional_group")
                if kind=="exact":
                    self.assertEqual(row["scope"],profile["exact"][pair[1]])
                else:
                    self.assertTrue(row["scope"].startswith(profile["reason"]))
        self.assertEqual(report["localReview"]["reviewed"],253)
        self.assertEqual(report["localReview"]["localUnreviewed"],0)
        self.assertEqual(sum(r["review"]=="unverified_pair" for r in audit),1248)

    def test_stock_ids(self):
        specs=json.loads((ROOT/"data/species.json").read_text())
        stocks=json.loads(re.search(r"const BUILTIN_STOCKS=(\{[\s\S]*?\n\})",(ROOT/"core/ecobalance.gd").read_text()).group(1))
        self.assertEqual(set(stocks),{s["id"] for s in specs})
        self.assertTrue(all(set(v)<={"phyto","zoo","krill","seaweed","forage","benthos"} for v in stocks.values()))
