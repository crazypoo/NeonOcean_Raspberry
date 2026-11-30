import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from services.liveview import LiveTestService
from services.liveview_router import create_live_service,media_idle,request_media_reset
from services.liveview_wire import LiveWireError,validate
from services.liveview_fanout import Fanout
from deployment.reset_liveview import request
from test_liveview_wire import SID,OFFER,HOST

class RecoveryTests(unittest.TestCase):
    def service(self):
        with patch.dict("os.environ",{"NEONOCEAN_LIVE_TEST":"0"}):
            s=LiveTestService(lambda *_:True,clock=lambda:1)
        s.reason=None
        return s
    def cmd(self,op="poll",**extra):
        return dict(op=op,sessionId=SID,_remote="192.168.1.4",_local="192.168.1.3",**extra)
    def test_terminal_session_binding(self):
        s=self.service()
        s.terminal[SID]=(b"token","owner","192.168.1.4","192.168.1.3","live_media_reset",60)
        self.assertEqual(s.command(b"token","owner",self.cmd("stop"))["state"],"closed")
        for token,owner in ((b"other","owner"),(b"token","member")):
            with self.assertRaises(PermissionError):
                s.command(token,owner,self.cmd("stop"))
        bad=self.cmd("stop")
        bad["_remote"]="192.168.1.5"
        with self.assertRaises(PermissionError): s.command(b"token","owner",bad)
        with self.assertRaisesRegex(LiveWireError,"live_ended_live_media_reset"):
            s.command(b"token","owner",self.cmd())
    def test_replayed_offer_after_media_reset_is_denied(self):
        s=self.service()
        s.used_sessions[SID]=100
        request_media_reset(s)
        self.assertTrue(media_idle(s))
        with self.assertRaisesRegex(LiveWireError,"live_peer_busy_or_replay"):
            s.command(b"token","owner",self.cmd("offer",sdp=OFFER))
        s.retiring=SID
        self.assertFalse(media_idle(s))
        with self.assertRaisesRegex(LiveWireError,"live_encoder_busy"):
            s.command(b"token","owner",self.cmd("offer",sdp=OFFER))
    def test_old_version_and_inplace_restart_fail_closed(self):
        for cmd in ({"op":"capabilities","version":2},
                    {"op":"restart","version":1,"sessionId":SID,"sdp":OFFER},
                    {"op":"offer","version":1,"sessionId":SID,"sdp":OFFER,"remoteAccess":True},
                    {"op":"ice","version":1,"sessionId":SID,"sequence":1,"candidate":HOST.replace("typ host","typ relay")}):
            with self.assertRaises(LiveWireError): validate(cmd)
    def test_reset_marker_private_exclusive(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root,"health.json").write_text("{}")
            request(root)
            self.assertTrue(Path(root,"liveview-reset").is_file())
            with self.assertRaises(FileExistsError): request(root)
            Path(root,"liveview-reset").unlink()
            Path(root).chmod(0o755)
            with self.assertRaises(ValueError): request(root)
    def test_shared_router_replay_ledger_survives_reset(self):
        with patch.dict("os.environ",{"NEONOCEAN_LIVE_TEST":"0","NEONOCEAN_LIVE_SHARED":"1"}):
            s=create_live_service(lambda *_:True)
        s.used[SID]=s.clock()+600
        request_media_reset(s)
        with self.assertRaisesRegex(LiveWireError,"live_peer_busy_or_replay"):
            s.command(b"token","owner",self.cmd("offer",sdp=OFFER))
    def test_bounded_fanout_long_synthetic_pressure(self):
        hub=Fanout(2)
        fast=hub.subscribe("fast"); slow=hub.subscribe("slow")
        idr=b"\x00\x00\x01\x67\x42\xe0\x1f\x00\x00\x01\x68\x01\x00\x00\x01\x65\x02"
        delta=b"\x00\x00\x01\x41\x03"
        for n in range(10000):
            au=idr if n%10==0 else delta
            hub.publish(au,n*100000000,100000000)
            self.assertEqual(fast.take().data,au)
            if n%97==0: slow.take()
            self.assertLessEqual(slow.snapshot()["queued"],4)
        self.assertGreater(slow.snapshot()["dropped"],0)
        hub.unsubscribe("fast"); hub.unsubscribe("slow")
        self.assertEqual(hub.subscriptions(),[])
