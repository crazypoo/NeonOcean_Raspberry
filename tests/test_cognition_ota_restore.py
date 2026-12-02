"""Opt-in real Godot candidate restore regression (no live world database)."""
import copy
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from deployment.software_release import cognition_renderer_preflight


@unittest.skipUnless(os.getenv("NEONOCEAN_RUN_COGNITION_OTA")=="1",
                     "explicit real Godot acceptance required")
class CognitionRendererAcceptance(unittest.TestCase):
    def test_real_candidate_restore(self):
        root=Path(__file__).resolve().parents[1]
        godot=os.environ.get("GODOT_BIN","godot")
        self.assertIsNotNone(shutil.which(godot),"Godot executable required")
        with tempfile.TemporaryDirectory(prefix="neon-ota-fixture-") as home:
            env={k:v for k,v in os.environ.items() if not k.startswith("NEONOCEAN_")}
            env.update(HOME=home,XDG_DATA_HOME=home+"/data",XDG_CONFIG_HOME=home+"/config",XDG_CACHE_HOME=home+"/cache",GODOT_BIN=godot)
            env["NEONOCEAN_COGNITION_RESTORE_DIAGNOSTICS"]="1"
            file=Path(home)/"fixture.json"
            result=subprocess.run([godot,"--headless","--path",str(root/"godot"),"--script","res://tests/cognition_ota_restore_fixture.gd","--",str(file)],env=env,cwd=root,timeout=60,capture_output=True,text=True,check=True)
            self.assertNotIn("ERROR:",result.stdout+result.stderr)
            raw=file.read_bytes()
            data=json.loads(raw)
            self.assertTrue(data["cognition"]["rows"])
            self.assertTrue(any(c.get("orca_population_model")=="north_pacific_resident" for c in data["world"]["creatures"]))
            with self.subTest(schema="v2"):
                cognition_renderer_preflight(root,raw,env)
            v1=copy.deepcopy(data)
            rows=v1["cognition"]["rows"]
            for records in rows.values():
                for row in records.values():
                    for field in ("at","strength"):
                        row[field]=struct.unpack("<d",bytes.fromhex(row[field]))[0]
                    row["tick"]=int(row["tick"])
            v1["cognition"]={"version":1,"rows":rows}
            with self.subTest(schema="v1"):
                cognition_renderer_preflight(root,json.dumps(v1,allow_nan=False).encode(),env)
            legacy=copy.deepcopy(data)
            legacy.pop("cognition")
            with self.subTest(schema="legacy"):
                cognition_renderer_preflight(root,json.dumps(legacy,allow_nan=False).encode(),env)
            bad=copy.deepcopy(data)
            bad["cognition"]["rows"]["unknown-owner"]={}
            with self.assertRaisesRegex(ValueError,"renderer restore failed"):
                cognition_renderer_preflight(root,json.dumps(bad,allow_nan=False).encode(),env)
            bad=copy.deepcopy(data)
            next(c for c in bad["world"]["creatures"] if "orca_population_model" in c)["orca_population_model"]="invalid"
            with self.assertRaisesRegex(ValueError,"renderer restore failed"):
                cognition_renderer_preflight(root,json.dumps(bad,allow_nan=False).encode(),env)
