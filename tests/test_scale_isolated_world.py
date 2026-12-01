import tempfile
import unittest
from pathlib import Path
from tools.scale_isolated_world import patch_limits, LIMIT_FILES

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
