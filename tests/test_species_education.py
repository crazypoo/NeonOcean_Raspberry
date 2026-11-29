"""Scientific education inventory, taxonomy provenance and citation gate."""
import json
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]/"godot/data"
LANG={"en","zh-Hans","zh-Hant"}
FIELDS={"habitat","diet","reproduction","lifespan","curiosity","conservation"}
HOSTS=["www.fisheries.noaa.gov","oceanservice.noaa.gov","oceanexplorer.noaa.gov","ocean.si.edu","www.antarctica.gov.au","soe.dcceew.gov.au","www.dfo-mpo.gc.ca","wdfw.wa.gov","www.aquariumofpacific.org","nas.er.usgs.gov","assets.publishing.service.gov.uk","www.ccamlr.org","dugong.cms.int","fishery-aquaculture-market-observatory.ec.europa.eu","www.montereybayaquarium.org","www.fao.org","www.australian.museum","australian.museum","www.gov.nt.ca","arcticgenomics.org","researcharchive.calacademy.org","doi.org","www.marinemammals.in","www.nhm.at","www.cms.int","www.floridamuseum.ufl.edu","www.canada.ca","www.fws.gov","pmc.ncbi.nlm.nih.gov","helcom.fi","www.adfg.alaska.gov","bie.ala.org.au","asmfc.org"]
ROLES={"group-reference","species-profile","taxonomy","conservation","research"}
class EducationTests(unittest.TestCase):
    def test_gameplay_graph_separation_and_mobile_contract(self):
        education=json.loads((ROOT/"species_education_v1.json").read_text())
        graph=json.loads((ROOT/"food_web_v1.json").read_text())
        self.assertEqual(graph["schemaVersion"],1)
        self.assertEqual(graph["model"],"curated_gameplay_approximation")
        self.assertGreater(graph["revision"],0)
        ids=set(education["entries"])
        self.assertEqual(set(graph["diet"]),ids)
        self.assertEqual(set(graph["feedingKind"]),ids)
        for consumer,prey in graph["diet"].items():
            self.assertEqual(len(prey),len(set(prey)))
            self.assertTrue(set(prey)<=ids-{consumer})
        for key in ("mutualism","cleaning","competition"):
            for pair in graph[key]:
                self.assertEqual(len(pair),2)
                self.assertEqual(len(set(pair)),2)
                self.assertTrue(set(pair)<=ids)
        for consumer,targets in graph["defense"].items():
            self.assertIn(consumer,ids)
            self.assertTrue(set(targets)<=ids-{consumer})
            self.assertEqual(len(targets),len(set(targets)))
        for key in ("scavengers","cooperative"):
            self.assertTrue(set(graph[key])<=ids)
            self.assertEqual(len(graph[key]),len(set(graph[key])))
        # Educational examples must be supported by field-level scientific references.
        for species in ("antarctic_krill","blue_whale","sea_otter","sperm_whale","orca"):
            entry=education["entries"][species]
            self.assertEqual(entry["kind"],"species")
            self.assertEqual(set(entry["facts"]["diet"]),LANG)
            self.assertTrue(entry["factSources"]["diet"])
            self.assertTrue(set(entry["factSources"]["diet"])<=set(education["sources"]))
        self.assertNotIn("fish_custom_test",graph["diet"])

    def test_coverage_taxonomy_and_field_provenance(self):
        data=json.loads((ROOT/"species_education_v1.json").read_text())
        self.assertEqual(data["schemaVersion"],1)
        edition=date.fromisoformat(data["edition"])
        entries=data["entries"]
        species_ids={x["id"] for x in json.loads((ROOT/"species.json").read_text())}
        self.assertEqual(set(entries),species_ids)
        counts={kind:sum(1 for e in entries.values() if e["kind"]==kind) for kind in ("species","group","pendingSpecies")}
        self.assertEqual(counts,{"species":79,"group":41,"pendingSpecies":0})
        self.assertEqual(sum(1 for e in entries.values() if "conservation" in e.get("facts",{})),14)
        def localized(value):
            self.assertEqual(set(value),LANG)
            for text in value.values():
                self.assertIsInstance(text,str)
                self.assertTrue(0<len(text)<=500)
        for key,source in data["sources"].items():
            url=urlsplit(source["url"])
            self.assertEqual(url.scheme,"https")
            self.assertIn(url.hostname,HOSTS,(key,url.hostname))
            self.assertIsNone(url.username); self.assertIsNone(url.password); self.assertIsNone(url.port)
            self.assertTrue(url.path)
            self.assertTrue(source["title"] and source["organization"] and source["use"])
            self.assertIn(source["role"],ROLES)
            self.assertLessEqual(date.fromisoformat(source["checkedAt"]),edition)
        for group in data["groups"].values():
            localized(group["title"]); localized(group["fact"])
            self.assertTrue(group["sources"])
            self.assertTrue(set(group["sources"])<=set(data["sources"]))
        names=[]
        for id,entry in entries.items():
            self.assertIn(entry["group"],data["groups"])
            self.assertIn(entry["kind"],{"species","group"})
            if entry["kind"]=="species":
                self.assertRegex(entry["scientificName"],r"^[A-Z][a-z]+ [a-z-]+$")
                names.append(entry["scientificName"])
                self.assertIn(entry["source"],data["sources"])
                self.assertIn(entry["taxonomySource"],data["sources"])
                self.assertIn(data["sources"][entry["taxonomySource"]]["role"],{"taxonomy","species-profile","research"})
                self.assertTrue(entry["facts"])
                self.assertTrue(set(entry["facts"])<=FIELDS)
                self.assertEqual(set(entry["factSources"]),set(entry["facts"]))
                for field,value in entry["facts"].items():
                    localized(value)
                    refs=entry["factSources"][field]
                    self.assertTrue(refs,(id,field))
                    self.assertEqual(len(refs),len(set(refs)))
                    self.assertTrue(set(refs)<=set(data["sources"]),(id,field,refs))
                    if field=="conservation":
                        text=value["en"].lower()
                        self.assertTrue(any(x in text for x in ("iucn","esa","cites","cms","mmpa","california","helcom","u.s. atlantic")), (id,text))
                if "taxonomyNote" in entry: localized(entry["taxonomyNote"])
            else:
                self.assertNotIn("scientificName",entry)
                self.assertIn(set(entry),[{"group","kind"},{"group","kind","scopeNote"}])
                if "scopeNote" in entry: localized(entry["scopeNote"])
        self.assertEqual(len(names),len(set(names)))
        used={source for group in data["groups"].values() for source in group["sources"]}
        for entry in entries.values():
            for key in ("source","taxonomySource"):
                if entry.get(key): used.add(entry[key])
            for refs in entry.get("factSources",{}).values(): used.update(refs)
        self.assertEqual(used,set(data["sources"]))
        self.assertEqual(entries["humphead_wrasse"]["scientificName"],"Cheilinus undulatus")
        self.assertEqual(entries["giant_squid"]["scientificName"],"Architeuthis dux")
        self.assertEqual(entries["reef_manta_ray"]["scientificName"],"Mobula alfredi")
        self.assertEqual(entries["blue_whale"]["scientificName"],"Balaenoptera musculus")
        self.assertEqual(entries["emperor_penguin"]["group"],"penguin")
        self.assertEqual(entries["sea_urchin"]["group"],"echinoderm")
        self.assertEqual(entries["giant_clam"]["group"],"bivalve")
        self.assertEqual(entries["neon_fish"]["kind"],"group")
        self.assertEqual(entries["common_octopus"]["kind"],"group")
        self.assertEqual(entries["crown_of_thorns"]["kind"],"group")
        self.assertEqual(entries["antarctic_silverfish"]["scientificName"],"Pleuragramma antarcticum")
