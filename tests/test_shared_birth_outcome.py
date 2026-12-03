import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from services import shared_identity as keys, shared_v2_capsule as cap
from services import shared_birth_outcome as outcome, shared_gestation_progress as progress

class SharedBirthOutcomeTests(unittest.TestCase):
    def test_terminal_proof_and_durable_ack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            mk,m,mp=keys.device(root/"m")
            fk,f,fp=keys.device(root/"f")
            pins={m:mp,f:fp}
            plan={"request":"a"*64,"childUUID":"b"*36,"childOwner":m,
                  "mother":{"uuid":"c"*36,"owner":m},"father":{"uuid":"d"*36,"owner":f},
                  "species":"humpback_whale"}
            binding={k:plan[k] for k in ("request","childUUID","childOwner")}
            binding["planDigest"]=cap.hash_value(plan)
            receipt=cap.signed(progress.DOMAIN,{"version":1,
                **{k:binding[k] for k in ("request","childUUID","planDigest")},
                "sequence":2,"previousDigest":"e"*64,"snapshotDigest":"f"*64,
                "ticks":90,"state":"born","remaining":0},mk)
            child={"uuid":plan["childUUID"],"parents":[plan["mother"]["uuid"],plan["father"]["uuid"]],
                   "species":plan["species"],"generation":1,"sex":"female",
                   "genome":{"hue":0.0,"size":1.0,"speed":1.0,"boldness":.4,"mutated":False},"bornAt":3}
            value={"version":1,**binding,"progress":receipt,"child":child}
            proof=cap.signed(outcome.DOMAIN,value,mk)
            self.assertEqual(outcome.verify(plan,proof,pins),value)
            ack=cap.signed(outcome.ACK,outcome.statement(plan,proof),fk)
            outcome.verify_ack(plan,proof,ack,pins)
            for bad in (cap.signed(outcome.DOMAIN,value,fk),
                        cap.signed(outcome.DOMAIN,{**value,"child":{**child,"parents":list(reversed(child["parents"]))}},mk),
                        cap.signed(outcome.DOMAIN,{**value,"progress":cap.signed(progress.DOMAIN,{**receipt["body"],"state":"gestating"},mk)},mk)):
                with self.assertRaises(ValueError): outcome.verify(plan,bad,pins)
            with self.assertRaises(ValueError): outcome.verify_ack(plan,proof,cap.signed(outcome.ACK,outcome.statement(plan,proof),mk),pins)
            path=root/"evidence";path.mkdir()
            with sqlite3.connect(root/"outcomes.sqlite3") as db:
                store=SimpleNamespace(db=db)
                self.assertFalse(outcome.record(store,path,plan,"mother",proof,None,pins)["settled"])
                done=outcome.record(store,path,plan,"mother",proof,ack,pins)
                self.assertTrue(done["settled"])
                self.assertEqual(done,outcome.record(store,path,plan,"mother",proof,None,pins))
                db.execute("DELETE FROM "+outcome.TABLE)
                db.execute("DROP TABLE "+outcome.TABLE)
                self.assertEqual(done,outcome.record(store,path,plan,"mother",proof,None,pins))
                self.assertFalse(done["resumeAllowed"])


    def test_release_continuation_rejects_remote_child_and_unfinished_brood(self):
        from unittest.mock import patch
        from services import shared_birth_release as release
        plan={"childUUID":"child","mother":{"uuid":"mother"},"father":{"uuid":"father"},"species":"humpback_whale"}
        body={"plan":plan,"role":"father","outcome":{"body":{"progress":{"body":{"state":"born"}}}}}
        data={"world":{"creatures":[{"uuid":"father"}]},"life":{"lineage":{},"broods":[]}}
        with patch.object(release,"require_inventory"):
            release.require_continuation(data,body)
            data["world"]["creatures"].append({"uuid":"child"})
            with self.assertRaises(ValueError): release.require_continuation(data,body)
            data["world"]["creatures"].pop()
            data["life"]["broods"].append({"sharedGestation":{"childUUID":"child"}})
            with self.assertRaises(ValueError): release.require_continuation(data,body)
