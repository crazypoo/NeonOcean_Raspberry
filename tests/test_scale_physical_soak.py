import copy
import unittest
from tools.scale_physical_soak import summarize

def fixture(hours=72):
    interval=60
    header={"kind":"header","schemaVersion":1,"hours":hours,"interval":interval,"revision":"fixture-only","model":"fixture-only","architecture":"fixture-only"}
    samples=[]
    for i in range(hours*60+1):
        samples.append({"kind":"sample","index":i,"elapsed":i*interval,"enginePid":1,"processStartTicks":"10","population":100,"individualCount":100,"proxyCount":0,"fps":30.0,"tickMs":20.0,"simDebtSeconds":0.0,"rssKiB":100000+i%5,"temperatureTenths":600,"saveErrors":0,"droppedSimSeconds":0.0})
    return [header,*samples,{"kind":"end","samples":len(samples),"elapsed":hours*3600}]

class ScalePhysicalSoakTest(unittest.TestCase):
    def test_complete_synthetic_durations_never_certify(self):
        for hours in (72,168):
            result=summarize(fixture(hours))
            self.assertTrue(result["completeUninterrupted"])
            self.assertEqual(result["samples"],hours*60+1)
            self.assertFalse(result["releaseCertified"])

    def test_missing_gap_restart_and_errors(self):
        rows=fixture()
        with self.assertRaises(ValueError): summarize(rows[:-1])
        broken=copy.deepcopy(rows)
        broken[4]["elapsed"]+=300
        with self.assertRaises(ValueError): summarize(broken)
        broken=copy.deepcopy(rows)
        broken[4]["index"]=0
        with self.assertRaises(ValueError): summarize(broken)
        broken=copy.deepcopy(rows)
        broken[4]["processStartTicks"]="11"
        self.assertFalse(summarize(broken)["completeUninterrupted"])
        broken=copy.deepcopy(rows)
        broken[4]["error"]="stale health"
        self.assertFalse(summarize(broken)["completeUninterrupted"])
