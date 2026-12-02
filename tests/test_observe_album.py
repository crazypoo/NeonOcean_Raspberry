import json
import os
import time
import tempfile
import unittest
from pathlib import Path
from tools.observe_album import listing,export,delete,cleanup_staging
ID="a"*32
class AlbumTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=Path(self.temp.name)
        self.root=self.base/"album";self.root.mkdir()
        self.path=self.root/ID;self.path.mkdir()
        (self.path/"photo.jpg").write_bytes(b"photo")
        (self.path/"thumb.jpg").write_bytes(b"thumb")
        (self.path/"metadata.json").write_text(json.dumps({"version":1,"entryId":ID,"source":"local_display_still"}))
        self.db=self.base/"world.sqlite3";self.db.write_bytes(b"unchanged")
    def tearDown(self): self.temp.cleanup()
    def test_export_delete_only_album(self):
        self.assertEqual(len(listing(self.root)),1)
        dest=self.base/"export"
        export(self.root,ID,dest)
        self.assertEqual((dest/"photo.jpg").read_bytes(),b"photo")
        with self.assertRaises(ValueError): export(self.root,ID,dest)
        delete(self.root,ID)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.db.read_bytes(),b"unchanged")
        self.assertEqual((dest/"thumb.jpg").read_bytes(),b"thumb")
    def test_no_traversal_symlink_or_unknown_files(self):
        with self.assertRaises(ValueError): delete(self.root,"../world.sqlite3")
        (self.path/"extra").write_bytes(b"extra")
        with self.assertRaises(ValueError): delete(self.root,ID)
        (self.path/"extra").unlink()
        (self.path/"photo.jpg").unlink()
        (self.path/"photo.jpg").symlink_to(self.db)
        with self.assertRaises(ValueError): delete(self.root,ID)
        self.assertEqual(self.db.read_bytes(),b"unchanged")
    def test_quota_and_unpublished_stage(self):
        (self.root/("pending-"+"b"*32)).mkdir()
        self.assertEqual(len(listing(self.root)),1)
        (self.path/"thumb.jpg").write_bytes(b"x"*131073)
        self.assertEqual(listing(self.root),[])
        with self.assertRaises(ValueError): export(self.root,ID,self.base/"export")

    def test_cleanup_staging_preview_and_offline_apply(self):
        now=time.time()
        old=now-90000
        stale=self.root/("pending-"+"b"*32);stale.mkdir()
        (stale/"photo.jpg").write_bytes(b"partial")
        recent=self.root/("pending-"+"c"*32);recent.mkdir()
        unknown=self.root/("pending-"+"d"*32);unknown.mkdir()
        (unknown/"unexpected").write_bytes(b"keep")
        linked=self.root/("pending-"+"e"*32);linked.mkdir()
        (linked/"photo.jpg").symlink_to(self.db)
        hardlinked=self.root/("pending-"+"f"*32);hardlinked.mkdir()
        os.link(self.db,hardlinked/"photo.jpg")
        mixed=self.root/("pending-"+"1"*32);mixed.mkdir()
        (mixed/"photo.jpg").write_bytes(b"recent")
        empty=self.root/("pending-"+"2"*32);empty.mkdir()
        for directory in (stale,unknown,linked,hardlinked,mixed,empty):
            os.utime(directory,(old,old))
        os.utime(stale/"photo.jpg",(old,old))
        os.utime(unknown/"unexpected",(old,old))
        expected=sorted([stale.name,empty.name])
        self.assertEqual(cleanup_staging(self.root,now=now),expected)
        self.assertTrue(stale.exists())
        self.assertEqual(cleanup_staging(self.root,apply=True,now=now),expected)
        self.assertFalse(stale.exists())
        self.assertFalse(empty.exists())
        self.assertEqual(cleanup_staging(self.root,apply=True,now=now),[])
        for directory in (recent,unknown,linked,hardlinked,mixed,self.path):
            self.assertTrue(directory.exists())
        self.assertEqual(self.db.read_bytes(),b"unchanged")
