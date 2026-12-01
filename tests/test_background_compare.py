import json
import tempfile
import unittest
from pathlib import Path
from tools.background_compare import compare,PREFIX,FINAL

class BackgroundCompareTests(unittest.TestCase):
    def fixture(self,path,backend,delta=0,sha="a"*40,missing=False):
        header={"sourceCommit":sha,"backend":backend,"population":200,"worlds":2,"limit":220}
        with path.open("w") as out:
            out.write(json.dumps(header)+"\n")
            for h in range(1,169 if not missing else 168):
                rows=[{"id":f"world-{i}","population":200,"births":0,"deaths":0,"lifeClock":h*3600,"oxygen":90+delta,"quality":95,"fiveResidual":0,"sixResidual":0,"backend":"gdscript" if backend=="reference" else "native"} for i in range(2)]
                out.write(PREFIX+json.dumps({"hour":h,"worlds":rows})+"\n")
            out.write(FINAL+json.dumps({"passed":True,"fullMotionTicks":False,"productionCertified":False,"requestedDays":7,"completedHours":168,"worldCount":2,"openingPopulationPerWorld":200})+"\n")
    def test_comparison_never_certifies(self):
        with tempfile.TemporaryDirectory() as root:
            a,b=Path(root)/"a",Path(root)/"b"
            self.fixture(a,"reference");self.fixture(b,"native",2)
            result=compare(a,b)
            self.assertEqual(result["hoursCompared"],168)
            self.assertEqual(result["metrics"]["world-0"]["oxygen"]["maxAbs"],2)
            self.assertEqual(result["equivalence"],"not_certified")
            self.assertFalse(result["productionCertified"])
            self.fixture(b,"native",sha="b"*40)
            with self.assertRaises(ValueError): compare(a,b)
            self.fixture(b,"native",missing=True)
            with self.assertRaises(ValueError): compare(a,b)
