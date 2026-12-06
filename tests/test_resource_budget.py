import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deployment.resource_budget import (
    PROFILES,
    ResourceCoordinator,
    ResourceLeaseManager,
    ResourceState,
    EffectiveCapabilitiesV1,
    apply_profile,
    read_psi,
    read_status,
    select_profile,
)


class ResourceBudgetTests(unittest.TestCase):
    def test_profile_boundaries_and_explicit_cap(self):
        self.assertEqual(select_profile("MemTotal: 524288 kB\n", {})["profile"], "ultra_lite")
        self.assertEqual(select_profile("MemTotal: 1048576 kB\n", {})["profile"], "lite")
        self.assertEqual(select_profile("MemTotal: 2097152 kB\n", {})["profile"], "standard")
        selected=select_profile("MemTotal: 524288 kB\n", {"NEONOCEAN_RESOURCE_PROFILE":"advanced"})
        self.assertEqual(selected["profile"], "ultra_lite")
        self.assertIn("profile_capped_by_memory", selected["reasons"])
        invalid=select_profile("MemTotal: 524288 kB\n", {"NEONOCEAN_RESOURCE_PROFILE":"secret-token-that-must-not-escape"})
        self.assertEqual(invalid["requestedProfile"],"invalid")

    def test_apply_profile_keeps_operator_preferences(self):
        env={"NEONOCEAN_INTERNAL_SCALE":"0.75","NEONOCEAN_ATLAS":"1"}
        selected=apply_profile(env, "MemTotal: 524288 kB\n")
        self.assertEqual(selected["profile"], "ultra_lite")
        self.assertEqual(env["NEONOCEAN_INTERNAL_SCALE"], "0.75")
        self.assertEqual(env["NEONOCEAN_ATLAS"], "1")
        self.assertEqual(env["NEONOCEAN_RESOURCE_PROFILE"], "ultra_lite")
        self.assertEqual(env["NEONOCEAN_RESOURCE_PROFILE_REQUEST"], "auto")
        self.assertEqual(env["NEONOCEAN_RESOURCE_PROFILE_REVISION"], "1")

    def test_state_hysteresis_and_recovery(self):
        state=ResourceState(recovery_samples=2)
        self.assertEqual(state.update(2), "CRITICAL")
        self.assertEqual(state.update(0), "RECOVERING")
        self.assertEqual(state.update(0), "NORMAL")
        self.assertEqual(state.update(1), "CONSTRAINED")

    def test_lease_budget_expiry_and_renewal(self):
        now=[10.0]
        manager=ResourceLeaseManager({"liveview":24},clock=lambda: now[0])
        token=manager.acquire("liveview",20,"test",ttl=2,now=now[0])
        self.assertIsNotNone(token)
        self.assertIsNone(manager.acquire("liveview",5,"second",ttl=2,now=now[0]))
        now[0]=11.0
        self.assertTrue(manager.renew(token,ttl=3,now=now[0]))
        now[0]=15.0
        self.assertEqual(manager.used("liveview",now[0]),0)
        self.assertFalse(manager.release(token))

    def test_shared_lease_store_coordinates_two_workers(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "leases.json"
            first = ResourceLeaseManager({"liveview": 24}, clock=lambda: 10.0, store_path=path)
            second = ResourceLeaseManager({"liveview": 24}, clock=lambda: 10.0, store_path=path)
            token = first.acquire("liveview", 20, "worker-a", ttl=5, now=10.0)
            self.assertIsNotNone(token)
            self.assertIsNone(second.acquire("liveview", 5, "worker-b", ttl=5, now=10.0))
            self.assertTrue(second.renew(token, ttl=5, now=11.0))
            self.assertEqual(first.snapshot(now=11.0)["leases"], 1)
            self.assertTrue(first.release(token))
            self.assertEqual(second.snapshot(now=11.0)["leases"], 0)

    def test_coordinator_status_is_bounded_and_fails_closed_when_stale(self):
        with tempfile.TemporaryDirectory() as temp:
            env={"NEONOCEAN_RESOURCE_PROFILE":"ultra_lite"}
            coordinator=ResourceCoordinator(temp,env,clock=lambda:100.0,probe=lambda:{"architecture":"arm64","cpuCores":4,"modelClass":"raspberry_pi","model":"secret-model"})
            status=coordinator.sample("MemTotal: 524288 kB\nMemAvailable: 300000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n",psi={})
            self.assertEqual(status["schemaVersion"],1)
            self.assertEqual(status["state"],"NORMAL")
            self.assertTrue(status["capabilities"]["ecology"])
            self.assertNotIn("secret-model", json.dumps(read_status(Path(temp)/"resource-v1.json")))
            self.assertFalse(read_status(Path(temp)/"resource-v1.json",now=111.0)["stale"] is False)

    def test_psi_parser(self):
        psi=read_psi("some avg10=1.25 avg60=2.0 avg300=3.0 total=4\nfull avg10=0.5 avg60=1 avg300=2 total=3\n")
        self.assertAlmostEqual(psi["some"]["avg10"],1.25)
        self.assertAlmostEqual(psi["full"]["avg300"],2.0)

    def test_effective_capabilities_projection_is_whitelisted(self):
        projection=EffectiveCapabilitiesV1({"profile":"lite","state":"NORMAL","stateLevel":0,"capabilities":{"ecology":True,"token":"secret"}})
        self.assertEqual(projection["profile"],"lite")
        self.assertEqual(projection["capabilities"],{"ecology":True})

    def test_sqlite_profile_bounds_cache_without_weakening_durability(self):
        from services.world_store import WorldStore
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,{"NEONOCEAN_RESOURCE_PROFILE":"ultra_lite"},clear=False):
            store=WorldStore(temp)
            try:
                self.assertEqual(store.db.execute("PRAGMA synchronous").fetchone()[0],2)
                self.assertEqual(store.db.execute("PRAGMA temp_store").fetchone()[0],1)
                self.assertEqual(store.db.execute("PRAGMA wal_autocheckpoint").fetchone()[0],256)
                self.assertLessEqual(store.db.execute("PRAGMA cache_size").fetchone()[0],-2048)
            finally:
                store.close()


if __name__=="__main__":
    unittest.main()

