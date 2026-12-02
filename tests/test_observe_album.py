import json
import tempfile
import unittest
from pathlib import Path
from tools.observe_album import listing,export,delete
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
