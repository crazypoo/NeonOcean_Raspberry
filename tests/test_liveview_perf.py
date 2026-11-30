import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from services.liveview_capture import LatestFrame, encoder_description, pipeline_description
from services.liveview_health import EncoderQualification, MediaProgress, annexb_evidence
from services.liveview_wire import validate, LiveWireError
from services.liveview import LiveTestService
from test_liveview_wire import SID, OFFER

class PerfTests(unittest.TestCase):
    def test_probe_requires_sustained_constrained_baseline(self):
        def nal(kind, body):
            return b"\x00\x00\x00\x01"+bytes([kind])+body
        sps=nal(0x67,b"\x42\xe0\x1f\xaa")
        pps=nal(0x68,b"\xaa")
        idr=nal(0x65,b"\xaa")
        delta=nal(0x41,b"\xbb")
        self.assertFalse(annexb_evidence(sps+pps+idr)["encoded"])
        good=sps+pps+idr+delta*11+idr
        self.assertTrue(annexb_evidence(good)["encoded"])
        self.assertFalse(annexb_evidence(good.replace(b"\x42\xe0\x1f",b"\x64\x00\x1f"))["encoded"])

    def test_progress_distinguishes_capture_encoder_and_rtp(self):
        now=[0.0]
        p=MediaProgress(lambda:now[0])
        now[0]=9
        self.assertEqual(p.fault(False),"live_capture_frame_timeout")
        p=MediaProgress(lambda:now[0])
        for _ in range(3): p.advance("capture")
        now[0]+=6
        p.advance("capture")
        self.assertEqual(p.fault(False),"live_encoder_output_timeout")
        for _ in range(3): p.advance("encoded")
        self.assertIsNone(p.fault(False))
        self.assertEqual(p.fault(True),"live_rtp_output_timeout")
        p.advance("rtp")
        self.assertIsNone(p.fault(True))

    def test_probe_serialized_and_cached(self):
        enter=threading.Event()
        release=threading.Event()
        now=[0.0]
        calls=[]
        def fake(encoder,quality):
            calls.append((encoder,quality))
            enter.set()
            release.wait(2)
            return {"hardwareEncodingVerified":True,"encoded":True}
        q=EncoderQualification(fake,lambda:now[0])
        try:
            self.assertEqual(q.request("low")["state"],"probing")
            self.assertTrue(enter.wait(1))
            self.assertEqual(q.request("low")["state"],"probing")
            self.assertEqual(q.request("standard")["state"],"busy")
            release.set()
            deadline=time.monotonic()+2
            while q.busy() and time.monotonic()<deadline:
                time.sleep(.01)
            self.assertEqual(q.status("low")["state"],"verified")
            self.assertEqual(q.request("low")["state"],"verified")
            self.assertEqual(calls,[("v4l2","low")])
            q.invalidate("low")
            self.assertEqual(q.request("low")["state"],"failed")
            now[0]=61
            self.assertEqual(q.status("low")["state"],"unknown")
        finally:
            release.set()

    def test_frame_reader_does_not_recreate_revoked_lease(self):
        with tempfile.TemporaryDirectory() as root:
            reader=LatestFrame(root,SID,320,180,5)
            reader.close()
            reader.last_renew=0
            self.assertIsNone(reader.read(renew=False))
            self.assertFalse((Path(root)/"liveview-capture.json").exists())

    def test_probe_wire_and_retirement_fence(self):
        cmd={"op":"probe","version":1,"profile":"low"}
        self.assertEqual(validate(cmd),cmd)
        for invalid in (dict(cmd,profile="4k"),dict(cmd,profile=[]),dict(cmd,sessionId=SID)):
            with self.assertRaises(LiveWireError): validate(invalid)
        with patch.dict("os.environ",{"NEONOCEAN_LIVE_TEST":"0"}):
            service=LiveTestService(lambda *_:True)
        service.reason=None
        service.v4l2_available=True
        service.retiring=SID
        address={"_remote":"192.168.1.2","_local":"192.168.1.3"}
        self.assertEqual(service.command(b"x","owner",dict(cmd,**address))["state"],"busy")
        with self.assertRaisesRegex(LiveWireError,"live_encoder_busy"):
            service.command(b"x","owner",dict(address,op="offer",sessionId=SID,sdp=OFFER))

    def test_h264_pipeline_uses_caps_not_conflicting_profile_control(self):
        desc=encoder_description("v4l2",5,300)
        self.assertNotIn("h264_profile=0",desc)
        pipe=pipeline_description("v4l2",320,180,5,300,102)
        self.assertIn("profile=(string)constrained-baseline,level=(string)3.1",pipe)
        self.assertIn("packetization-mode=(string)1",pipe)
        self.assertIn("block=false",pipe)
        self.assertIn("max-buffers=1",pipe)
