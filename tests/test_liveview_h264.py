import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace
from services.liveview_h264 import (minimum_level,default_level,parse_profile_level,
    profile_level_id,choose_codec,valid_actual_level,checked_probe_id)
from services.liveview_wire import offer_codecs,answer_codec,LiveWireError
from services.liveview_capture import encoder_caps,pipeline_description,profile
from deployment.probe_liveview_encoder import probe
from test_liveview_wire import OFFER

class LevelTests(unittest.TestCase):
    def test_real_profile_minimums(self):
        self.assertEqual(minimum_level(320,180,5,300),"1.2")
        self.assertEqual(minimum_level(640,360,10,700),"2.2")
        self.assertEqual(default_level(320,180,5,300),"3.1")
        self.assertEqual(default_level(640,360,10,700),"3.1")
        self.assertEqual(minimum_level(640,480,10,10000),"3")
        self.assertFalse(valid_actual_level("1","1.2","3.1"))
        self.assertFalse(valid_actual_level("4","2.2","3.1"))
        self.assertTrue(valid_actual_level("3.1","2.2","3.1"))
        with self.assertRaises(ValueError):
            minimum_level(0,180,5,300)

    def test_profile_and_level_1b(self):
        self.assertEqual(parse_profile_level("42e01f"),"3.1")
        self.assertEqual(parse_profile_level("42c01f"),"3.1")
        self.assertEqual(parse_profile_level("42f00b"),"1b")
        self.assertEqual(parse_profile_level("42e00b"),"1.1")
        self.assertEqual(parse_profile_level(profile_level_id("1b")),"1b")
        self.assertEqual(parse_profile_level("42e028"),"4")
        for bad in ("42e00e","42001f","64001f","42e000",None):
            with self.assertRaises(ValueError): parse_profile_level(bad)

    def test_select_payload_with_sufficient_level(self):
        low=OFFER.replace("42e01f","42e00c")
        both=low.replace("SAVPF 102","SAVPF 102 103")+"a=rtpmap:103 H264/90000\r\na=fmtp:103 packetization-mode=1;profile-level-id=42e01f\r\n"
        codec,level=choose_codec(offer_codecs(both),640,360,10,700,"v4l2")
        self.assertEqual((codec.payload,level),(103,"3.1"))
        with self.assertRaises(ValueError):
            choose_codec(offer_codecs(low),320,180,5,300,"v4l2")
        codec,level=choose_codec(offer_codecs(low),320,180,5,300,"software")
        self.assertEqual((codec.payload,level),(102,"1.2"))
        with self.assertRaises(ValueError):
            choose_codec(offer_codecs(low.replace("42e00c","42e00a")),320,180,5,300,"software")

    def test_answer_guard(self):
        answer=OFFER.replace("recvonly","sendonly").replace("actpass","active")
        self.assertEqual(answer_codec(answer,102).level,"3.1")
        for bad in (answer.replace("sendonly","inactive"),answer.replace("m=video 9","m=video 0"),
                    answer.replace("packetization-mode=1","packetization-mode=0"),answer.replace("42e01f","64001f")):
            with self.assertRaises(LiveWireError): answer_codec(bad,102)

    def test_shared_probe_pipeline_caps(self):
        for name in ("low","standard"):
            w,h,fps,kbps=profile(name,"v4l2")
            enc,caps=encoder_caps("v4l2",w,h,fps,kbps)
            pipe=pipeline_description("v4l2",w,h,fps,kbps,102)
            self.assertIn(enc,pipe)
            self.assertIn(caps,pipe)
            self.assertIn("level=(string)3.1",caps)
            with self.assertRaises(ValueError):
                encoder_caps("v4l2",w,h,fps,kbps,"2.2")
            def fake_run(argv,**kwargs):
                self.assertIn(caps,argv)
                raw=b"\x00\x00\x01\x67\x42\xe0\x1f\xaa"+b"\x00\x00\x01\x68\xaa"+(b"\x00\x00\x01\x65\xaa")*2+(b"\x00\x00\x01\x41\xaa")*12
                dest=next(x.split("=",1)[1] for x in argv if x.startswith("location="))
                Path(dest).write_bytes(raw)
                return SimpleNamespace(returncode=0)
            with patch("deployment.probe_liveview_encoder.shutil.which",return_value="/usr/bin/gst-launch-1.0"), patch("deployment.probe_liveview_encoder.subprocess.run",side_effect=fake_run):
                result=probe("v4l2",name)
                self.assertTrue(result["hardwareEncodingVerified"])
                self.assertEqual(result["actualLevel"],"3.1")

    def test_answer_rejects_missing_or_wrong_sps_and_mode_separately(self):
        answer=OFFER.replace("recvonly","sendonly").replace("actpass","active")
        for invalid,reason in (
            (answer.replace(";profile-level-id=42e01f",""),"live_answer_level_missing"),
            (answer.replace("42e01f","64001f"),"live_answer_level_invalid"),
            (answer.replace("packetization-mode=1","packetization-mode=0"),"live_answer_packetization_invalid")):
            with self.assertRaisesRegex(LiveWireError,reason):
                answer_codec(invalid,102)
        measured=answer.replace("42e01f","42c00c")
        self.assertEqual(answer_codec(measured,102).level,"1.2")

    def test_sps_evidence_must_be_measured_and_compatible(self):
        self.assertEqual(checked_probe_id({"encoded":True,"profileLevelId":"42c00c"},"1.2","3.1"),("42c00c","1.2"))
        self.assertEqual(checked_probe_id({"encoded":True,"profileLevelId":"42e01f"},"2.2","3.1"),("42e01f","3.1"))
        for evidence in ({"encoded":False,"profileLevelId":"42e01f"},{"encoded":True},
                         {"encoded":True,"profileLevelId":"64001f"},{"encoded":True,"profileLevelId":"42c00a"},
                         {"encoded":True,"profileLevelId":"42c028"}):
            with self.assertRaises(ValueError):
                checked_probe_id(evidence,"1.2","3.1")

    def test_software_sps_fast_probe_keeps_original_caps(self):
        _,caps=encoder_caps("software",320,180,5,300)
        def fake_run(argv,**kwargs):
            self.assertIn(caps,argv)
            self.assertNotIn("level=",caps)
            self.assertIn("num-buffers=12",argv)
            self.assertIn("is-live=false",argv)
            self.assertEqual(kwargs["timeout"],5)
            raw=b"\x00\x00\x01\x67\x42\xc0\x0c\xaa"+b"\x00\x00\x01\x68\xaa"+(b"\x00\x00\x01\x65\xaa")*3+(b"\x00\x00\x01\x41\xaa")*9
            dest=next(x.split("=",1)[1] for x in argv if x.startswith("location="))
            Path(dest).write_bytes(raw)
            return SimpleNamespace(returncode=0)
        with patch("deployment.probe_liveview_encoder.shutil.which",return_value="/usr/bin/gst-launch-1.0"), patch("deployment.probe_liveview_encoder.subprocess.run",side_effect=fake_run):
            result=probe("software","low",realtime=False)
            self.assertTrue(result["encoded"])
            self.assertEqual(result["profileLevelId"],"42c00c")
            self.assertFalse(result["hardwareEncodingVerified"])
        with self.assertRaises(ValueError):
            probe("v4l2","low",realtime=False)
