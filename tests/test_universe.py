import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from services.bootstrap import Bootstrap
from services.ocean_catalog import query
from services.universe import OCEANS, Universe
from services.world_store import WorldStore
from services.worlds import Worlds
from test_world_store import sample


CONFIG = {
    "catalogVersion": 1,
    "oceanId": "pacific",
    "biomeId": "pacific_reef",
    "mode": "pet",
    "timeScale": 30,
    "acceptProvisional": True,
}


def configured_snapshot(config=CONFIG):
    data = sample(90)
    data["life"]["mode"] = config["mode"]
    data["life"]["time_scale"] = config["timeScale"]
    data["bootstrap"] = {
        "schemaVersion": 1,
        "requestId": str(uuid.uuid4()),
        "config": dict(config),
        "modeRevision": 0,
        "lifetimeRevision": 0,
        "seedSpecies": [],
    }
    return data


def initial_snapshot(record):
    config = record["config"]
    seed = query({"op": "ocean_biome", "biomeId": config["biomeId"]})["biome"]["seedPopulation"]
    creatures = []
    lineage = {}
    for species, count in seed.items():
        for _ in range(count):
            identity = str(uuid.uuid4())
            creatures.append({
                "uuid": identity, "spec": {"id": species}, "sex": "male",
                "age_seconds": 30, "stage": "adult", "health": 90,
                "generation": 0, "protected": False,
            })
            lineage[identity] = {"uuid": identity, "children": [], "parents": []}
    return {
        "schemaVersion": 1,
        "bootstrap": dict(record, seedSpecies=list(seed)),
        "world": {"creatures": creatures, "foods": []},
        "life": {"lineage": lineage, "events": [], "pairs": [], "broods": [],
                 "births": 0, "deaths": 0, "mutations": 0,
                 "mode": config["mode"], "time_scale": config["timeScale"]},
        "ecology": {"detritus": [], "oxygen": 90, "quality": 95, "nutrients": 12},
        "territory": {"sites": []}, "social": {"relations": {}},
        "scene": {"active": "mixed_ocean"},
    }


class UniverseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.worlds = Worlds(self.root)

    def save(self, root, data):
        store = WorldStore(root)
        try:
            return store.save(data)
        finally:
            store.close()

    def complete_pending(self, success=True):
        state = self.worlds.read()
        command = state["pending"]
        target = self.worlds.activate(state["active"])
        if command["op"] == "world_create" and success:
            record = Bootstrap(self.worlds.world_root(target)).pending()
            store = WorldStore(self.worlds.world_root(target))
            try:
                store.save(initial_snapshot(record), initial=True)
            finally:
                store.close()
        self.worlds.finish(target, success)
        return command, target

    def test_default_five_oceans_are_idempotent_and_return_to_selection(self):
        self.save(self.root, configured_snapshot())
        universe = Universe(self.worlds)
        first = universe.tick()
        self.assertEqual(first["state"], "provisioning")
        self.assertEqual(first["selectedOceanId"], "pacific")
        self.assertEqual(first["selectedWorldId"], "legacy")
        self.assertEqual(set(first["worldIds"]), set(OCEANS))
        self.assertEqual(len(set(first["worldIds"].values())), 5)

        for _ in range(12):
            if universe.projection()["state"] == "ready":
                break
            if self.worlds.read()["pending"]:
                self.complete_pending()
            universe.tick()
        listing = self.worlds.summary()
        status = listing["universeV1"]
        self.assertEqual(status["state"], "ready")
        self.assertEqual(status["completedOceanIds"], list(OCEANS))
        self.assertEqual(status["progress"], 5)
        self.assertEqual(listing["activeWorldId"], "legacy")
        self.assertEqual(len(listing["worlds"]), 5)
        for ocean, key in status["worldIds"].items():
            snapshot = self.worlds.snapshot(key)
            self.assertEqual(snapshot["data"]["bootstrap"]["config"]["oceanId"], ocean)
            self.assertLessEqual(len(snapshot["data"]["world"]["creatures"]), 100)
        revision = listing["revision"]
        self.assertEqual(universe.tick()["state"], "ready")
        self.assertEqual(self.worlds.read()["revision"], revision)

        protected = next(key for key in status["worldIds"].values() if key != "legacy")
        with self.assertRaisesRegex(ValueError, "protected"):
            self.worlds.command({"op": "world_archive", "requestId": str(uuid.uuid4()),
                                 "revision": revision, "worldId": protected})

    def test_unclassified_legacy_world_is_preserved_until_local_selection(self):
        self.save(self.root, sample(73))
        before = self.worlds.snapshot("legacy")
        universe = Universe(self.worlds)
        self.assertEqual(universe.tick()["state"], "selection_required")
        self.assertFalse(universe.path.exists())
        self.assertIsNone(self.worlds.read()["pending"])

        request = str(uuid.uuid4())
        result = universe.command({"op": "universe_initialize", "requestId": request,
                                   "revision": self.worlds.read()["revision"], "oceanId": "atlantic"})
        state = universe.read()
        self.assertEqual(state["legacyWorldId"], "legacy")
        self.assertEqual(state["selectedOceanId"], "atlantic")
        self.assertNotIn("legacy", [row["worldId"] for row in state["oceans"].values()])
        self.assertEqual(result["state"], "provisioning")
        after = self.worlds.snapshot("legacy")
        self.assertEqual(after["snapshotId"], before["snapshotId"])
        self.assertEqual(after["data"], before["data"])

    def test_explicit_zero_is_a_non_mutating_diagnostic_opt_out(self):
        self.save(self.root, configured_snapshot())
        universe = Universe(self.worlds)
        with patch.dict("os.environ", {"NEONOCEAN_UNIVERSE": "0"}):
            status = universe.tick()
        self.assertEqual(status["state"], "disabled")
        self.assertFalse(universe.path.exists())
        self.assertIsNone(self.worlds.read()["pending"])

