import unittest

from services import shared_closure46 as closure, shared_topology


P1 = "1" * 64
P2 = "2" * 64
E1 = "a" * 64
E2 = "b" * 64
ROSTER = "c" * 64


def descriptor():
    return {
        "ocean": "pacific",
        "biome": "pacific_reef",
        "engine": "4.3.0",
        "ledger": "v2",
        "resourceDigest": "d" * 64,
        "mode": "natural",
        "clockRatio": 1,
    }


def topology():
    return shared_topology.topology([
        {"peer": P1, "activation": E1, "descriptor": descriptor(), "capacity": 100},
        {"peer": P2, "activation": E2, "descriptor": descriptor(), "capacity": 100},
    ], P1)


class SharedClosure46Tests(unittest.TestCase):
    def test_partition_rejoin_and_cohort_are_read_only(self):
        base = topology()
        partition = closure.mesh_view(base, [P1, P2], [P2])
        self.assertEqual(partition["phase"], closure.PHASE_PARTITIONED)
        self.assertTrue(partition["partitioned"])
        self.assertEqual(partition["writeOwners"], [])
        ready = closure.mesh_view(base, [P1, P2], [P1, P2], membership_epoch="e" * 64)
        self.assertEqual(ready["phase"], closure.PHASE_COHORT_READY)
        self.assertTrue(ready["rejoined"])
        self.assertFalse(ready["coordinatorAuthority"])
        self.assertEqual(closure.transition(partition, ready)["requiresRevalidation"], False)
        with self.assertRaisesRegex(ValueError, "outside roster"):
            closure.mesh_view(base, [P1, P2], ["3" * 64])

    def test_display_requires_exact_live_cohort_and_tile_revision(self):
        layout = {
            "version": 1,
            "screens": [
                {"peer": P1, "originMm": [0, 0], "activeMm": [1000, 600], "bezelMm": [0, 0, 0, 0], "pixels": [1000, 600]},
                {"peer": P2, "originMm": [1000, 0], "activeMm": [1000, 600], "bezelMm": [0, 0, 0, 0], "pixels": [1000, 600]},
            ],
        }
        model = shared_topology.topology([
            {"peer": P1, "activation": E1, "descriptor": descriptor(), "capacity": 100},
            {"peer": P2, "activation": E2, "descriptor": descriptor(), "capacity": 100},
        ], P1)
        ready = closure.mesh_view(model, [P1, P2], [P1, P2], membership_epoch="e" * 64)
        model_with_phase = {**model, "closure46": ready}
        revision = __import__("services.shared_display", fromlist=["layout"]).layout(layout)["revision"]
        status = {
            "members": 1,
            "authenticatedEndpoints": {P2: {"remainingMs": 4000}},
            "authenticatedRosters": {P2: ROSTER},
            "authenticatedTileRevisions": {P2: revision},
        }
        result = closure.display_gate(layout, model_with_phase, status,
                                      local_peer=P1, local_roster=ROSTER,
                                      local_revision=revision)
        self.assertEqual(result["mode"], "stitched")
        self.assertFalse(result["ecologyWrites"])
        status["authenticatedTileRevisions"][P2] = "f" * 64
        self.assertEqual(closure.display_gate(layout, model_with_phase, status,
                                              local_peer=P1, local_roster=ROSTER,
                                              local_revision=revision)["mode"], "observation")

    def test_phone_capability_and_release_gate_do_not_grant_writes(self):
        capability = closure.phone_capability({"worldId": "legacy", "worldEpoch": 2}, 4)
        self.assertEqual(capability["minimumIOS"], 17)
        self.assertFalse(capability["ecologyWrites"])
        manifest = {
            "version": 1,
            "raspberryCommit": "1" * 40,
            "iosCommit": "2" * 40,
            "nodes": [
                {"id": "pi-primary", "board": "Raspberry Pi 4B", "role": "primary"},
                {"id": "pi-peer", "board": "Raspberry Pi 4B", "role": "peer"},
            ],
            "durationHours": 72,
            "checks": {name: True for name in closure.PHYSICAL_CHECKS},
            "software": {name: True for name in closure.SOFTWARE_CHECKS},
        }
        self.assertEqual(closure.validate_physical_manifest(manifest)["nodes"], 2)
        gate = closure.release_gate(ci_green=True, godot_green=True, native_green=True,
                                    ios_green=True, sqlite_green=True,
                                    physical_manifest=manifest)
        self.assertTrue(gate["accepted"])
        with self.assertRaisesRegex(ValueError, "duration"):
            closure.validate_physical_manifest({**manifest, "durationHours": 24})

    def test_public_summary_is_bounded(self):
        base = closure.mesh_view(topology(), [P1, P2], [P1, P2], membership_epoch="e" * 64)
        summary = closure.status_summary({**base, "phone": closure.phone_capability({"worldId": "legacy", "worldEpoch": 1}, 0)})
        self.assertEqual(summary["phase"], closure.PHASE_COHORT_READY)
        self.assertFalse(summary["coordinatorAuthority"])
        self.assertFalse(summary["ecologyWrites"])

    def test_shared_status_mailbox_keeps_closure_read_only(self):
        from services import shared_status

        base = topology()
        closure_state = closure.mesh_view(base, [P1, P2], [P1, P2], membership_epoch="e" * 64)
        raw = {
            "ecologyWrites": False,
            "members": 1,
            "topology": base,
            "projections": [{"peer": P2, "rows": []}],
            "closure46": closure_state,
        }
        result = shared_status.summary(raw)
        self.assertEqual(result["closure46"]["phase"], closure.PHASE_COHORT_READY)
        self.assertFalse(result["closure46"]["ecologyWrites"])


if __name__ == "__main__":
    unittest.main()
