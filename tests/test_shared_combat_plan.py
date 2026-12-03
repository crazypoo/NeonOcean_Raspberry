import copy
import tempfile
import unittest
from pathlib import Path
from services import shared_combat_plan as combat, shared_identity as keys
from test_shared_transfer_lab import data,snapshot,REPO,UID

OTHER="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"

class SharedCombatPlanTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        self.ak,self.a,ap=keys.device(root/"a")
        self.bk,self.b,bp=keys.device(root/"b")
        self.pins={self.a:ap,self.b:bp}
        self.src,self.dst=data(True),data(True)
        row=self.dst["life"]["lineage"].pop(UID)
        row["uuid"]=OTHER
        self.dst["life"]["lineage"][OTHER]=row
        self.dst["world"]["creatures"][0]["uuid"]=OTHER
        self.dst["balance"]["bodyShadowMasses"]={OTHER:12.5}
        for d,uid,species in ((self.src,UID,"orca"),(self.dst,OTHER,"seal")):
            d["world"]["creatures"][0].update(spec={"id":species,"min_y":80,"max_y":400},
                                              stage="adult",action="cruise",health=90,energy=80,
                                              protected=False,parents=[],partner_uuid="",brooding=False)
            d["life"]["lineage"][uid]["species_id"]=species
            d["ecology"]["predation_enabled"]=True
        self.context=dict(source_owner=self.a,target_owner=self.b,source_epoch="1"*64,
                          target_epoch="2"*64,request_id="3"*64,now=1001)
    def args(self):
        return snapshot(self.src,1),snapshot(self.dst,2),UID,OTHER,REPO
    def preview(self):
        return combat.preview(*self.args(),**self.context)
    def proof(self):
        p=self.preview()
        self.assertTrue(p["candidate"],p["reasons"])
        return {self.a:keys.sign(self.ak,combat.transcript(p["body"],self.a)).hex(),
                self.b:keys.sign(self.bk,combat.transcript(p["body"],self.b)).hex()}
    def test_signed_candidate_never_permits_attack(self):
        original=copy.deepcopy((self.src,self.dst))
        proofs=self.proof()
        result=combat.verify_pair(*self.args(),proofs,self.pins,trusted_owners={self.a,self.b},**self.context)
        self.assertTrue(result["bilateralEvidence"])
        for flag in ("attackAllowed","deathAllowed","ecologyWrites"):
            self.assertFalse(result[flag])
        self.assertEqual((self.src,self.dst),original)
    def test_protected_mode_and_disabled_predation(self):
        self.dst["world"]["creatures"][0]["protected"]=True
        self.assertIn("subject_protected_or_unready",self.preview()["reasons"])
        self.dst["world"]["creatures"][0]["protected"]=False
        self.src["ecology"]["predation_enabled"]=False
        self.assertIn("predation_disabled",self.preview()["reasons"])
        self.src["ecology"]["predation_enabled"]=True
        self.dst["life"]["mode"]="pet"
        self.assertIn("protected_mode",self.preview()["reasons"])
    def test_trust_missing_and_stale_head_signature(self):
        proofs=self.proof()
        with self.assertRaisesRegex(ValueError,"offline trust"):
            combat.verify_pair(*self.args(),proofs,self.pins,trusted_owners={self.a},**self.context)
        self.dst["world"]["creatures"][0]["health"]=89
        with self.assertRaisesRegex(ValueError,"proof rejected"):
            combat.verify_pair(*self.args(),proofs,self.pins,trusted_owners={self.a,self.b},**self.context)
    def test_recovery_cooldown_and_pack_exclusion(self):
        self.src["ecology"]["hunt_cooldown"][UID]=110
        self.assertIn("subject_protected_or_unready",self.preview()["reasons"])
        self.src["ecology"]["hunt_cooldown"].clear()
        self.dst["world"]["creatures"][0]["combat_recover_until"]=101
        self.assertIn("subject_protected_or_unready",self.preview()["reasons"])
        self.dst["world"]["creatures"][0]["combat_recover_until"]=0
        self.dst["world"]["creatures"][0]["spec"]["id"]="humpback_whale"
        self.dst["life"]["lineage"][OTHER]["species_id"]="humpback_whale"
        self.assertIn("species_not_in_pilot",self.preview()["reasons"])
