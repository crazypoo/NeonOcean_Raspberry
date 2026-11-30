import unittest
from types import SimpleNamespace
from unittest.mock import patch
from services.liveview import LiveTestService
from services.liveview_capture import encoder_caps,pipeline_description
from services.liveview_diagnostics import media_transport_ready,media_error_details,valid_probe_id
from services.liveview_wire import LiveWireError
from test_liveview_wire import SID

class PlaybackRegressionTests(unittest.TestCase):
    def test_software_caps_not_forced_to_driver_level(self):
        _,caps=encoder_caps("software",320,180,5,300,"3.1")
        self.assertIn("profile=(string)constrained-baseline",caps)
        self.assertNotIn("level=",caps)
        self.assertNotIn("level=(string)3.1",pipeline_description("software",320,180,5,300,98,"3.1"))
        for w,h,fps,kbps in ((320,180,5,300),(640,360,10,700)):
            _,hardware=encoder_caps("v4l2",w,h,fps,kbps,"3.1")
            self.assertIn("level=(string)3.1",hardware)
        with self.assertRaises(ValueError):
            encoder_caps("software",320,180,5,300,"1")

    def test_transport_requires_connected_peer(self):
        ready={"iceConnection":"completed","peerConnection":"connected","dtls":"connected"}
        self.assertTrue(media_transport_ready(ready))
        self.assertTrue(media_transport_ready(dict(ready,dtls="unknown")))
        for state in (dict(ready,iceConnection="checking"),dict(ready,peerConnection="connecting"),
                      dict(ready,dtls="new"),dict(ready,dtls="closed"),{}):
            self.assertFalse(media_transport_ready(state))

    def test_error_tokens_never_export_debug(self):
        msg=SimpleNamespace(src=SimpleNamespace(get_name=lambda:"frames"))
        err=SimpleNamespace(message="Internal data stream error")
        self.assertEqual(media_error_details(msg,err,"streaming stopped, reason not-negotiated (-4) private token"),("not_negotiated","frames"))
        msg.src.get_name=lambda:"v4l2h264enc0"
        self.assertEqual(media_error_details(msg,err,"STREAMON failed"),("v4l2_streamon","v4l2h264enc"))
        msg.src.get_name=lambda:"private token"
        self.assertEqual(media_error_details(msg,err,"secret"),("internal_stream_error","other"))

    def test_qualified_profile_flags(self):
        self.assertTrue(valid_probe_id("42c01f","3.1"))
        self.assertTrue(valid_probe_id("42e01f","3.1"))
        self.assertFalse(valid_probe_id("42c028","3.1"))
        self.assertFalse(valid_probe_id("64001f","3.1"))
        self.assertFalse(valid_probe_id(None,"3.1"))

    def test_stop_is_idempotent_only_for_same_authorized_terminal(self):
        with patch.dict("os.environ",{"NEONOCEAN_LIVE_TEST":"0"}):
            service=LiveTestService(lambda *_:True,clock=lambda:1)
        service.reason=None
        service.terminal[SID]=(b"token","owner","192.168.1.2","192.168.1.3","pipeline_error_or_eos",60)
        cmd={"op":"stop","sessionId":SID,"_remote":"192.168.1.2","_local":"192.168.1.3"}
        self.assertEqual(service.command(b"token","owner",cmd)["state"],"closed")
        with self.assertRaises(PermissionError):
            service.command(b"other","owner",cmd)
        with self.assertRaisesRegex(LiveWireError,"live_ended_pipeline_error_or_eos"):
            service.command(b"token","owner",dict(cmd,op="poll"))
