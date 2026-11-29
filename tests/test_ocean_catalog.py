import json
import unittest
from copy import deepcopy
from services import ocean_catalog as oc
from services.device import Device
from services.lan import validate_request
from tempfile import TemporaryDirectory

class OceanCatalogTests(unittest.TestCase):
    def setUp(self):
        self.data=deepcopy(oc._load())
        self.ids=set(self.data["species"])
    def test_catalog_structure(self):
        self.assertEqual(len(self.data["oceans"]),5)
        self.assertEqual(len(self.data["biomes"]),15)
        self.assertEqual(len(self.ids),26)
        self.assertEqual(len(self.data["candidates"]),40)
        for ocean in self.data["oceans"]:
            rows=oc.query({"op":"ocean_biomes","oceanId":ocean["id"]})["biomes"]
            self.assertEqual(len(rows),3)
            self.assertIn(ocean["defaultBiome"],[b["id"] for b in rows])
    def test_queries_without_world(self):
        with TemporaryDirectory() as tmp:
            device=Device(tmp)
            for cmd in ({"op":"ocean_catalog"},{"op":"ocean_biomes","oceanId":"pacific"},{"op":"ocean_biome","biomeId":"arctic_deep"}):
                wire=validate_request("device",json.dumps(cmd).encode())
                value=device.command(wire)
                self.assertEqual(value,oc.query(cmd))
                self.assertLess(len(json.dumps(value,ensure_ascii=True).encode()),16384)
            self.assertFalse(device.command({"op":"status"})["available"])
            self.assertEqual(device.state["revision"],0)
    def test_mutation_cannot_escape(self):
        result=oc.query({"op":"ocean_biome","biomeId":"pacific_reef"})
        result["biome"]["seedPopulation"].clear()
        self.assertTrue(oc.query({"op":"ocean_biome","biomeId":"pacific_reef"})["biome"]["seedPopulation"])
        for cmd in ({"op":"ocean_catalog","activate":True},{"op":"ocean_biomes","oceanId":"wrong"},{"op":"ocean_biome","biomeId":"../bad"},{"op":"ocean_biome","biomeId":"missing"}):
            with self.assertRaises(ValueError): oc.query(cmd)
    def test_corrupt_catalog_rejected(self):
        for field,value in (("seedCapacity",100),("activation","ready"),("sourceIds",["not_found"]),("visitorSpecies",["clownfish"]),("foodPaths",[{"nodes":["phytoplankton","ghost"],"relation":"resource_to_consumer","status":"illustrative"}])):
            d=deepcopy(self.data); d["biomes"][0][field]=value
            with self.assertRaises(ValueError): oc.validate(d,self.ids)
    def test_all_regions_bounded_and_nonactivating(self):
        for b in self.data["biomes"]:
            detail=oc.query({"op":"ocean_biome","biomeId":b["id"]})
            self.assertLess(len(json.dumps(detail,ensure_ascii=True).encode()),16384)
            self.assertEqual(b["activation"],"catalog_only")
            self.assertLessEqual(b["seedCapacity"],80)
            self.assertFalse(set(b["visitorSpecies"]) & set(b["seedPopulation"]))
            self.assertFalse(set(b["plannedSpecies"]) & self.ids)
            if b["habitat"]=="deep":
                self.assertEqual(b["materialCycle"]["externalEnergy"],"marine_snow")
                self.assertFalse(any(self.data["species"][k]["role"]=="producer" for k in b["seedPopulation"]))
