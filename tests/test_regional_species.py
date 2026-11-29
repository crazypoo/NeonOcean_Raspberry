import json
import re
import unittest
from pathlib import Path
from services import ocean_catalog
from services.neonpack import BUILTINS, SHAPES, validate_spec

ROOT=Path(__file__).resolve().parents[1]/"godot"
class RegionalSpeciesTests(unittest.TestCase):
    def test_bundled_and_optional(self):
        specs=json.loads((ROOT/"data/species.json").read_text())
        cat=ocean_catalog._load()
        self.assertEqual(len(specs),120)
        self.assertEqual(sum(s["count"] for s in specs),80)
        self.assertEqual(set(BUILTINS),{s["id"] for s in specs})
        optional=[s for s in specs if cat["species"][s["id"]].get("assetStatus")=="bundled_stylized"]
        self.assertEqual(len(optional),94)
        for s in optional:
            self.assertEqual(s["count"],0)
            self.assertIn(s["shape"],SHAPES)
            self.assertRegex(s["color"],r"^#[0-9A-Fa-f]{6}$")
            self.assertTrue(0.15<=s["scale"]<=2)
            self.assertTrue(5<=s["speed"]<=150)
            self.assertTrue(40<=s["min_y"]<=s["max_y"]<=680)
            with self.assertRaises(ValueError):
                validate_spec(s,s["id"])
    def test_catalog_regions(self):
        cat=ocean_catalog._load()
        for b in cat["biomes"]:
            detail=ocean_catalog.query({"op":"ocean_biome","biomeId":b["id"]})
            for sid in b["availableSpecies"]:
                self.assertIn(sid,detail["species"])
                self.assertNotIn(sid,b["plannedSpecies"])
                self.assertNotIn(sid,b["seedPopulation"])
            self.assertLess(len(json.dumps(detail,ensure_ascii=True).encode()),16384)
