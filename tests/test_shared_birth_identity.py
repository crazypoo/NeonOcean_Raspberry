import copy
import unittest
from services.shared_birth_identity import proposal


class SharedBirthIdentityTests(unittest.TestCase):
    def setUp(self):
        self.mother = {"owner": "a"*64, "epoch": "1"*64, "revision": 4,
                       "headDigest": "3"*64, "uuid": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}
        self.father = {"owner": "b"*64, "epoch": "2"*64, "revision": 5,
                       "headDigest": "4"*64, "uuid": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"}
        self.request = "5"*64

    def test_replay_and_maternal_owner(self):
        before = copy.deepcopy((self.mother, self.father))
        first = proposal(self.request, self.mother, self.father)
        self.assertEqual(first, proposal(self.request, self.mother, self.father))
        self.assertEqual(first["body"]["childOwner"], self.mother["owner"])
        self.assertFalse(first["birthAllowed"])
        self.assertFalse(first["ecologyWrites"])
        self.assertEqual(before, (self.mother, self.father))

    def test_head_change_changes_digest_not_child(self):
        first = proposal(self.request, self.mother, self.father)
        later = proposal(self.request, dict(self.mother, revision=8, headDigest="6"*64), self.father)
        self.assertEqual(first["body"]["childUUID"], later["body"]["childUUID"])
        self.assertNotEqual(first["digest"], later["digest"])
        self.assertNotEqual(first["body"]["childUUID"], proposal("7"*64, self.mother, self.father)["body"]["childUUID"])

    def test_reject_duplicate_parent_or_owner(self):
        for edit in ({"owner": self.mother["owner"]}, {"uuid": self.mother["uuid"]}):
            with self.assertRaises(ValueError):
                proposal(self.request, self.mother, dict(self.father, **edit))

    def test_reject_malformed_authority(self):
        for edit in ({"epoch": "x"*64}, {"revision": True}, {"revision": 2**53},
                     {"headDigest": "bad"}, {"uuid": "bad"}, {"unexpected": 1}):
            with self.assertRaises(ValueError):
                proposal(self.request, dict(self.mother, **edit), self.father)
        with self.assertRaises(ValueError):
            proposal("bad", self.mother, self.father)

    def test_parent_role_changes_identity(self):
        first = proposal(self.request, self.mother, self.father)
        reverse = proposal(self.request, self.father, self.mother)
        self.assertNotEqual(first["body"]["childUUID"], reverse["body"]["childUUID"])
        self.assertEqual(reverse["body"]["childOwner"], self.father["owner"])
