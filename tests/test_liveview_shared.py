import unittest
from unittest.mock import patch
from types import SimpleNamespace
from services.liveview_fanout import Fanout,MAX_PENDING,MAX_AU
from services.liveview_shared import SharedEncoder
from services.liveview_router import LiveViewRouter,create_live_service
from services.liveview import LiveTestService
from services.liveview_wire import LiveWireError
from services.liveview_capture import shared_encoder_description,shared_peer_description,pipeline_description
from services.liveview_feedback import offered_feedback,Feedback,read_stats
from test_liveview_wire import OFFER,SID

SID2="00000000-0000-4000-8000-000000000002"
SID3="00000000-0000-4000-8000-000000000003"
IDR=b"\x00\x00\x01\x67\x42\xe0\x1f\x00\x00\x01\x68\x01\x00\x00\x01\x65\x02"
DELTA=b"\x00\x00\x01\x41\x03"
SPEC=("software",320,180,5,300,"3.1")

class SharedTests(unittest.TestCase):
    def test_slow_peer_does_not_block_fast_peer(self):
        hub=Fanout(2)
        fast=hub.subscribe(SID)
        slow=hub.subscribe(SID2)
        hub.publish(DELTA,1,1)
        self.assertIsNone(fast.take())
        self.assertIsNone(slow.take())
        hub.publish(IDR,2,1)
        self.assertTrue(fast.take().random_access)
        for i in range(MAX_PENDING+2):
            hub.publish(DELTA,3+i,1)
            self.assertEqual(fast.take().data,DELTA)
        self.assertTrue(slow.snapshot()["waitingForIDR"])
        self.assertGreater(slow.snapshot()["dropped"],0)
        self.assertIsNone(slow.take())
        hub.publish(IDR,100,1)
        self.assertTrue(slow.take().random_access)
        self.assertTrue(fast.take().random_access)

    def test_invalid_or_oversize_au_resets_prediction_chain(self):
        hub=Fanout(2)
        peer=hub.subscribe(SID)
        hub.publish(IDR,1,1)
        self.assertIsNotNone(peer.take())
        self.assertFalse(hub.publish(b"x"*(MAX_AU+1),2,1))
        hub.publish(DELTA,3,1)
        self.assertIsNone(peer.take())
        hub.publish(IDR,4,1)
        self.assertTrue(peer.take().random_access)

    def test_capacity_and_independent_unsubscribe(self):
        hub=Fanout(2)
        a=hub.subscribe(SID)
        b=hub.subscribe(SID2)
        with self.assertRaises(ValueError):
            hub.subscribe(SID3)
        hub.unsubscribe(SID)
        hub.publish(IDR,1,1)
        self.assertTrue(a.snapshot()["closed"])
        self.assertTrue(b.take().random_access)
        self.assertEqual(len(hub.subscriptions()),1)

    def test_reservation_requires_matching_ready_encoder(self):
        hub=SharedEncoder("/unused",2)
        self.assertIsNone(hub.reserve(SID,SPEC))
        with self.assertRaisesRegex(LiveWireError,"live_shared_starting"):
            hub.reserve(SID2,SPEC)
        with self.assertRaisesRegex(LiveWireError,"live_shared_profile_mismatch"):
            hub.reserve(SID2,("v4l2",640,360,10,700,"3.1"))
        hub.set_evidence(SID,{"encoded":True,"profileLevelId":"42c00c"})
        hub.pipeline=object()
        self.assertEqual(hub.reserve(SID2,SPEC)["profileLevelId"],"42c00c")
        with self.assertRaisesRegex(LiveWireError,"live_shared_busy"):
            hub.reserve(SID3,SPEC)
        hub.pipeline=None
        hub.release(SID)
        self.assertEqual(hub.spec,SPEC)
        hub.release(SID2)
        self.assertIsNone(hub.spec)
        self.assertIsNone(hub.evidence)

    def test_split_pipeline_contains_only_one_encoder(self):
        shared=shared_encoder_description("v4l2",640,360,10,700,"3.1")
        self.assertEqual(shared.count("v4l2h264enc"),1)
        self.assertIn("appsink name=encoded",shared)
        self.assertIn("level=(string)3.1",shared)
        for pt in (98,102):
            branch=shared_peer_description(pt)
            self.assertNotIn("v4l2h264enc",branch)
            self.assertNotIn("x264enc",branch)
            self.assertIn("leaky-type=none",branch)
            self.assertIn("pt="+str(pt),branch)
        normal=pipeline_description("software",320,180,5,300,98,"3.1")
        self.assertIn("x264enc",normal)
        self.assertNotIn("appsink",normal)

    def test_default_disabled_and_shared_admission(self):
        with patch.dict("os.environ",{"NEONOCEAN_LIVE_TEST":"0","NEONOCEAN_LIVE_SHARED":"0"}):
            self.assertIsInstance(create_live_service(lambda *_:True),LiveTestService)
        with patch.dict("os.environ",{"NEONOCEAN_LIVE_TEST":"0","NEONOCEAN_LIVE_SHARED":"1"}):
            router=create_live_service(lambda *_:True)
        self.assertIsInstance(router,LiveViewRouter)
        self.assertEqual(router.capabilities()["maxViewers"],2)
        self.assertEqual(router.capabilities()["activeViewers"],0)
        router.hub.retiring=True
        with self.assertRaisesRegex(LiveWireError,"live_shared_busy"):
            router.command(b"x","owner",{"op":"offer","sessionId":SID,"source":"aquarium","sdp":OFFER})

    def test_feedback_scoped_to_selected_payload(self):
        sdp=OFFER+"a=rtcp-fb:102 nack\r\na=rtcp-fb:102 nack pli\r\na=rtcp-fb:103 ccm fir\r\n"
        self.assertEqual(offered_feedback(sdp,102),{"nack","nack pli"})
        self.assertEqual(offered_feedback(sdp,103),{"ccm fir"})
        self.assertEqual(offered_feedback(sdp,104),set())

    def test_congestion_requires_distinct_remote_reports(self):
        monitor=Feedback()
        for _ in range(2):
            monitor.snapshot_value={"fractionLost":.1}
            self.assertFalse(monitor.congested())
            self.assertFalse(monitor.congested())
        monitor.snapshot_value={"roundTripTimeMs":500}
        self.assertTrue(monitor.congested())
        monitor.snapshot_value={"fractionLost":.01}
        self.assertFalse(monitor.congested())
        monitor.event()
        self.assertEqual(monitor.snapshot()["forceKeyUnitEvents"],1)

    def test_stats_excludes_addresses_and_unsupported_metrics(self):
        class Struct:
            def __init__(self,values): self.values=values
            def n_fields(self): return len(self.values)
            def nth_field_name(self,i): return list(self.values)[i]
            def has_field(self,key): return key in self.values
            def get_value(self,key): return self.values[key]
        data=Struct({
            "out":Struct({"type":SimpleNamespace(value_nick="outbound-rtp"),"packets-sent":10,"nack-count":2,"address":"private"}),
            "remote":Struct({"type":SimpleNamespace(value_nick="remote-inbound-rtp"),"round-trip-time":.2,"fraction-lost":.1}),
            "other":Struct({"type":SimpleNamespace(value_nick="candidate"),"address":"private"}),
        })
        self.assertEqual(read_stats(data),{"packetsSent":10,"nackCount":2,"roundTripTimeMs":200.0,"fractionLost":.1})
