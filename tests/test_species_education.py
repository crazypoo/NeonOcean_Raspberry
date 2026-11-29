"""Scientific content inventory gate. Does not certify biological truth."""
import json
import re
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]/"godot/data"
LANG={"en","zh-Hans","zh-Hant"}
FIELDS={"habitat","diet","reproduction","lifespan","curiosity","conservation"}
HOSTS=["www.fisheries.noaa.gov","oceanservice.noaa.gov","oceanexplorer.noaa.gov","ocean.si.edu","www.antarctica.gov.au","soe.dcceew.gov.au","www.dfo-mpo.gc.ca","wdfw.wa.gov","www.aquariumofpacific.org","nas.er.usgs.gov","assets.publishing.service.gov.uk","www.ccamlr.org","dugong.cms.int","fishery-aquaculture-market-observatory.ec.europa.eu","www.montereybayaquarium.org","www.fao.org","www.australian.museum","australian.museum","www.gov.nt.ca","arcticgenomics.org","researcharchive.calacademy.org","doi.org","www.marinemammals.in","www.nhm.at","www.cms.int","www.floridamuseum.ufl.edu","www.canada.ca","www.fws.gov","pmc.ncbi.nlm.nih.gov","helcom.fi","www.adfg.alaska.gov"]

class EducationTests(unittest.TestCase):
    def test_coverage_and_scope(self):
        data=json.loads((ROOT/"species_education_v1.json").read_text())
        self.assertEqual(data["schemaVersion"],1)
        date.fromisoformat(data["edition"])
        entries=data["entries"]
        self.assertEqual(set(entries),{x["id"] for x in json.loads((ROOT/"species.json").read_text())})
        def localized(value):
            self.assertEqual(set(value),LANG)
            for text in value.values():
                self.assertIsInstance(text,str)
                self.assertTrue(0<len(text)<=500)
        for key,source in data["sources"].items():
            url=urlsplit(source["url"])
            self.assertEqual(url.scheme,"https")
            self.assertIn(url.hostname,HOSTS)
            self.assertIsNone(url.username)
            self.assertIsNone(url.port)
            self.assertTrue(source["title"] and source["organization"] and source["use"])
            self.assertLessEqual(date.fromisoformat(source["checkedAt"]),date.fromisoformat(data["edition"]))
        for group in data["groups"].values():
            localized(group["title"]); localized(group["fact"])
            self.assertTrue(group["sources"])
            self.assertTrue(set(group["sources"])<=set(data["sources"]))
        for id,entry in entries.items():
            self.assertIn(entry["group"],data["groups"])
            self.assertIn(entry["kind"],{"species","group","pendingSpecies"})
            if entry["kind"]=="species":
                self.assertRegex(entry["scientificName"],r"^[A-Z][a-z]+ [a-z-]+$")
                self.assertIn(entry["source"],data["sources"])
                self.assertTrue(entry["facts"])
                self.assertTrue(set(entry["facts"])<=FIELDS)
                for value in entry["facts"].values(): localized(value)
                if "conservation" in entry["facts"]:
                    self.assertIn("ESA",entry["facts"]["conservation"]["en"])
            else:
                self.assertEqual(set(entry),{"group","kind"})
        self.assertEqual(entries["emperor_penguin"]["group"],"penguin")
        self.assertEqual(entries["sea_urchin"]["group"],"echinoderm")
        self.assertEqual(entries["giant_clam"]["group"],"bivalve")
        self.assertEqual(entries["neon_fish"]["kind"],"group")
        self.assertEqual(entries["blue_whale"]["scientificName"],"Balaenoptera musculus")
