import os
import tempfile
import time
import unittest
from pathlib import Path
from services.liveview_capture import HEADER,LatestFrame,profile,pipeline_description
from services.liveview_wire import validate,LiveWireError
from test_liveview_wire import OFFER,SID

class CaptureTests(unittest.TestCase):
    def test_profiles_and_pipeline(self):
        self.assertEqual(profile("standard","software"),(320,180,5,300))
        self.assertEqual(profile("standard","v4l2"),(640,360,10,700))
        pipe=pipeline_description("software",320,180,5,300,102)
        self.assertIn("max-buffers=1",pipe)
        self.assertIn("leaky-type=downstream",pipe)
        self.assertIn("config-interval=-1",pipe)
        self.assertIn("x264enc",pipe)
        self.assertIn("v4l2h264enc",pipeline_description("v4l2",640,360,10,700,102))

    def test_latest_slot(self):
        with tempfile.TemporaryDirectory() as root:
            frame=LatestFrame(root,SID,320,180,5)
            slot=Path(root)/"liveview-frame.rgb"
            payload=b"\x01"*(320*180*3)
            def publish(seq,identity=SID,body=payload):
                tmp=Path(root)/"test.tmp"
                tmp.write_bytes(HEADER.pack(b"NLV1",identity.encode(),seq,320,180,1000)+body)
                os.replace(tmp,slot)
            self.assertIsNone(frame.read())
            publish(1)
            self.assertEqual(frame.read(),payload)
            self.assertEqual(frame.readback_us,1000)
            self.assertIsNone(frame.read())
            publish(4)
            self.assertEqual(frame.read(),payload)
            self.assertEqual(frame.dropped,2)
            publish(5,identity="00000000-0000-4000-8000-000000000002")
            self.assertIsNone(frame.read())
            publish(6,body=b"short")
            self.assertIsNone(frame.read())
            publish(7)
            os.utime(slot,(time.time()-2,time.time()-2))
            self.assertIsNone(frame.read())
            frame.close()
            self.assertFalse(slot.exists())
            self.assertFalse((Path(root)/"liveview-capture.json").exists())

    def test_new_wire_is_bounded(self):
        offer={"op":"offer","version":1,"sessionId":SID,"sdp":OFFER}
        self.assertEqual(validate(offer),offer)
        actual=dict(offer,source="aquarium",encoder="v4l2",profile="standard")
        self.assertEqual(validate(actual),actual)
        for bad in (dict(actual,source="desktop"),dict(actual,profile="4k"),dict(actual,encoder="remote"),dict(offer,encoder="v4l2")):
            with self.assertRaises(LiveWireError): validate(bad)
        quality={"op":"quality","version":1,"sessionId":SID,"fps":3,"bitrateKbps":200}
        self.assertEqual(validate(quality),quality)
        for bad in (dict(quality,fps=True),dict(quality,bitrateKbps=100000)):
            with self.assertRaises(LiveWireError): validate(bad)
