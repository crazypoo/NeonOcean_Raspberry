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
        self.assertEqual(len(self.ids),120)
        self.assertEqual(len(self.data["candidates"]),0)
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
    def test_species_reproduction_policy(self):
        self.assertEqual(self.data["reproductionPolicyVersion"],1)
        source=(oc.DATA_ROOT.parent/"core"/"life_engine.gd").read_text(encoding="utf-8")
        marker="const REPRODUCTION := "
        start=source.index("{",source.index(marker))
        end=source.index("\n}",start)+2
        policy=json.loads(source[start:end])
        self.assertEqual(set(policy),self.ids)
        for sid,row in self.data["species"].items():
            p=row["reproduction"]
            runtime=policy[sid]
            self.assertEqual([p["kind"],p["habitat"],*p["simulationOffspring"],p["singleEpisode"],p["protandry"]],runtime[:4]+runtime[5:])
        for value in (None,{"kind":"egg"},dict(self.data["species"]["emperor_penguin"]["reproduction"],availability="conditional"),dict(self.data["species"]["emperor_penguin"]["reproduction"],simulationOffspring=[True,1])):
            corrupt=deepcopy(self.data)
            corrupt["species"]["emperor_penguin"]["reproduction"]=value
            with self.assertRaises(ValueError): oc.validate(corrupt,self.ids)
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

    def test_runtime_starters_and_thermal_profiles(self):
        from services.bootstrap import STARTERS
        runtime={b["id"] for b in self.data["biomes"] if b["runtime"]["ready"]}
        self.assertEqual(runtime,set(STARTERS))
        self.assertEqual(len(runtime),14)
        self.assertNotIn("arctic_deep",runtime)
        for b in self.data["biomes"]:
            self.assertEqual(b["runtime"]["surfaceAccess"],b["depthMeters"][0]==0)
            if b["runtime"]["ready"]:
                self.assertGreater(b["seedCapacity"],0)
            else:
                self.assertIsNotNone(b["runtime"]["blockedReason"])
            self.assertLess(len(json.dumps(oc.query({"op":"ocean_biome","biomeId":b["id"]}),ensure_ascii=True).encode()),16384)
        source=(oc.DATA_ROOT.parent/"core"/"world_bootstrap.gd").read_text()
        line=next(line for line in source.splitlines() if line.startswith("const STARTERS="))
        self.assertEqual(set(json.loads(line.split("=",1)[1])),runtime)
