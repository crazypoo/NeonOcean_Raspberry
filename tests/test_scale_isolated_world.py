import json
import tempfile
import unittest
from pathlib import Path
from tools.scale_isolated_world import patch_limits, LIMIT_FILES, validate_pressure

class IsolationLimitsTest(unittest.TestCase):
    def test_each_limit_and_source_unchanged(self):
        for population in (100,200,300,500,1000):
            with tempfile.TemporaryDirectory() as d:
                root=Path(d)
                for name,old in LIMIT_FILES.items():
                    path=root/name
                    path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_text(old+"\n")
                limit=patch_limits(root,population)
                self.assertEqual(limit,min(1000,population+20))
                for name,old in LIMIT_FILES.items():
                    self.assertEqual((root/name).read_text(),old.replace("100",str(limit))+"\n")
                with self.assertRaises(ValueError): patch_limits(root,200)
    def test_invalid_population(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): patch_limits(Path(d),999)

    def test_cognition_pressure_report_gate(self):
        row={"passed":True,"releaseCertified":False,"population":200,"limit":220,
             "requestedTicks":120,"completedTicks":120,"committedDecisionTicks":120,"backend":"gdscript",
             "cognition":{"requested":True,"enabled":True,"perceptionEnabled":True,"auditSamples":3,
                          "peakRecords":200,"peakOwners":100,"peakRecordsPerResident":2,
                          "peakOrphanRecords":0,"peakExpiredRecords":0,"exactWireRestored":True}}
        def report():
            return "SCALE_WORLD_PRESSURE "+json.dumps(row)+"\n"
        self.assertEqual(validate_pressure(report(),200,120,"reference",True),row)
        for key,value in (("auditSamples",2),("peakRecords",0),("peakOwners",221),
                          ("peakRecordsPerResident",9),("peakOrphanRecords",1),
                          ("peakExpiredRecords",1),("exactWireRestored",False),("enabled",False),("perceptionEnabled",False)):
            with self.subTest(field=key):
                old=row["cognition"][key]
                row["cognition"][key]=value
                with self.assertRaisesRegex(ValueError,"cognition pressure"):
                    validate_pressure(report(),200,120,"reference",True)
                row["cognition"][key]=old
        with self.assertRaisesRegex(ValueError,"mismatched runtime"):
            validate_pressure(report(),200,120,"native",True)
        with self.assertRaisesRegex(ValueError,"failed runtime"):
            validate_pressure(report()+report(),200,120,"reference",True)
        row["committedDecisionTicks"]=119
        with self.assertRaisesRegex(ValueError,"mismatched runtime"):
            validate_pressure(report(),200,120,"reference",True)
