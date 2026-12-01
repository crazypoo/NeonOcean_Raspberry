import tempfile
import unittest
from pathlib import Path
from deployment.display_probe import spi_inventory

class SPIDisplayTests(unittest.TestCase):
    def test_legacy_panel_without_spi_sysfs_is_not_safe(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            spi=root/"spi"
            spi.mkdir()
            fb=root/"graphics"/"fb1"
            fb.mkdir(parents=True)
            (fb/"name").write_text("kedei framebuffer")
            (fb/"virtual_size").write_text("480,320")
            (fb/"bits_per_pixel").write_text("16")
            (fb/"rotate").write_text("1")
            report=spi_inventory(spi,fb.parent)
            self.assertTrue(report["panelRisk"])
            self.assertEqual(report["framebuffers"][0]["virtualSize"],"480,320")
            self.assertEqual(report["framebuffers"][0]["bitsPerPixel"],16)
            self.assertEqual(report["framebuffers"][0]["rotation"],1)
            self.assertFalse(report["driverChanges"])
    def test_normal_drm_framebuffer(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            fb=root/"fb0"
            fb.mkdir()
            (fb/"name").write_text("vc4drmfb")
            self.assertFalse(spi_inventory(root/"spi",root)["panelRisk"])
