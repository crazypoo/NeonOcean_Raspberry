"""Catalogue evidence, explicit scope and generated immutable projection checks."""
import json
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"godot"/"data"

class MicroPerceptionEvidenceTests(unittest.TestCase):
    def test_catalogue_coverage_and_scope(self):
        data=json.loads((DATA/"micro_perception_evidence_v1.json").read_text())
        specs=json.loads((DATA/"species.json").read_text())
        education=json.loads((DATA/"species_education_v1.json").read_text())["entries"]
        entries=data["entries"]
        ids=[x["speciesId"] for x in entries]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(set(ids),{x["id"] for x in specs})
        self.assertEqual(data["schemaVersion"],2)
        for row in entries:
            sid=row["speciesId"]
            with self.subTest(sid=sid):
                self.assertEqual(row["classification"],education[sid]["group"])
                self.assertIsNone(row["measuredRangeMeters"])
                self.assertEqual(row["gameplay"]["unit"],"logicalPixel")
                ev=row["modalityEvidence"]
                self.assertTrue(ev["claims"])
                for claim in ev["claims"]:
                    src=data["sources"][claim["sourceId"]]
                    self.assertTrue(src["url"].startswith("https://"))
                    self.assertTrue(src["claim"] and src["limit"] and src["scope"])
                    self.assertEqual(claim["channels"],src["channels"].split())
                    if claim["level"]=="species_qualitative":
                        self.assertEqual(row["identityKind"],"species")
                        self.assertTrue(row["scientificName"])
                for channel,status in ev["channelEvidence"].items():
                    relevant=[c for c in ev["claims"] if channel in c["channels"]]
                    expected=("species_qualitative" if any(c["level"]=="species_qualitative" for c in relevant)
                              else "group_or_related_taxon" if relevant else "unreviewed")
                    self.assertEqual(status,expected)
                if row["targetObservationPolicy"]!="bounded_game_proxy":
                    for key in ("visualRange","acousticRange","chemicalRange","disturbanceRange"):
                        self.assertEqual(row["gameplay"][key],0)
        count=sum(x["status"]=="species_qualitative" for x in entries)
        self.assertEqual(data["summary"]["directSpeciesEntries"],count)
        self.assertEqual(data["summary"]["groupOrRelatedEntries"],len(entries)-count)
        self.assertEqual(data["summary"]["qualitativeSourceCoverage"],len(entries))
        self.assertEqual(data["summary"]["measuredRangeEntries"],0)

    def test_generated_projection_matches_source(self):
        data=json.loads((DATA/"micro_perception_evidence_v1.json").read_text())
        source=(ROOT/"godot/core/micro_perception_profiles.gd").read_text()
        rows=json.loads("{"+source.split("const ROWS: Dictionary = {",1)[1].rsplit("}",1)[0].rstrip().rstrip(",")+"}")
        self.assertEqual(len(rows),len(data["entries"]))
        for x in data["entries"]:
            self.assertEqual(rows[x["speciesId"]],{
                "speciesId":x["speciesId"],"classification":x["classification"],"status":x["status"],
                "targetObservationPolicy":x["targetObservationPolicy"],
                "source":x["modalityEvidence"]["source"],
                "sourceIds":[q["sourceId"] for q in x["modalityEvidence"]["claims"]],
                "channelEvidence":x["modalityEvidence"]["channelEvidence"],"gameplay":x["gameplay"]})
