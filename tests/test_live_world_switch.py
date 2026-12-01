import json
import threading
import time
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from deployment.live_world_switch import LiveSwitch,eligible,receipt_valid

class LiveWorldSwitchTests(unittest.TestCase):
    def test_eligibility_and_receipt_fences(self):
        env={"NEONOCEAN_LIVE_WORLD_SWITCH":"1"}
        bg=SimpleNamespace(enabled=True,roots={"b":{}},locks={"b":object()})
        cmd={"op":"world_switch","worldId":"b"}
        self.assertTrue(eligible(env,bg,cmd))
        self.assertFalse(eligible(dict(env,NEONOCEAN_LIVE_CAPTURE="1"),bg,cmd))
        self.assertFalse(eligible(env,bg,dict(cmd,worldId="c")))
        req={"session":"s","nonce":"n","requestId":"r","source":"a","target":"b"}
        ack=dict(req,version=1,phase="bind",ok=True)
        self.assertTrue(receipt_valid(ack,req,"bind"))
        self.assertFalse(receipt_valid(dict(ack,nonce="old"),req,"bind"))
        self.assertFalse(receipt_valid(dict(ack,ok=False),req,"bind"))
        self.assertFalse(receipt_valid(ack,req,"release"))

    def test_prepared_heads_and_first_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            env={"NEONOCEAN_"+k+"_ROOT":str(root/k) for k in ("WORLD","SCENE","ECOLOGY","OTA")}
            bg=SimpleNamespace(session="s",roots={"b":{k.lower():str(root/"b"/k) for k in ("WORLD","SCENE","ECOLOGY","OTA")}})
            cmd={"op":"world_switch","requestId":"r","worldId":"b"}
            class Worlds:
                heads={"a":2,"b":4}
                state={"active":"a","pending":cmd,"revision":7,"activationEpoch":9}
                def snapshot(self,key): return {"snapshotId":self.heads[key],"headSnapshotId":self.heads[key]}
                def activate_live(self,source,command,revision,heads):
                    assert source=="a" and command==cmd and revision==7 and heads==self.heads
                    self.state={"active":"b","last":{"state":"activating","command":cmd},"revision":8,"activationEpoch":10}
                    return self.state
                def finish(self,key,success):
                    assert key=="b" and success
                    self.state={"active":"b","last":{"state":"completed","command":cmd},"revision":9,"activationEpoch":11}
                def read(self): return self.state
            worlds=Worlds()
            switch=LiveSwitch(root,None,bg,worlds,env,worlds.state)
            def phase(name,fields):
                if name=="prepare":
                    worlds.heads={"a":3,"b":5}
                    return {"targetHead":5}
                if name=="bind": return {"worldId":"b","worldEpoch":10}
                if name=="verify": return {"frameWorldScope":{"worldId":"b","worldEpoch":10}}
                return {"worldId":"b","worldEpoch":11,"frameWorldScope":{"worldId":"a","worldEpoch":11}}
            switch.phase=phase
            self.assertTrue(switch.prepare())
            switch.activate_and_bind(require_frame=True)
            with self.assertRaisesRegex(ValueError,"first target frame"): switch.release(require_frame=True)
            switch.phase=lambda name,fields: {"worldId":"b","worldEpoch":11,"frameWorldScope":{"worldId":"b","worldEpoch":11}}
            switch.release(require_frame=True)

    def test_file_handshake_ignores_stale_nonce(self):
        from services.neonpack import atomic_json
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            env={"NEONOCEAN_"+k+"_ROOT":str(root/k) for k in ("WORLD","SCENE","ECOLOGY","OTA")}
            bg=SimpleNamespace(session="s",roots={"b":{}})
            state={"active":"a","pending":{"op":"world_switch","worldId":"b","requestId":"r"},"revision":7}
            switch=LiveSwitch(root,SimpleNamespace(poll=lambda:None),bg,None,env,state)
            def respond():
                path=root/"live-switch.json"
                end=time.monotonic()+2
                while not path.exists() and time.monotonic()<end: time.sleep(.005)
                if not path.exists(): return
                req=json.loads(path.read_text())
                ack=root/"live-switch-ack.json"
                atomic_json(ack,dict(req,nonce="old",ok=True))
                time.sleep(.12)
                atomic_json(ack,dict(req,ok=True))
            thread=threading.Thread(target=respond)
            thread.start()
            try:
                result=switch.phase("prepare",{},timeout=2)
                self.assertIsNotNone(result)
                self.assertEqual(result["nonce"],switch.request["nonce"])
            finally: thread.join()
