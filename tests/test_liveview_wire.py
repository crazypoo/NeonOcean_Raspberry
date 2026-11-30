import unittest
from services.liveview_wire import validate, candidate, offer_payload, LiveWireError
from services.liveview import LiveTestService

SID="00000000-0000-4000-8000-000000000001"
OFFER="\r\n".join(["v=0","o=- 1 1 IN IP4 127.0.0.1","s=-","t=0 0",
    "m=video 9 UDP/TLS/RTP/SAVPF 102","c=IN IP4 0.0.0.0","a=recvonly",
    "a=rtcp-mux","a=setup:actpass","a=fingerprint:sha-256 "+":".join(["AB"]*32),
    "a=rtpmap:102 H264/90000","a=fmtp:102 packetization-mode=1;profile-level-id=42e01f",""])
HOST="candidate:1 1 udp 123 192.168.1.4 5000 typ host"

class LiveWireTests(unittest.TestCase):
    def test_offer(self):
        self.assertEqual(offer_payload(OFFER),102)
        self.assertEqual(validate({"op":"offer","version":1,"sessionId":SID,"sdp":OFFER})["sdp"],OFFER)
        for sdp in (OFFER.replace("recvonly","sendrecv"),OFFER+"m=audio 9 UDP/TLS/RTP/SAVPF 111\r\n",
                    OFFER.replace("sha-256","sha-1"),OFFER.replace("packetization-mode=1","packetization-mode=0"),
                    OFFER+"a="+HOST+"\r\n",OFFER.replace("c=IN IP4 0.0.0.0","c=IN IP4 8.8.8.8")):
            with self.assertRaises(ValueError): offer_payload(sdp)

    def test_candidates(self):
        self.assertEqual(candidate(HOST,"192.168.1.4"),HOST)
        for value in (HOST.replace("192.168.1.4","8.8.8.8"),HOST.replace("typ host","typ relay"),
                      HOST.replace("udp","tcp"),HOST.replace("192.168.1.4","phone.local"),
                      HOST+" raddr 8.8.8.8 rport 50"):
            with self.assertRaises(ValueError): candidate(value)
        with self.assertRaises(ValueError): candidate(HOST,"192.168.1.5")

    def test_compatible_sdp_and_mdns(self):
        compatible=OFFER.replace("H264/90000","h264/90000").replace("c=IN IP4 0.0.0.0","c=IN IP6 ::")
        self.assertEqual(offer_payload(compatible),102)
        name="12345678-1234-1234-1234-123456789abc.local"
        mdns=HOST.replace("192.168.1.4",name)
        self.assertEqual(candidate(mdns),mdns)
        self.assertEqual(candidate(mdns,"192.168.1.4",lambda _: "192.168.1.4"),HOST)
        with self.assertRaisesRegex(LiveWireError,"ice_address_mismatch"):
            candidate(mdns,"192.168.1.4",lambda _: "192.168.1.5")
        with self.assertRaisesRegex(LiveWireError,"ice_mdns_resolution_required"):
            candidate(mdns,"192.168.1.4")
        with self.assertRaisesRegex(LiveWireError,"sdp_h264_profile_required"):
            offer_payload(OFFER.replace("42e01f","64001f"))
        with self.assertRaises(LiveWireError):
            validate({"op":"check_ice","version":1,"sessionId":SID})
    def test_envelope(self):
        for seq in (True,0,65):
            with self.assertRaises(ValueError):
                validate({"op":"ice","version":1,"sessionId":SID,"sequence":seq,"candidate":HOST})
        with self.assertRaises(ValueError):
            validate({"op":"poll","version":1,"sessionId":SID,"_remote":"192.168.1.4"})

    def test_disabled_default(self):
        from unittest.mock import patch
        with patch.dict("os.environ",{"NEONOCEAN_LIVE_TEST":"0"}):
            service=LiveTestService(lambda *_:False)
            self.assertFalse(service.capabilities()["supported"])
            with self.assertRaises(ValueError):
                service.command(b"x","owner",{"op":"offer"})
