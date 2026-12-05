import sqlite3
import unittest

from services import shared_core3


def event(kind="export", txid="a" * 64, source="b" * 64, target="c" * 64):
    return {
        "id": txid,
        "kind": kind,
        "subject": "resident-1",
        "capsule": {
            "body": {
                "offer": {
                    "body": {
                        "id": txid,
                        "source": source,
                        "target": target,
                        "sourceScope": {"worldId": "source"},
                        "targetScope": {"worldId": "target"},
                        "expiresAt": 1000.0,
                    }
                }
            }
        },
    }


class SharedCore3Tests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE snapshots(id INTEGER PRIMARY KEY,digest TEXT NOT NULL)")
        self.db.commit()
        self.addCleanup(self.db.close)

    def test_execution_receipt_is_atomic_with_snapshot(self):
        value = shared_core3.make_envelope(event(), 1, request_digest="d" * 64, now=100.0)
        self.db.execute("BEGIN")
        staged = shared_core3.prepare_in_transaction(self.db, value, current_head=1, now=100.0)
        self.db.execute("INSERT INTO snapshots VALUES(?,?)", (2, "e" * 64))
        shared_core3.commit_in_transaction(self.db, staged["id"], 2, "e" * 64, now=100.0)
        self.db.rollback()
        self.assertEqual(shared_core3.audit(self.db), [])
        self.assertFalse(self.db.execute("SELECT 1 FROM snapshots").fetchone())

        self.db.execute("BEGIN")
        staged = shared_core3.prepare_in_transaction(self.db, value, current_head=1, now=100.0)
        self.db.execute("INSERT INTO snapshots VALUES(?,?)", (2, "e" * 64))
        shared_core3.commit_in_transaction(self.db, staged["id"], 2, "e" * 64, now=100.0)
        self.db.commit()
        status = shared_core3.recovery_status(self.db)
        self.assertEqual(status["committed"], 1)
        self.assertTrue(status["ok"])

    def test_native_requirement_and_stale_head_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "native evidence"):
            shared_core3.validate_envelope({
                **shared_core3.make_envelope(event(), 1, now=100.0),
                "authority": "reference",
                "nativeRequired": True,
            })
        value = shared_core3.make_envelope(event(), 2, now=100.0)
        with self.assertRaisesRegex(ValueError, "stale"):
            shared_core3.prepare_in_transaction(self.db, value, current_head=1, now=100.0)

    def test_handoff_requires_exact_reciprocal_owner_and_capsule(self):
        source = event("export", source="b" * 64, target="c" * 64)
        target = event("import", source="c" * 64, target="b" * 64)
        left = shared_core3.make_envelope(source, 1, handoff_evidence={"capsule": "same"}, now=100.0)
        right = shared_core3.make_envelope(target, 1, handoff_evidence={"capsule": "same"}, now=100.0)
        self.assertEqual(shared_core3.handoff_pair(left, right)["id"], "a" * 64)
        with self.assertRaisesRegex(ValueError, "handoff"):
            shared_core3.handoff_pair(left, {**right, "handoffDigest": "f" * 64})

    def test_foreground_native_closing_binds_v2_candidate(self):
        from services import shared_v2_frame

        uid = "12345678-1234-4234-8234-123456789abc"
        value = {
            "base": 8,
            "requestDigest": "a" * 64,
            "event": {
                "id": "b" * 64,
                "kind": "contact_attempt",
                "attempt": {"body": {"offer": {"body": {"version": 7, "actor": uid}},
                                       "sourceVital": {"after": 75.0}}},
            },
            "data": {"world": {"creatures": [{"uuid": uid, "energy": 75.0}]}},
        }
        proof = {"subject": uid, "field": 1, "value": 75.0, "base": 8,
                 "requestDigest": "a" * 64, "event": "b" * 64}
        shared_v2_frame.require_native_closing(value, proof)
        with self.assertRaisesRegex(ValueError, "native closing"):
            shared_v2_frame.require_native_closing(value, {**proof, "value": 74.0})


if __name__ == "__main__":
    unittest.main()

