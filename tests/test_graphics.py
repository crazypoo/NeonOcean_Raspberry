import tempfile
import unittest
from pathlib import Path
from services.graphics import Graphics,STATUS
from deployment.thermal import Thermal
from services.neonpack import atomic_json
class GraphicsTests(unittest.TestCase):
    def test_persistence_revision_and_effective_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            g=Graphics(p/"settings",p,{"NEONOCEAN_PI_PROFILE":"1"})
            self.assertEqual(g.read()["resolution"],1)
            raw=bytes([1,1,3,3,2])+bytes(4)
            g.write(raw)
            self.assertEqual(Graphics(p/"settings",p,{}).read()["revision"],1)
            with self.assertRaises(ValueError): g.write(raw)
            with self.assertRaises(ValueError): g.write(bytes([1,1,9,0,0,1,0,0,0]))
            atomic_json(p/"health.json",{"graphicsRevision":1,"quality":"low","internalScale":.375,"thermalLevel":2,"temperatureTenths":832,"fps":20,"atlasEnabled":True})
            status=STATUS.unpack(g.status())
            self.assertEqual(status[:5],(1,3,3,2,1))
            self.assertEqual(status[5:10],(1,1,0,2,1))
            self.assertEqual(len(g.status()),18)
    def test_thermal_hysteresis(self):
        t=Thermal()
        self.assertEqual(t.sample(71,0x80000)["level"],0)
        self.assertEqual(t.sample(76,0)["level"],1)
        self.assertEqual(t.sample(83,8)["level"],2)
        for _ in range(9): self.assertEqual(t.sample(70,0)["level"],2)
        self.assertEqual(t.sample(70,0)["level"],1)
        for _ in range(10): result=t.sample(67,0)
        self.assertEqual(result["level"],0)
