import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from services import shared_contract as wire, shared_projection as projection, shared_session as session, shared_status as status, shared_peer as peer

LOCAL="a"*64
REMOTE="b"*64
ACTIVATION="c"*64
UID="12345678-1234-4234-8234-123456789abc"

def desc():
    return {"ocean":"atlantic","biome":"atlantic_shelf","engine":"lab","ledger":"five","resourceDigest":"f"*64,"mode":"pet","clockRatio":1}

def frame(owner=REMOTE,revision=4):
    return {"owner":owner,"activation":ACTIVATION,"revision":revision,"capacity":100,
            "rows":[{"uuid":UID,"species":"orca","position":[100.0,200.0]}]}

class SharedProjectionTests(unittest.TestCase):
    def test_legacy_peer_builder_keeps_runtime_capacity_alias(self):
        # shared_peer.update_projection historically calls this module-level
        # helper; capacity profile migration must not remove that API.
        with patch.dict("os.environ", {"NEONOCEAN_SCALE_POPULATION": "100"}):
            self.assertEqual(projection.runtime_limit(), 100)

    def test_peer_projection_uses_persisted_capacity_and_rejects_drift(self):
        # The autonomous manager supplies the world-persisted profile.  Keep
        # the test at the peer boundary so a process environment change cannot
        # silently replace that envelope capacity between heartbeats.
        server=peer.Server.__new__(peer.Server)
        server.projection_capacity=220
        server.identity=(None,LOCAL,None)
        server.activation=ACTIVATION
        server.local_frame=None
        server.local_deadline=0
        server.stop=threading.Event()
        server.lock=threading.Lock()
        server.update_projection(1,[])
        self.assertEqual(server.local_frame["capacity"],220)
        with self.assertRaises(ValueError): server.update_projection(2,[],100)
        with self.assertRaises(ValueError): server.update_projection(2,[],221)

    def test_negotiated_downgrade_and_signed_capability(self):
        extended=wire.offer(True)
        self.assertEqual(wire.negotiate(extended,wire.offer())["capabilities"],["observe_v1"])
        self.assertEqual(wire.negotiate(extended,dict(extended,maxFrameBytes=512))["capabilities"],["observe_v1"])
        agreed=wire.negotiate(extended,extended)
        self.assertEqual(agreed["capabilities"],["observe_v1","projection_v1"])
        fields=(LOCAL,REMOTE,"1"*64,"2"*64,REMOTE)
        self.assertNotEqual(wire.transcript(*fields,agreed),wire.transcript(*fields,wire.offer()))

    def test_frames_reject_impersonation_conflict_and_extras(self):
        row={"agreed":wire.offer(True),"deadline":20}
        projection.accept(row,frame(),REMOTE,0)
        projection.accept(row,frame(),REMOTE,1)
        changed=frame();changed["rows"][0]["position"][0]=111
        for invalid in (changed,frame(LOCAL),frame(revision=3),dict(frame(),activation="d"*64)):
            with self.assertRaises(ValueError): projection.accept(row,invalid,REMOTE,2)
        for name,value in (("health",100),("position",[float("nan"),0]),("species","../orca")):
            invalid=frame(revision=5);invalid["rows"][0][name]=value
            with self.assertRaises(ValueError): projection.accept(row,invalid,REMOTE,2)
        with self.assertRaises(ValueError): projection.accept(row,dict(frame(revision=5),capacity=221),REMOTE,2)
        projection.accept(row,frame(revision=5),REMOTE,3)

    def test_expiry_and_redaction(self):
        now=[0]
        sessions=session.Sessions(lambda:now[0])
        token=sessions.admit({"role":"guest_observe","peer":REMOTE,"agreed":wire.offer(True)},desc(),desc())
        projection.accept(sessions.rows[REMOTE],frame(),REMOTE,now[0])
        local=frame(LOCAL);local["rows"]=[]
        exported=projection.export(sessions,local,desc(),0)
        self.assertEqual(exported["visitorCount"],1)
        self.assertEqual(len(exported["topology"]["regions"]),2)
        raw={"members":1,**exported}
        out=status.summary(raw)
        self.assertEqual(out["members"],1)
        self.assertEqual(out["visitors"],1)
        from services import shared_display
        cfg={"version":1,"screens":[{"peer":owner,"originMm":[170*i,0],"activeMm":[160,90],"bezelMm":[5,5,5,5],"pixels":[1280,720]} for i,owner in enumerate((LOCAL,REMOTE))]}
        raw["displayLayout"]=shared_display.preview(cfg,raw["topology"],LOCAL)
        out=status.summary(raw)
        self.assertEqual(len(out["displayLayout"]["screens"]),2)
        self.assertNotIn(LOCAL,json.dumps(out["displayLayout"]))
        self.assertNotIn(REMOTE,json.dumps(out["displayLayout"]))
        invalid=copy.deepcopy(raw);invalid["displayLayout"]["localPeer"]="f"*64
        self.assertNotIn("displayLayout",status.summary(invalid))
        text=json.dumps(out)
        for secret in (token,REMOTE,UID):
            self.assertNotIn(secret,text)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);scope={"worldId":"legacy","worldEpoch":2}
            status.publish(root,scope,raw,now=100)
            self.assertEqual(status.query(root,scope,101),{**out,"displayTilePresented":False})
            expired_preview=status.query(root,scope,105.5)
            self.assertTrue(expired_preview["available"])
            self.assertEqual(expired_preview["visitors"],0)
            self.assertNotIn("displayLayout",expired_preview)
            self.assertFalse(status.query(root,scope,107)["available"])
            self.assertFalse(status.query(root,dict(scope,worldEpoch=3),101)["available"])
            status.remove(root)
            self.assertFalse(status.query(root,scope,101)["available"])
        now[0]=5
        expired=projection.export(sessions,local,desc(),5)
        self.assertEqual(expired["visitorCount"],0)
        self.assertEqual(len(expired["topology"]["regions"]),1)
        sessions.remove(REMOTE,token)
        self.assertEqual(sessions.status()["members"],0)


    def test_delta_negotiation_and_reconstruction(self):
        extended=wire.offer(True,delta=True)
        agreed=wire.negotiate(extended,extended)
        self.assertIn(wire.DELTA_CAP,agreed["capabilities"])
        self.assertEqual(wire.negotiate(extended,wire.offer(True)),wire.offer(True))
        self.assertEqual(wire.negotiate(extended,wire.offer()),wire.offer())
        self.assertNotIn(wire.DELTA_CAP,wire.negotiate(extended,dict(extended,maxFrameBytes=512))["capabilities"])
        self.assertEqual(wire.negotiate(extended,dict(extended,capabilities=["observe_v1",wire.DELTA_CAP]))["capabilities"],["observe_v1"])
        full=frame()
        full["rows"]=[{"uuid":f"{i:08x}-1234-4234-8234-123456789abc","species":"orca","position":[100.,200.]} for i in range(8)]
        row={"agreed":agreed,"deadline":20}
        self.assertEqual(projection.encode(full,None,agreed),full)
        projection.accept(row,full,REMOTE,0)
        next_frame=copy.deepcopy(full)
        next_frame["revision"]=5
        next_frame["rows"].pop(0)
        next_frame["rows"][0]["position"]=[111.,222.]
        delta=projection.encode(next_frame,full,agreed)
        self.assertEqual(delta["baseRevision"],4)
        self.assertEqual(len(delta["upsert"]),1)
        self.assertEqual(len(delta["removed"]),1)
        self.assertLess(len(json.dumps(delta)),len(json.dumps(next_frame)))
        self.assertEqual(projection.accept(row,delta,REMOTE,1),next_frame)
        self.assertEqual(projection.encode(next_frame,full,wire.offer(True)),next_frame)
        unchanged=projection.encode(next_frame,next_frame,agreed)
        self.assertEqual(unchanged["baseRevision"],5)
        self.assertEqual(projection.accept(row,unchanged,REMOTE,2),next_frame)
        self.assertEqual(row["projectionDeadline"],7)

    def test_delta_rejects_missing_base_replay_and_partial_mutation(self):
        agreed=wire.offer(True,delta=True)
        full=frame()
        row={"agreed":agreed,"deadline":20}
        delta={"owner":REMOTE,"activation":ACTIVATION,"capacity":100,"revision":5,
               "baseRevision":4,"removed":[],"upsert":[]}
        with self.assertRaises(ValueError): projection.accept(row,delta,REMOTE,0)
        projection.accept(row,full,REMOTE,0)
        original=copy.deepcopy(row)
        bad=[dict(delta,baseRevision=3),dict(delta,revision=3),dict(delta,activation="e"*64),
             dict(delta,removed=[UID,UID]),dict(delta,removed=["aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"]),
             dict(delta,removed=[UID],upsert=[dict(full["rows"][0],position=[1,2])]),
             dict(delta,upsert=[dict(full["rows"][0],position=[float("nan"),0])]),
             dict(delta,revision=4,removed=[UID]),dict(delta,extra=True)]
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises(ValueError): projection.accept(row,value,REMOTE,1)
                self.assertEqual(row,original)
        legacy={"agreed":wire.offer(True),"deadline":20,"projection":full}
        with self.assertRaises(ValueError): projection.accept(legacy,delta,REMOTE,1)
        projection.accept(row,delta,REMOTE,1)
        with self.assertRaises(ValueError): projection.accept(row,delta,REMOTE,2)
        self.assertEqual(row["projection"]["revision"],5)
        self.assertEqual(row["projectionDeadline"],6)
