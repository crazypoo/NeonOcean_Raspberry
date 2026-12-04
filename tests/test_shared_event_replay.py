import tempfile
import unittest
from pathlib import Path
from services import shared_event_replay as replay

SCOPE={"worldId":"legacy","worldEpoch":1}
POLICY={"enabled":True}
def status(n):
    return {"available":True,"members":n,"regions":[]}

class ReplayTests(unittest.TestCase):
    def test_restart_gap_no_synthetic_membership_and_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);writer=replay.Replay(root)
            writer.sample(SCOPE,0,POLICY,status(0),100)
            writer.sample(SCOPE,0,POLICY,status(1),101)
            first=replay.page(replay.read(root))
            self.assertEqual([r["kind"] for r in first["events"]],["members_changed"])
            resumed=replay.Replay(root)
            resumed.sample(SCOPE,0,POLICY,status(0),200)
            page=replay.page(replay.read(root),first["cursor"])
            self.assertEqual(page["stream"],first["stream"])
            self.assertEqual([r["kind"] for r in page["events"]],["observation_gap"])
            resumed.sample(SCOPE,0,POLICY,status(0),201)
            self.assertEqual(replay.page(replay.read(root),page["cursor"])["events"],[])
            resumed.sample(SCOPE,1,POLICY,status(1),202)
            changed=replay.page(replay.read(root),page["cursor"])
            self.assertTrue(changed["reset"])
            self.assertEqual(changed["events"],[])

    def test_retention_and_explicit_overflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            writer=replay.Replay(tmp)
            for i in range(140): writer.sample(SCOPE,0,POLICY,status(i%2),100+i)
            value=replay.read(tmp)
            cursor={"stream":value["stream"],"sequence":0}
            page=replay.page(value,cursor)
            self.assertTrue(page["truncated"])
            self.assertTrue(page["more"])
            self.assertEqual(len(page["events"]),16)
            rows=list(page["events"])
            while page["more"]:
                page=replay.page(value,page["cursor"])
                rows.extend(page["events"])
            self.assertEqual(len(rows),128)
            self.assertEqual(len({r["id"] for r in rows}),128)
            self.assertEqual(page["cursor"]["sequence"],value["sequence"])
            with self.assertRaises(ValueError): replay.page(value,{"stream":value["stream"],"sequence":value["sequence"]+1})
