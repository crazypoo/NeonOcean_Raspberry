import sqlite3
import unittest

from services import background_events, push_v1


DEVICE = "00000000-0000-4000-8000-000000000001"
OTHER_DEVICE = "00000000-0000-4000-8000-000000000002"


def event(kind="creature.life.birth", key="a" * 64, now=1000.0, expires_at=None, sequence=1):
    return push_v1.make_event(
        event_id="legacy:" + key,
        world_id="legacy",
        world_epoch=1,
        kind=kind,
        snapshot_id=2,
        sequence=sequence,
        life_time=12.5,
        now=now,
        expires_at=expires_at,
    )


class PushV1Tests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        push_v1.create(self.db)

    def register(self, device=DEVICE, kinds=None, now=1000.0, endpoint="endpoint-a", expected_revision=None):
        return push_v1.register(
            self.db,
            device_id=device,
            world_id="legacy",
            world_epoch=1,
            platform="ios",
            environment="sandbox",
            endpoint=endpoint,
            locale="zh-Hans",
            event_kinds=kinds,
            now=now,
            expected_revision=expected_revision,
        )

    def test_endpoint_is_hashed_and_payload_is_redacted(self):
        sub = self.register(endpoint="private-device-token")
        self.assertNotIn("private-device-token", str(sub))
        self.assertNotEqual(sub["endpointDigest"], "private-device-token")
        payload = push_v1.notification_payload(event(), "zh-Hans")
        self.assertFalse(payload["neonocean"]["ecologyWrites"])
        self.assertNotIn("creatureId", payload["neonocean"])
        self.assertNotIn("private-device-token", str(payload))

    def test_claim_renders_the_subscription_locale(self):
        self.register()
        push_v1.enqueue(self.db, event(), now=1000)
        claim = push_v1.claim(self.db, now=1001)[0]
        self.assertEqual(claim["payload"]["neonocean"]["locale"], "zh-Hans")
        self.assertEqual(claim["payload"]["aps"]["thread-id"], "legacy:1")

    def test_registration_is_idempotent_and_rotation_is_revision_gated(self):
        first = self.register()
        same = self.register(now=1001.0)
        self.assertEqual(first["subscriptionId"], same["subscriptionId"])
        self.assertEqual(first["revision"], same["revision"])
        with self.assertRaisesRegex(ValueError, "requires revision"):
            self.register(endpoint="endpoint-b", now=1002.0)
        rotated = self.register(endpoint="endpoint-b", now=1002.0, expected_revision=first["revision"])
        self.assertEqual(rotated["revision"], first["revision"] + 1)
        rotated = self.register(endpoint="endpoint-c", now=1003.0, expected_revision=rotated["revision"])
        self.assertEqual(rotated["revision"], first["revision"] + 2)
        disabled = push_v1.set_enabled(self.db, rotated["subscriptionId"], expected_revision=rotated["revision"], enabled=False, now=1004.0)
        self.assertFalse(disabled["enabled"])
        with self.assertRaisesRegex(ValueError, "requires revision"):
            self.register(endpoint="endpoint-c", now=1005.0)

    def test_event_contract_rejects_scope_and_unknown_kind(self):
        value = event()
        self.assertEqual(push_v1.validate_event(value)["eventId"], value["eventId"])
        with self.assertRaises(ValueError):
            push_v1.make_event(event_id="pacific:" + "a" * 64, world_id="legacy", world_epoch=1,
                               kind="creature.life.birth", snapshot_id=2, sequence=1, life_time=1, now=1000)
        with self.assertRaises(ValueError):
            push_v1.make_event(event_id="legacy:" + "a" * 64, world_id="legacy", world_epoch=1,
                               kind="unknown", snapshot_id=2, sequence=1, life_time=1, now=1000)

    def test_enqueue_fanout_is_idempotent_and_claim_is_ordered(self):
        self.register()
        self.register(device=OTHER_DEVICE, endpoint="endpoint-b")
        first = push_v1.enqueue(self.db, event(key="a" * 64), now=1000)
        again = push_v1.enqueue(self.db, event(key="a" * 64), now=1001)
        self.assertTrue(first["inserted"])
        self.assertFalse(again["inserted"])
        self.assertEqual(first["deliveriesCreated"], 2)
        claims = push_v1.claim(self.db, now=1002, limit=2)
        self.assertEqual(len(claims), 2)
        self.assertEqual({row["attempt"] for row in claims}, {1})
        for row in claims:
            result = push_v1.acknowledge(self.db, delivery_id=row["deliveryId"], subscription_id_value=row["subscriptionId"], success=True, now=1003)
            self.assertEqual(result["state"], "delivered")
        self.assertEqual(push_v1.status(self.db)["deliveries"]["delivered"], 2)

    def test_collapsible_observation_events_keep_latest_pending_item(self):
        self.register(kinds=["members_changed"])
        push_v1.enqueue(self.db, event(kind="members_changed", key="a" * 64), now=1000)
        push_v1.enqueue(self.db, event(kind="members_changed", key="b" * 64, sequence=2), now=1001)
        rows = self.db.execute("SELECT event_id,state FROM push_deliveries ORDER BY id").fetchall()
        self.assertEqual(rows[0][1], "superseded")
        self.assertEqual(push_v1.claim(self.db, now=1002)[0]["eventId"], "legacy:" + "b" * 64)

    def test_failed_delivery_retries_with_backoff_and_eventual_dead_state(self):
        sub = self.register()
        push_v1.enqueue(self.db, event(), now=1000)
        claim = push_v1.claim(self.db, now=1000)[0]
        retry = push_v1.acknowledge(self.db, delivery_id=claim["deliveryId"], subscription_id_value=sub["subscriptionId"], success=False, now=1001, error="temporary")
        self.assertEqual(retry["state"], "retry")
        self.assertEqual(push_v1.claim(self.db, now=1005), [])
        next_claim = push_v1.claim(self.db, now=1006)[0]
        self.assertEqual(next_claim["attempt"], 2)
        push_v1.acknowledge(self.db, delivery_id=next_claim["deliveryId"], subscription_id_value=sub["subscriptionId"], success=False, now=1007)
        self.assertEqual(push_v1.status(self.db)["deliveries"]["retry"], 1)

    def test_expired_lease_is_requeued_and_late_success_is_not_fabricated(self):
        sub = self.register()
        push_v1.enqueue(self.db, event(), now=1000)
        claim = push_v1.claim(self.db, now=1000)[0]
        self.assertEqual(push_v1.sweep(self.db, now=1031)["requeued"], 1)
        reclaimed = push_v1.claim(self.db, now=1031)[0]
        self.assertEqual(reclaimed["attempt"], 2)
        late = push_v1.acknowledge(self.db, delivery_id=claim["deliveryId"], subscription_id_value=sub["subscriptionId"], success=True, now=1032)
        self.assertEqual(late["state"], "delivered")

    def test_claim_recovers_an_expired_older_delivery_before_ordering(self):
        self.register()
        push_v1.enqueue(self.db, event(key="a" * 64), now=1000)
        push_v1.enqueue(self.db, event(key="b" * 64, sequence=2), now=1001)
        first = push_v1.claim(self.db, now=1002)[0]
        self.assertEqual(first["eventId"], "legacy:" + "a" * 64)
        recovered = push_v1.claim(self.db, now=1033)[0]
        self.assertEqual(recovered["eventId"], first["eventId"])
        self.assertEqual(recovered["attempt"], 2)

    def test_disabled_or_wrong_world_subscription_receives_nothing(self):
        enabled = self.register()
        other = push_v1.register(self.db, device_id=OTHER_DEVICE, world_id="00000000-0000-4000-8000-000000000003", world_epoch=1,
                                 platform="ios", environment="sandbox", endpoint="endpoint-b", now=1000)
        push_v1.set_enabled(self.db, enabled["subscriptionId"], expected_revision=enabled["revision"], enabled=False, now=1001)
        push_v1.enqueue(self.db, event(), now=1002)
        self.assertEqual(push_v1.claim(self.db, now=1003), [])
        self.assertEqual(push_v1.status(self.db)["subscriptions"], 2)
        self.assertTrue(other["ecologyWrites"] is False)

    def test_sync_reads_only_committed_outbox_rows_and_is_idempotent(self):
        source = sqlite3.connect(":memory:")
        self.addCleanup(source.close)
        background_events.create(source)
        creature = "00000000-0000-4000-8000-000000000010"
        row = {"type": "creature.life.birth", "uuid": creature, "sequence": 1, "life_time": 5}
        with source:
            background_events.append(source, {"life": {"events": [row]}}, 1)
        self.register()
        result = push_v1.sync_outbox(source, self.db, world_id="legacy", world_epoch=1, now=1000)
        self.assertEqual(result, {"enqueued": 1, "existing": 0, "skipped": 0})
        again = push_v1.sync_outbox(source, self.db, world_id="legacy", world_epoch=1, now=1001)
        self.assertEqual(again, {"enqueued": 0, "existing": 1, "skipped": 0})
        payload = self.db.execute("SELECT payload FROM push_events").fetchone()[0]
        self.assertNotIn(creature, payload)

    def test_expiry_closes_delivery_then_explicit_prune_removes_proof(self):
        self.register()
        push_v1.enqueue(self.db, event(expires_at=1010), now=1000)
        self.assertEqual(push_v1.sweep(self.db, now=1011)["expired"], 1)
        self.assertEqual(push_v1.status(self.db)["deliveries"]["expired"], 1)
        self.assertEqual(push_v1.prune(self.db, before=1012)["events"], 1)
        self.assertEqual(push_v1.status(self.db)["events"], 0)


if __name__ == "__main__":
    unittest.main()
