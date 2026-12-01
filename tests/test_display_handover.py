import unittest
from deployment.display_monitor import Handover, session_summary

class HandoverTests(unittest.TestCase):
    def test_opt_in_policy_inputs(self):
        h=Handover()
        drm={"connectors":[{"connector":"card0-HDMI-A-1","status":"disconnected"}]}
        session={"available":True,"outputs":[]}
        spi={"spiDevices":[]}
        for _ in range(2): self.assertIsNone(h.sample(False,drm,session,spi))
        self.assertIs(h.sample(False,drm,session,spi),True)
        drm["connectors"][0]["status"]="connected"
        session["outputs"]=[{"connected":True,"activeMode":"1920x1080"}]
        self.assertIsNone(h.sample(True,drm,session,spi))
        self.assertIsNone(h.sample(True,drm,session,spi))
        self.assertIs(h.sample(True,drm,session,spi),False)
        self.assertIsNone(h.sample(True,drm,session,{"spiDevices":[{}]}))
        self.assertEqual(session_summary(session)["activeModes"],[[1920,1080]])
    def test_unknown_never_switches(self):
        h=Handover()
        for _ in range(5):
            self.assertIsNone(h.sample(False,{"connectors":[]},{"available":False},{"spiDevices":[]}))

    def test_connected_output_missing_mode_is_unknown(self):
        h=Handover()
        drm={"connectors":[{"connector":"card0-HDMI-A-1","status":"disconnected"}]}
        session={"available":True,"outputs":[{"connected":True,"activeMode":None}]}
        for _ in range(5): self.assertIsNone(h.sample(False,drm,session,{"spiDevices":[]}))
