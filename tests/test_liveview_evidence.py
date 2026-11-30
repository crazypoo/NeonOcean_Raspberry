import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from services.liveview_evidence import snapshot,EvidenceSampler
from deployment.liveview_soak import read_media

class EvidenceTests(unittest.TestCase):
    def fake(self):
        d={"source":"aquarium","encoder":"software","iceConnection":"completed",
           "peerConnection":"connected","dtls":"connected","rtpOutputPackets":8,
           "captureFrames":4,"encoderOutputFrames":4,"captureFps":5,
           "token":"secret","sdp":"private","remote":"192.168.1.4","candidate":"private",
           "captureReadbackUs":float("inf")}
        return SimpleNamespace(peer={"started":1.2,"token":"secret","sid":"private"},
                               retiring=None,diagnostics=lambda _:d,
                               capabilities=lambda:{"mediaBusy":True})

    def test_allowlisted_private_evidence(self):
        d=snapshot(self.fake())
        row=d["peers"][0]
        self.assertEqual(d["activeViewers"],1)
        self.assertEqual(d["encoderInstances"],1)
        self.assertEqual(row["rtpOutputPackets"],8)
        self.assertNotIn("captureReadbackUs",row)
        for secret in ("token","sdp","candidate","remote","sid"):
            self.assertNotIn(secret,row)
        self.assertNotIn("192.168.1.4",json.dumps(d))

    def test_atomic_snapshot_and_sample_cadence(self):
        with tempfile.TemporaryDirectory() as tmp:
            now=[0]
            sampler=EvidenceSampler(tmp,lambda:now[0])
            sampler.tick(self.fake())
            path=Path(tmp,"liveview-health.json")
            self.assertTrue(path.is_file())
            self.assertFalse(Path(tmp,".liveview-health.tmp").exists())
            old=path.read_bytes()
            now[0]=4
            sampler.tick(self.fake())
            self.assertEqual(old,path.read_bytes())
            now[0]=6
            sampler.tick(self.fake())
            self.assertEqual(json.loads(path.read_text())["activeViewers"],1)

    def test_stale_and_oversized_media_samples(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp,"media")
            p.write_text(json.dumps({"timestamp":100,"peers":[]}))
            self.assertTrue(read_media(p,105))
            self.assertEqual(read_media(p,113),{})
            self.assertEqual(read_media(p,99),{})
            p.write_text("x"*32769)
            self.assertEqual(read_media(p,100),{})
