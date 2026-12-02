import tempfile
import unittest
import uuid
from pathlib import Path
from services import shared_identity as keys, shared_transaction as tx
from services import shared_settlement as s, shared_offline_apply as apply

class SharedSettlementTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.ak,self.a,ap=keys.device(self.root/"a")
        self.bk,self.b,bp=keys.device(self.root/"b")
        self.pins={self.a:ap,self.b:bp}
        self.value=dict(version=1,kind="migration_intent",id="1"*64,source=self.a,target=self.b,
                        sourceEpoch="2"*64,targetEpoch="3"*64,sourceRevision=1,targetRevision=2,
                        subject=str(uuid.uuid4()),species="orca",payloadDigest="4"*64)
        self.ledger=self.root/"ledger"
        self.body,self.proof=self.evidence(self.value)
    def evidence(self,value):
        body=s.statement(value,apply.sign(value,"exported",self.ak,self.pins),
                         apply.sign(value,"imported",self.bk,self.pins))
        return body,keys.sign(self.ak,s.transcript(body)).hex()
    def append(self,body=None,proof=None,head=2):
        return s.append(self.ledger,self.ak,body or self.body,proof or self.proof,self.pins,head,"f"*64)
    def test_replay_and_separate_owner(self):
        row=self.append()
        self.assertEqual(row,self.append())
        self.assertEqual(len(s.read_chain(self.ledger,self.a,self.pins)[0]),1)
        target=s.append(self.root/"target-ledger",self.bk,self.body,self.proof,self.pins,3,"e"*64)
        self.assertEqual(target["sequence"],1)
        with self.assertRaises(ValueError): self.append(head=3)
    def test_wrong_receipt(self):
        bad=dict(self.body,imported=self.body["exported"])
        with self.assertRaises(ValueError): self.append(bad,keys.sign(self.ak,s.transcript(bad)).hex())
    def test_second_subject_and_gap(self):
        self.append()
        body,proof=self.evidence(dict(self.value,id="9"*64,subject=str(uuid.uuid4())))
        self.assertEqual(self.append(body,proof)["sequence"],2)
        (self.ledger/"record-00000001.json").unlink()
        with self.assertRaises(ValueError): s.read_chain(self.ledger,self.a,self.pins)
    def test_reject_same_subject(self):
        self.append()
        body,proof=self.evidence(dict(self.value,id="9"*64))
        with self.assertRaises(ValueError): self.append(body,proof)
    def test_tamper(self):
        self.append()
        p=self.ledger/"record-00000001.json"
        row=s.private_read(p)
        row["record"]["head"]+=1
        p.write_bytes(tx.canonical(row))
        with self.assertRaises(ValueError): s.read_chain(self.ledger,self.a,self.pins)
    def test_separate_root(self):
        master=self.root/"world"
        master.mkdir()
        with self.assertRaises(ValueError): s.external_root(master/"ledger",master)
        with self.assertRaises(ValueError): s.external_root(self.root,master)
        self.assertEqual(s.external_root(self.ledger,master),self.ledger)
    def test_immutable_conflict(self):
        root=keys.private_dir(self.ledger)
        s.put_once(root,"fixed.json",{"n":1})
        s.put_once(root,"fixed.json",{"n":1})
        with self.assertRaises(ValueError): s.put_once(root,"fixed.json",{"n":2})
        self.assertEqual(s.private_read(root/"fixed.json"),{"n":1})
    def test_checkpoint_truncation_and_extension(self):
        self.append()
        witness=s.checkpoint(self.ledger,self.ak,self.pins)
        self.assertEqual(s.verify_checkpoint(self.ledger,self.a,self.pins,witness)["currentSequence"],1)
        body,proof=self.evidence(dict(self.value,id="9"*64,subject=str(uuid.uuid4())))
        self.append(body,proof)
        newer=s.checkpoint(self.ledger,self.ak,self.pins)
        self.assertEqual(s.verify_checkpoint(self.ledger,self.a,self.pins,witness)["currentSequence"],2)
        (self.ledger/"record-00000002.json").unlink()
        with self.assertRaises(ValueError): s.verify_checkpoint(self.ledger,self.a,self.pins,newer)
    def test_checkpoint_tamper(self):
        self.append()
        witness=s.checkpoint(self.ledger,self.ak,self.pins)
        witness["body"]["tip"]="0"*64
        with self.assertRaises(ValueError): s.verify_checkpoint(self.ledger,self.a,self.pins,witness)
