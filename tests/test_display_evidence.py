import json
import struct
import tempfile
import unittest
from pathlib import Path
from tools.display_evidence import validate_case, MATRIX, PREFIX
from tools.display_physical_evidence import report

class DisplayEvidenceTests(unittest.TestCase):
    def test_missing_rotation_and_wrong_window_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            def fixture(window):
                lines=[]
                for o in (0,1,2):
                    name=f"rotation-{o}.png"
                    # Header-only fixture tests parser logic, not real screenshot validity.
                    (root/name).write_bytes(b"\x89PNG\r\n\x1a\n"+struct.pack(">I",13)+b"IHDR"+struct.pack(">II",640,360))
                    lines.append(PREFIX+json.dumps({"orientation":o,"window":window,"render":[640,360] if o==0 else [360,640],"image":[640,360],"screenshot":name,"backend":"X11","renderer":"fixture","passed":True,"touchTransform":True,"frameAcknowledged":True,"steps":10,"samples":80,"p50Ms":10,"p95Ms":20,"maxMs":30}))
                return lines
            lines=fixture(list(MATRIX[31]))
            (root/"run.log").write_text("\n".join(lines+["DISPLAY graphical matrix: PASS"]))
            self.assertEqual(validate_case(root,31)["physicalAcceptance"],"pending")
            (root/"run.log").write_text("\n".join(lines[:2]+["DISPLAY graphical matrix: PASS"]))
            with self.assertRaises(ValueError): validate_case(root,31)
            (root/"run.log").write_text("\n".join(fixture([800,480])+["DISPLAY graphical matrix: PASS"]))
            with self.assertRaises(ValueError): validate_case(root,31)
    def test_physical_never_promoted_by_mode_or_telemetry(self):
        rows=[{"stale":False,"displayV1":{"world":[1280,720],"headless":False},"fps":30,"completedSimSteps":i,"saveErrors":0} for i in range(5)]
        data=report(31,rows,{},{"outputs":[{"connected":True,"activeMode":"480x320"}]},{},"a"*40)
        self.assertTrue(data["telemetryChecksPassed"])
        self.assertTrue(data["sessionModeMatches"])
        self.assertEqual(data["physicalAcceptance"],"manual_review_required")
        self.assertFalse(data["performanceCertified"])
