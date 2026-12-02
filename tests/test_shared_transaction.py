import tempfile
import unittest
from pathlib import Path
from services import shared_identity as keys, shared_transaction as tx

UID="12345678-1234-4234-8234-123456789abc"

class SharedTransactionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.ak,self.a,self.ap=keys.device(self.root/"a")
        self.bk,self.b,self.bp=keys.device(self.root/"b")
        self.pins={self.a:self.ap,self.b:self.bp}
        self.body={"version":1,"kind":"migration_intent","id":"1"*64,"source":self.a,"target":self.b,
                   "sourceEpoch":"2"*64,"targetEpoch":"3"*64,"sourceRevision":5,"targetRevision":6,
                   "subject":UID,"species":"orca","payloadDigest":"4"*64}
    def proof(self,phase,body=None):
        return keys.sign(self.bk if phase=="prepared" else self.ak,tx.transcript(self.body if body is None else body,phase)).hex()
    def open(self,side):
        return tx.Journal(self.root/("journal-a" if side==self.a else "journal-b"),self.pins,side)
    def prepare(self,j,body=None):
        body=self.body if body is None else body
        side="source" if j.local==self.a else "target"
        return j.prepare(body,self.proof("prepare",body),local_epoch=body[side+"Epoch"],local_revision=body[side+"Revision"])
    def test_dual_journal_commit_lost_ack_and_reopen(self):
        a,b=self.open(self.a),self.open(self.b)
        try:
            self.assertEqual(self.prepare(a),"prepare")
            self.assertEqual(self.prepare(b),"prepare")
            with self.assertRaises(ValueError): a.decide(self.body["id"],"commit",self.proof("commit"))
            receipt=self.proof("prepared")
            self.assertEqual(b.acknowledge(self.body["id"],receipt),"prepared")
            self.assertEqual(a.acknowledge(self.body["id"],receipt),"prepared")
            commit=self.proof("commit")
            self.assertEqual(a.decide(self.body["id"],"commit",commit),"commit")
            # Model a lost decision ACK: recipient still has PREPARED.
            self.assertEqual(b.unresolved()[0]["state"],"prepared")
        finally: a.close();b.close()
        a,b=self.open(self.a),self.open(self.b)
        try:
            self.assertEqual(a.unresolved()[0]["state"],"commit")
            self.assertFalse(a.unresolved()[0]["applied"])
            self.assertEqual(self.prepare(a),"commit")
            self.assertEqual(b.decide(self.body["id"],"commit",commit),"commit")
            self.assertEqual(b.decide(self.body["id"],"commit",commit),"commit")
            self.assertEqual(a.audit(),b.audit())
            with self.assertRaises(ValueError): b.decide(self.body["id"],"abort",self.proof("abort"))
            with self.assertRaises(ValueError): self.prepare(a,dict(self.body,id="9"*64))
        finally: a.close();b.close()
    def test_reconcile_lost_decision_after_reopen(self):
        a,b=self.open(self.a),self.open(self.b)
        try:
            self.prepare(a);self.prepare(b)
            receipt=self.proof("prepared")
            a.acknowledge(self.body["id"],receipt)
            a.decide(self.body["id"],"commit",self.proof("commit"))
            packet=a.evidence(self.body["id"])
            self.assertEqual(b.reconcile(self.a,packet),{"state":"commit","applied":False})
            self.assertEqual(b.reconcile(self.a,packet),{"state":"commit","applied":False})
            self.assertEqual(a.evidence(self.body["id"]),b.evidence(self.body["id"]))
            with self.assertRaises(ValueError): b.reconcile("f"*64,packet)
            with self.assertRaises(ValueError): b.reconcile(self.a,dict(packet,decision="abort",decisionProof=self.proof("abort")))
        finally: a.close();b.close()
        b=self.open(self.b)
        try: self.assertEqual(b.unresolved()[0]["state"],"commit")
        finally: b.close()

    def test_abort_and_conflicting_id_and_scope(self):
        a=self.open(self.a)
        try:
            with self.assertRaises(ValueError): a.prepare(self.body,self.proof("prepare"),local_epoch="0"*64,local_revision=5)
            self.prepare(a)
            with self.assertRaises(ValueError): self.prepare(a,dict(self.body,payloadDigest="5"*64))
            with self.assertRaises(ValueError): a.acknowledge(self.body["id"],self.proof("prepare"))
            self.assertEqual(a.decide(self.body["id"],"abort",self.proof("abort")),"abort")
            self.assertEqual(a.unresolved(),[])
            self.assertEqual(self.prepare(a,dict(self.body,id="9"*64)),"prepare")
        finally: a.close()
    def test_sqlite_rollback_does_not_leave_prepare(self):
        a=self.open(self.a)
        try:
            with self.assertRaises(RuntimeError):
                with a.atomic():
                    a.db.execute("INSERT INTO intents(id,digest,subject,source,target,body,prepare) VALUES(?,?,?,?,?,?,?)",
                                 ("invalid","invalid",UID,self.a,self.b,b"{}","invalid"))
                    raise RuntimeError("fault injection")
            self.assertEqual(a.unresolved(),[])
        finally: a.close()
        a=self.open(self.a)
        try: self.assertEqual(a.audit(),[])
        finally: a.close()

    def test_corrupt_persisted_prepare_blocks_all_transitions(self):
        a=self.open(self.a)
        try:
            self.prepare(a)
            a.db.execute("UPDATE intents SET prepare=? WHERE id=?",("0"*128,self.body["id"]))
            for operation in (
                lambda:self.prepare(a),
                lambda:a.acknowledge(self.body["id"],self.proof("prepared")),
                lambda:a.decide(self.body["id"],"abort",self.proof("abort")),
                lambda:a.evidence(self.body["id"]),
                a.audit,a.unresolved,
            ):
                with self.assertRaises(ValueError): operation()
            self.assertEqual(a.db.execute("SELECT prepared,decision FROM intents").fetchone(),(None,None))
        finally: a.close()

    def test_forged_abort_cannot_release_subject_reservation(self):
        a=self.open(self.a)
        try:
            self.prepare(a)
            a.db.execute("UPDATE intents SET decision='abort',decision_proof=? WHERE id=?",("0"*128,self.body["id"]))
            with self.assertRaises(ValueError): self.prepare(a,dict(self.body,id="9"*64))
            with self.assertRaises(ValueError): a.unresolved()
            self.assertEqual(a.db.execute("SELECT COUNT(*) FROM intents").fetchone()[0],1)
        finally: a.close()

    def test_corrupt_subject_index_cannot_allow_duplicate_reservation(self):
        a=self.open(self.a)
        try:
            self.prepare(a)
            a.db.execute("UPDATE intents SET subject=? WHERE id=?",("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",self.body["id"]))
            with self.assertRaises(ValueError): self.prepare(a,dict(self.body,id="9"*64))
            with self.assertRaises(ValueError): a.audit()
            self.assertEqual(a.db.execute("SELECT COUNT(*) FROM intents").fetchone()[0],1)
        finally: a.close()

    def test_orphan_local_decision_proof_blocks_reconcile(self):
        a,b=self.open(self.a),self.open(self.b)
        try:
            self.prepare(a);self.prepare(b)
            a.acknowledge(self.body["id"],self.proof("prepared"))
            packet=a.evidence(self.body["id"])
            b.db.execute("UPDATE intents SET decision_proof=? WHERE id=?",("0"*128,self.body["id"]))
            with self.assertRaises(ValueError): b.reconcile(self.a,packet)
            self.assertIsNone(b.db.execute("SELECT prepared FROM intents").fetchone()[0])
        finally: a.close();b.close()
