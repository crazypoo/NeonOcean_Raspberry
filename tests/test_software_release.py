import hashlib
import os
import sqlite3
import struct
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from deployment import software_release as r
from services.software_ota import SoftwareOTA
from services.binding import Binding

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"release"
        self.root.mkdir()
        self.world=Path(self.tmp.name)/"world"
        self.world.mkdir()
        self.key=Path(self.tmp.name)/"key.pem"
        self.pub=Path(self.tmp.name)/"pub.pem"
        subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(self.key)],check=True,capture_output=True)
        subprocess.run(["openssl","pkey","-in",str(self.key),"-pubout","-out",str(self.pub)],check=True,capture_output=True)
        self.old=Path(self.tmp.name)/"old"
        self.old.mkdir()
        r.point(self.root/"current",self.old)
        self.bundle=self.root/"candidate.zip"
        with sqlite3.connect(self.world/"world.sqlite3") as db:
            db.execute("CREATE TABLE fish(id INTEGER)")
            db.execute("INSERT INTO fish VALUES(7)")

    def make_bundle(self,build=1,extra=None,tamper=False):
        files={name:b"test file" for name in r.REQUIRED}
        if extra: files.update(extra)
        manifest={"format":1,"build":build,"version":"1.0.0","architecture":"any","launcherAPI":1,"worldSchema":2,"files":{k:hashlib.sha256(v).hexdigest() for k,v in files.items()}}
        raw=r.canonical(manifest)
        msg=Path(self.tmp.name)/"msg"
        sig=Path(self.tmp.name)/"sig"
        msg.write_bytes(raw)
        subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(self.key),"-rawin","-in",str(msg),"-out",str(sig)],check=True,capture_output=True)
        with zipfile.ZipFile(self.bundle,"w") as z:
            z.writestr("manifest.json",raw)
            z.writestr("signature.bin",sig.read_bytes())
            for name,data in files.items():
                z.writestr(name,data+b"tampered" if tamper and name=="godot/project.godot" else data)

    def queue(self,build=1):
        self.make_bundle(build)
        r.state(self.root,phase=r.QUEUED,candidate=build)

    def test_signed_manifest_and_path_guards(self):
        self.make_bundle()
        self.assertEqual(r.verify_bundle(self.bundle,self.pub)["build"],1)
        with self.assertRaises(ValueError): r.verify_bundle(self.bundle,self.pub,1)
        self.make_bundle(tamper=True)
        with self.assertRaises(ValueError): r.verify_bundle(self.bundle,self.pub)
        self.make_bundle(extra={"godot/../evil":b"bad"})
        with self.assertRaises(ValueError): r.verify_bundle(self.bundle,self.pub)
        self.make_bundle(extra={"services/.hidden":b"bad"})
        with self.assertRaises(ValueError): r.verify_bundle(self.bundle,self.pub)

    def test_failed_smoke_does_not_switch(self):
        self.queue()
        with patch.object(r,"smoke",side_effect=ValueError("bad smoke")):
            with self.assertRaises(ValueError): r.activate(self.root,self.world,self.pub,{})
        self.assertEqual((self.root/"current").resolve(),self.old)
        self.assertFalse((self.root/"trial.json").exists())

    def test_trial_power_loss_rollback_restores_world(self):
        self.queue()
        with patch.object(r,"smoke"):
            j=r.activate(self.root,self.world,self.pub,{})
        self.assertEqual((self.root/"current").resolve(),Path(j["new"]))
        with sqlite3.connect(self.world/"world.sqlite3") as db:
            db.execute("UPDATE fish SET id=99")
        r.recover(self.root,self.world)
        self.assertEqual((self.root/"current").resolve(),self.old)
        with sqlite3.connect(self.world/"world.sqlite3") as db:
            self.assertEqual(db.execute("SELECT id FROM fish").fetchone()[0],7)
        self.assertEqual(r.read(self.root/"software-state.json")["phase"],r.ROLLED_BACK)
        self.assertEqual(r.read(self.root/"software-state.json")["highest"],1)

    def test_commit_and_recovery_no_downgrade(self):
        self.queue(2)
        with patch.object(r,"smoke"):
            j=r.activate(self.root,self.world,self.pub,{})
        r.commit(self.root,j)
        r.recover(self.root,self.world)
        self.assertEqual((self.root/"current").resolve(),Path(j["new"]))
        self.assertEqual(r.read(self.root/"software-state.json")["current"],2)
        self.assertFalse((self.root/"trial.json").exists())

    def test_owner_only_and_queued_command(self):
        binding=Binding(Path(self.tmp.name)/"binding")
        self.addCleanup(binding.db.close)
        self.assertTrue(binding.display("/a",123456))
        binding.claim("/a","public:00:00:00:00:00:01")
        binding.open()
        binding.display("/b",123456)
        binding.claim("/b","public:00:00:00:00:00:02")
        self.assertTrue(binding.allowed("public:00:00:00:00:00:01","software_control"))
        self.assertFalse(binding.allowed("public:00:00:00:00:00:02","software_control"))
        runtime=Path(self.tmp.name)/"runtime"
        runtime.mkdir()
        ota=SoftwareOTA(self.root,runtime,"https://example.invalid/release.zip",self.pub)
        self.addCleanup(ota.close)
        with self.assertRaises(ValueError): ota.handle(b"\x01\x02")
        self.make_bundle()
        r.state(self.root,phase=r.AVAILABLE,candidate=1)
        with self.assertRaises(ValueError): ota.handle(b"\x01\x02",True)
        ota.handle(b"\x01\x02")
        self.assertTrue((runtime/"software-restart").exists())
        self.assertTrue(ota.installing())
        self.assertEqual(struct.unpack("<BBBBIII",ota.status())[1],r.QUEUED)
