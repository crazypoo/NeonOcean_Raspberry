import json
import unittest
from copy import deepcopy
from services import food_web as fw
from services.device import Device
from services.lan import validate_request
from tempfile import TemporaryDirectory

class FoodWebTests(unittest.TestCase):
    def test_runtime_and_protocol_agree(self):
        d=fw.load()
        source=(fw.oc.DATA_ROOT.parent/"core"/"food_web.gd").read_text()
        for const,key in (("DIET","diet"),("FEEDING_KIND","feedingKind"),("REGIONS","regions")):
            a=source.index("{",source.index("const "+const+" := "))
            z=source.index("\n}",a)+2
            self.assertEqual(json.loads(source[a:z]),d[key])
        self.assertEqual(len(d["diet"]),120)
        self.assertNotIn("orca",d["diet"]["humpback_whale"])
        self.assertIn("emperor_penguin",d["diet"]["leopard_seal"])
        self.assertNotIn("seal",d["diet"]["crabeater_seal"])
        self.assertEqual(d["diet"]["dugong"],["seagrass"])
        self.assertFalse(d["diet"]["whale_shark"] and "neon_fish" in d["diet"]["whale_shark"])
        self.assertNotIn("green_sea_turtle",d["diet"]["reef_manta_ray"])
    def test_every_builtin_has_structurally_compatible_catalog_region(self):
        catalog=fw.oc._load()
        data=fw.load()
        specs=json.loads((fw.oc.DATA_ROOT/"species.json").read_text())
        breathers={"orca","whale","dolphin","seal","turtle","humpback","pilot","sperm"}
        for spec in specs:
            candidates=[b for b in catalog["biomes"] if spec["id"] in data["regions"][b["id"]]]
            if spec["shape"] in breathers|{"phyto","seaweed"}:
                candidates=[b for b in candidates if b["runtime"]["surfaceAccess"]]
            self.assertTrue(candidates,spec["id"])
        self.assertIn("hawaiian_monk_seal",data["regions"]["pacific_reef"])
        self.assertIn("seychelles_anemonefish",data["regions"]["indian_reef"])
        self.assertIn("sperm_whale",data["regions"]["atlantic_shelf"])

    def test_all_regions_and_pages(self):
        d=fw.load()
        for region in ["legacy",*d["regions"]]:
            members=set(d["diet"] if region=="legacy" else d["regions"][region])
            items=[]
            for offset in range(0,10000,20):
                p=fw.query({"op":"food_web","biomeId":region,"offset":offset,"limit":20})
                self.assertEqual(p["offset"],offset)
                self.assertLess(len(json.dumps(p).encode()),4096)
                items.extend(p["items"])
                if len(items)>=p["total"]: break
            self.assertEqual(len(items),p["total"])
            self.assertEqual(len({(e["source"],e["target"],e["kind"]) for e in items}),len(items))
            self.assertTrue(all({e["source"],e["target"]}<=members|fw.VIRTUAL for e in items))
    def test_extended_food_web_compatibility(self):
        d=fw.load()
        for biome in ["legacy",*d["regions"]]:
            all_edges=[]
            for offset in range(0,10000,20):
                page=fw.query({"op":"food_web_extended","biomeId":biome,"offset":offset,"limit":20})
                self.assertEqual(page["revision"],2)
                self.assertLess(len(json.dumps(page).encode()),4096)
                all_edges+=page["items"]
                if len(all_edges)>=page["total"]: break
            members=set(d["diet"] if biome=="legacy" else d["regions"][biome])
            self.assertEqual({e["target"] for e in all_edges if e["kind"]=="parasitism"},members&set(d["extensions"]["parasiteHosts"]))
            self.assertEqual({e["source"] for e in all_edges if e["kind"]=="habitat"},members&set(d["extensions"]["habitatProviders"]))
            old=fw.query({"op":"food_web","biomeId":biome,"offset":0,"limit":20})
            self.assertEqual(old["revision"],1)
            self.assertTrue(all(e["kind"] in fw.KINDS for e in old["items"]))
        with TemporaryDirectory() as tmp:
            cmd={"op":"food_web_extended","biomeId":"pacific_reef","offset":0,"limit":20}
            self.assertEqual(Device(tmp).command(validate_request("device",json.dumps(cmd).encode())),fw.query(cmd))
    def test_committed_individual_scope(self):
        def data(region, species):
            return {"foodWebRevision":1,"bootstrap":{"config":{"biomeId":region}},
                    "world":{"creatures":[{"spec":{"id":sid}} for sid in species]}}
        first=data("southern_ice",["blue_whale","antarctic_krill","blue_whale","fish_custom_test"])
        scope=fw.individual_scope(first,"blue_whale")
        self.assertEqual(scope["schemaVersion"],1)
        self.assertEqual(scope["revision"],fw.load()["revision"])
        self.assertEqual(scope["biomeId"],"southern_ice")
        self.assertEqual(scope["speciesIds"],["antarctic_krill","blue_whale"])
        self.assertRegex(scope["sourceBlob"],r"^[a-f0-9]{40}$")
        second=data("pacific_kelp",["blue_whale","orca"])
        self.assertEqual(fw.individual_scope(second,"blue_whale")["speciesIds"],["blue_whale","orca"])
        self.assertIsNone(fw.individual_scope(first,"fish_custom_test"))
        self.assertIsNone(fw.individual_scope(first,"orca"))
        self.assertIsNone(fw.individual_scope(dict(first,foodWebRevision=2),"blue_whale"))
        self.assertIsNone(fw.individual_scope(data("unknown",["blue_whale"]),"blue_whale"))
        self.assertIsNone(fw.individual_scope({"world":first["world"]},"blue_whale"))
        # Scope remains small even with 100 distinct species in the snapshot.
        many=data("legacy",list(fw.load()["diet"])[:100])
        bounded=fw.individual_scope(many,many["world"]["creatures"][0]["spec"]["id"])
        self.assertLess(len(json.dumps(bounded).encode()),4096)
    def test_current_snapshot_fence_and_observed_contacts(self):
        species=json.loads((fw.oc.DATA_ROOT/"species.json").read_text())
        specs={row["id"]:row for row in species}
        d=fw.load()
        p="orca"
        q=d["diet"][p][0]
        data={"foodWebRevision":1,"bootstrap":{},"world":{"habitat_policy":"free","creatures":[{"spec":specs[p],"health":90},{"spec":specs[q],"health":90}]},"life":{"lineage":{"pred":{"species_id":p},"prey":{"species_id":q}},"events":[{"type":"creature.eco.capture","uuid":"pred","target":"prey"}]}}
        common={"snapshotId":17,"worldId":"legacy","worldEpoch":0}
        cmd={"op":"food_web_current","offset":0,"limit":20}
        page=fw.current_query(cmd,data,common)
        self.assertEqual(page["revision"],3)
        row=next(r for r in page["items"] if r["source"]==q and r["target"]==p)
        self.assertTrue(row["coResident"] and row["policyCandidate"])
        self.assertEqual(row["observedContacts"],1)
        self.assertEqual(fw.current_query(dict(cmd,snapshotId=16,worldId="legacy",worldEpoch=0),data,common)["error"],"snapshot_changed")
        with self.assertRaises(ValueError): fw.current_query(dict(cmd,offset=20),data,common)
        data["world"]["creatures"].pop()
        historic=fw.current_query(cmd,data,common)
        row=next(r for r in historic["items"] if r["source"]==q and r["target"]==p)
        self.assertFalse(row["coResident"] or row["policyCandidate"])
        self.assertEqual(row["observedContacts"],1)
        self.assertEqual(validate_request("device",json.dumps(cmd).encode()),cmd)
    def test_current_interaction_opt_in_and_custom_observation(self):
        data={"foodWebRevision":1,"bootstrap":{},"world":{"habitat_policy":"free","creatures":[{"spec":{"id":"clownfish"},"health":90},{"spec":{"id":"sea_anemone"},"health":90}],"currentInteractionCandidates":[["clownfish","sea_anemone","mutualism"]]},"life":{"lineage":{"a":{"species_id":"clownfish"},"b":{"species_id":"sea_anemone"},"c":{"species_id":"custom_predator"},"d":{"species_id":"custom_prey"}},"events":[{"type":"creature.eco.symbiosis","uuid":"a","partner":"b","edgeKind":"mutualism"},{"type":"creature.eco.capture","uuid":"c","target":"d","predatorSpecies":"custom_predator","preySpecies":"custom_prey","edgeKind":"predation"}]}}
        common={"snapshotId":18,"worldId":"legacy","worldEpoch":0}
        cmd={"op":"food_web_current","offset":0,"limit":20}
        old=fw.current_query(cmd,data,common)
        self.assertFalse(any(r["kind"]=="mutualism" for r in old["items"]))
        new=fw.current_query(dict(cmd,includeInteractions=True),data,common)
        self.assertTrue(new["includeInteractions"])
        self.assertRegex(new["currentGraphBlob"],r"^[0-9a-f]{64}$")
        self.assertEqual(new["currentGraphBlob"],fw.current_query(dict(cmd,includeInteractions=True),data,common)["currentGraphBlob"])
        self.assertNotIn("currentGraphBlob",old)
        mutual=next(r for r in new["items"] if r["kind"]=="mutualism")
        self.assertTrue(mutual["policyCandidate"] and mutual["coResident"])
        self.assertEqual(mutual["observedContacts"],1)
        custom=next(r for r in new["items"] if r["target"]=="custom_predator")
        self.assertFalse(custom["coResident"] or custom["policyCandidate"])
        self.assertEqual(custom["observedContacts"],1)
        with self.assertRaises(ValueError): fw.current_query(dict(cmd,includeInteractions=1),data,common)
    def test_read_only_and_validation(self):
        cmd={"op":"food_web","biomeId":"southern_ice","offset":0,"limit":20}
        with TemporaryDirectory() as tmp:
            self.assertEqual(Device(tmp).command(validate_request("device",json.dumps(cmd).encode())),fw.query(cmd))
        for bad in (dict(cmd,biomeId="../bad"),dict(cmd,limit=21),dict(cmd,offset=True),dict(cmd,mutate=True)):
            with self.assertRaises(ValueError): fw.query(bad)
