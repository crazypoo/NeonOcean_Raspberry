import json
import unittest
from services import scale_roster, capacity_contract
class ScaleRosterTests(unittest.TestCase):
    def test_200_500_wire_roundtrip(self):
        for count in (200,500,1000):
            rows=[{"uuid":f"00000000-0000-4000-8000-{i:012d}","spec":{"id":"krill" if i%2 else "neon_fish"}} for i in range(count)]
            common={"available":True,"snapshotId":2**32+500,"worldId":"legacy","worldEpoch":7}
            offset=0;seen=[]
            while offset is not None:
                cmd={"op":"scale_roster_v1","offset":offset,"limit":20}
                if offset: cmd.update(snapshotId=common["snapshotId"],worldId="legacy",worldEpoch=7)
                encoded=json.dumps(scale_roster.page(json.loads(json.dumps(cmd)),common,rows,capacity_contract.PROXY_STOCKS)).encode()
                self.assertLess(len(encoded),16384)
                result=json.loads(encoded)
                self.assertEqual(result["total"],count)
                self.assertEqual(result["individualCount"]+result["proxyCount"],count)
                self.assertEqual(result["snapshotId"],common["snapshotId"])
                seen.extend(x["uuid"] for x in result["items"])
                offset=result["nextOffset"]
            self.assertEqual(len(seen),count)
            self.assertEqual(len(set(seen)),count)
    def test_snapshot_fence(self):
        cmd={"op":"scale_roster_v1","offset":20,"limit":20,"snapshotId":4}
        self.assertEqual(scale_roster.page(cmd,{"available":True,"snapshotId":5},[],{} )["error"],"snapshot_changed")
    def test_reject_unpinned_and_invalid(self):
        for cmd in ({"op":"scale_roster_v1","offset":500,"limit":20},{"op":"scale_roster_v1","offset":True,"limit":20},{"op":"scale_roster_v1","offset":0,"limit":21}):
            with self.assertRaises(ValueError): scale_roster.validate(cmd)
