"""Offline data/source parity gate; scientific source review is editorial."""
import json
import re
import unittest
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]/"godot"
def section(source,start,end=None):
    first=source.index(start)
    return source[first:source.index(end,first+len(start)) if end else len(source)]
def arrays(source,start,end=None):
    return {key:body for key,body in re.findall(r'"([a-z_]+)"\s*:\s*\[([^\]]*)\]',section(source,start,end))}
def string_arrays(source,start,end=None):
    return {key:json.loads("["+body+"]") for key,body in arrays(source,start,end).items()}

class LifeModelAuditTests(unittest.TestCase):
    def setUp(self):
        self.audit=json.loads((ROOT/"data/life_model_audit_v1.json").read_text())
        self.species={s["id"]:s for s in json.loads((ROOT/"data/species.json").read_text())}
        self.education=json.loads((ROOT/"data/species_education_v1.json").read_text())["entries"]
        self.balance=(ROOT/"core/ecobalance.gd").read_text()
        self.life=(ROOT/"core/life_engine.gd").read_text()
        self.web=(ROOT/"core/food_web.gd").read_text()
        self.stage=(ROOT/"core/life_stage_diet.gd").read_text()
    def test_120_profile_rows_match_engine(self):
        entries=self.audit["entries"]
        self.assertEqual(len(entries),120)
        self.assertEqual(set(entries),set(self.species))
        base=arrays(self.balance,"const PROFILES","const REPRESENTATIVE_IDS")
        regional=arrays(self.balance,"const REGIONAL_PROFILES","const REGIONAL_STOCK_DIET")
        explicit=dict(re.findall(r'"([a-z_]+)":PROFILES\.([a-z_]+)',section(self.balance,"const BASE_SPECIES_PROFILES","const REGIONAL_PROFILES")))
        self.assertEqual(len(explicit),24)
        ages=arrays(self.life,"const REAL_AGE","const REPRODUCTION")
        self.assertEqual(set(ages),set(entries))
        for sid,row in entries.items():
            with self.subTest(species=sid):
                if sid in ("phytoplankton","zooplankton"): expected=[-2,30]
                else:
                    self.assertTrue(sid in regional or sid in explicit)
                    profile=regional[sid] if sid in regional else base[explicit[sid]]
                    expected=[float(x) for x in profile.split(",")[3:5]]
                self.assertEqual(row["temperatureC"],expected)
                self.assertEqual(row["renderScale"],self.species[sid]["scale"])
                years=[float(x) for x in ages[sid].split(",")[:4]]
                self.assertEqual(row["maturityYears"],years[:2])
                self.assertEqual(row["lifespanYears"],years[2:])
                self.assertTrue(all(0<m<end for m,end in zip(years[:2],years[2:])))
                self.assertEqual(row["temperatureEvidence"],"game_approximation")
                self.assertEqual(row["scaleEvidence"],"art_direction")
    def test_provenance_never_claims_unverified_limits(self):
        entries=self.audit["entries"]
        self.assertEqual(sum(x["lifespanEvidence"]=="source_context" for x in entries.values()),4)
        self.assertEqual(sum(x["kind"]=="functional_group" for x in entries.values()),8)
        for sid,row in entries.items():
            with self.subTest(species=sid):
                self.assertIn(row["kind"],("functional_group","representative","species"))
                if row["kind"]=="species": self.assertEqual(self.education[sid]["kind"],"species")
                if row["lifespanEvidence"]=="source_context":
                    self.assertEqual(urlsplit(row["ageSource"]["url"]).hostname,"www.fisheries.noaa.gov")
                else: self.assertIsNone(row["ageSource"])
    def test_stage_policy_matches_audit_and_graph(self):
        entries=self.audit["entries"]
        diet=string_arrays(self.web,"const DIET","const FEEDING_KIND")
        juvenile=string_arrays(self.stage,"const JUVENILE_PREY","const SUBADULT_STOCKS")
        juvenile_stocks=string_arrays(self.stage,"const JUVENILE_STOCKS","const JUVENILE_PREY")
        sub_stocks=string_arrays(self.stage,"const SUBADULT_STOCKS","const SUBADULT_EXTRA_PREY")
        sub_extra=string_arrays(self.stage,"const SUBADULT_EXTRA_PREY","const MILK_DAYS")
        self.assertEqual(set(juvenile),set(juvenile_stocks))
        self.assertEqual(set(juvenile),set(sub_stocks))
        self.assertEqual(set(juvenile),set(sub_extra))
        self.assertEqual(set(juvenile),set(entries))
        self.assertEqual(sum(r["stageDietEvidence"]=="source_context" for r in entries.values()),16)
        self.assertEqual(sum(r["stageDietEvidence"]=="functional_proxy" for r in entries.values()),104)
        for sid,row in entries.items():
            with self.subTest(species=sid):
                self.assertEqual(row["juvenilePrey"],juvenile.get(sid,[]))
                self.assertEqual(row["juvenileStocks"],juvenile_stocks.get(sid))
                self.assertEqual(row["subadultStocks"],sub_stocks.get(sid))
                self.assertEqual(row["subadultExtraPrey"],sub_extra.get(sid,[]))
                self.assertTrue(set(row["juvenilePrey"]+row["subadultExtraPrey"])<=set(diet[sid]))
                for pool in (row["juvenileStocks"],row["subadultStocks"]):
                    if pool is not None:
                        self.assertEqual(len(pool),len(set(pool)))
                        self.assertTrue(set(pool)<={"phyto","zoo","krill","seaweed","forage","benthos"})
                self.assertIn(row["stageDietEvidence"],("source_context","functional_proxy"))
                if row["stageDietEvidence"]=="functional_proxy":
                    self.assertTrue(row["stageDietGroup"])
                    self.assertIn("not a species-specific",row["stageDietNote"])
                if sid in ("phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates","seaweed","kelp","seagrass","tube_worm"):
                    self.assertEqual(row["juvenilePrey"]+row["subadultExtraPrey"]+row["juvenileStocks"]+row["subadultStocks"],[])

    def test_reproduction_review_dispositions(self):
        entries=self.audit["entries"]
        context=json.loads(re.search(r"const REPRODUCTION_SOURCE_CONTEXT=(\[[^\n]+\])",self.life).group(1))
        self.assertEqual(set(context),{k for k,v in entries.items() if v["reproduction"]["evidence"]=="source_context"})
        self.assertEqual(len(entries),120)
        self.assertFalse(any(v["reproduction"]["reviewDisposition"]=="unresolved_proxy" for v in entries.values()))
        for sid,row in entries.items():
            r=row["reproduction"]
            self.assertIn(r["reviewDisposition"],("species_context","bounded_group_proxy","unresolved_proxy"))
            self.assertEqual(r["numericEvidence"],"game_approximation")
            self.assertIn(r["modelLimit"],("conditional_proxy","blocked_unsupported_habitat","requires_nursery"))
            if r["reviewDisposition"]=="species_context":
                self.assertTrue(r["source"].startswith("https://"))
            elif r["reviewDisposition"]=="bounded_group_proxy":
                self.assertTrue(r["groupSource"].startswith("https://"))
            else:
                self.assertIsNone(r["source"])

    def test_nursing_cutoffs_match_audit(self):
        milk={k:int(v) for k,v in re.findall(r'"([a-z_]+)":([0-9]+)',section(self.stage,"const MILK_DAYS","const NURSING_END_DAYS"))}
        end={k:int(v) for k,v in re.findall(r'"([a-z_]+)":([0-9]+)',section(self.stage,"const NURSING_END_DAYS","const NURSING_RADIUS_SQ"))}
        entries=self.audit["entries"]
        self.assertEqual(len(milk),29)
        self.assertEqual(set(milk),set(end))
        self.assertEqual(set(milk),{sid for sid,row in entries.items() if "milkDependencyDays" in row})
        for sid,start in milk.items():
            self.assertEqual(start,entries[sid]["milkDependencyDays"])
            self.assertEqual(end[sid],entries[sid]["nursingEndDays"])
            self.assertGreaterEqual(end[sid],start)
            self.assertGreater(start,0)
            self.assertEqual(entries[sid]["nursingTransitionEvidence"],"game_approximation")

if __name__=="__main__":
    unittest.main()
