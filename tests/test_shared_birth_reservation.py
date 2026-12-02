import tempfile
import unittest
from pathlib import Path
from services import shared_identity as keys, shared_birth_identity as birth
from services.shared_birth_reservation import Reservations


class SharedBirthReservationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ak, self.a, ap = keys.device(self.root / "a")
        self.bk, self.b, bp = keys.device(self.root / "b")
        self.pins = {self.a: ap, self.b: bp}
        self.mother = {"owner": self.a, "epoch": "1"*64, "revision": 4, "headDigest": "3"*64,
                       "uuid": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}
        self.father = {"owner": self.b, "epoch": "2"*64, "revision": 5, "headDigest": "4"*64,
                       "uuid": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"}
        self.value = birth.proposal("5"*64, self.mother, self.father)

    def open(self, side):
        return Reservations(self.root / ("journal-a" if side == self.a else "journal-b"),
                            self.ak if side == self.a else self.bk, self.pins)

    def test_dual_proofs_reopen_and_replay(self):
        a, b = self.open(self.a), self.open(self.b)
        try:
            ap = a.reserve(self.value, local_head=self.mother)
            bp = b.reserve(self.value, local_head=self.father)
            self.assertEqual(a.status()[0]["state"], "local_reserved")
            self.assertFalse(a.acknowledge(self.value, bp)["birthAllowed"])
            b.acknowledge(self.value, ap)
        finally:
            a.close(); b.close()
        a, b = self.open(self.a), self.open(self.b)
        try:
            self.assertEqual(a.reserve(self.value, local_head=self.mother), ap)
            self.assertEqual(b.reserve(self.value, local_head=self.father), bp)
            self.assertEqual(a.acknowledge(self.value, bp)["state"], "dual_reserved")
            self.assertEqual(a.status(), b.status())
        finally:
            a.close(); b.close()

    def test_conflicting_request_and_parent_lock(self):
        a = self.open(self.a)
        try:
            a.reserve(self.value, local_head=self.mother)
            newer = dict(self.mother, revision=7)
            with self.assertRaises(ValueError):
                a.reserve(birth.proposal("5"*64, newer, self.father), local_head=newer)
            with self.assertRaises(ValueError):
                a.reserve(birth.proposal("6"*64, self.mother, self.father), local_head=self.mother)
            with self.assertRaises(ValueError):
                a.reserve(birth.proposal("7"*64, self.father, self.mother), local_head=self.mother)
            self.assertEqual(len(a.status()), 1)
        finally:
            a.close()

    def test_forged_receipt_and_head_mismatch(self):
        a = self.open(self.a)
        try:
            with self.assertRaises(ValueError):
                a.reserve(self.value, local_head=dict(self.mother, revision=7))
            ap = a.reserve(self.value, local_head=self.mother)
            with self.assertRaises(ValueError):
                a.acknowledge(self.value, ap)
            self.assertEqual(a.status()[0]["state"], "local_reserved")
            a.db.execute("UPDATE reservations SET local_proof=?", ("0"*128,))
            with self.assertRaises(ValueError):
                a.status()
            with self.assertRaises(ValueError):
                a.reserve(self.value, local_head=self.mother)
        finally:
            a.close()

    def test_rollback_no_reservation_after_failed_insert(self):
        a = self.open(self.a)
        try:
            a.db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON reservations BEGIN SELECT RAISE(ABORT,'fault'); END")
            import sqlite3
            with self.assertRaises(sqlite3.IntegrityError):
                a.reserve(self.value, local_head=self.mother)
            self.assertEqual(a.status(), [])
        finally:
            a.close()
