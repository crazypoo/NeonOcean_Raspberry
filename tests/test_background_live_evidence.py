import unittest
from copy import deepcopy
from tools.background_live_evidence import evaluate

class BackgroundEvidenceTests(unittest.TestCase):
    def test_each_interval_and_process_identity(self):
        a={"monotonic":0,"session":"s","active":"legacy","revision":1,"foreground":{"stale":False,"saveErrors":0,"displayV1":{"headless":False},"completedSimSteps":100,"fps":30,"frameP95Ms":34,"temperatureTenths":650,"population":100},"background":{"b":{"state":"background","saveErrors":0,"completedTicks":40,"population":100}},"process":{"pid":10,"startTicks":20,"rssKiB":1000}}
        b=deepcopy(a);b["monotonic"]=30;b["foreground"]["completedSimSteps"]=200;b["background"]["b"]["completedTicks"]=50
        self.assertTrue(evaluate([a,b],30))
        c=deepcopy(b);c["background"]["b"]["completedTicks"]=40
        self.assertFalse(evaluate([a,c],30))
        c=deepcopy(b);c["process"]["startTicks"]=21
        self.assertFalse(evaluate([a,c],30))
        c=deepcopy(b);c["monotonic"]=60
        self.assertFalse(evaluate([a,c],30))
        c=deepcopy(b);del c["foreground"]["frameP95Ms"]
        self.assertFalse(evaluate([a,c],30))
