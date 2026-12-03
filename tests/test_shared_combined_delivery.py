"""Combined scheduler safety: same peer, separate listeners, single mailbox."""
import tempfile
import unittest
from pathlib import Path
from services import shared_v2_frame as frame, shared_transaction as tx
from services.shared_independent_release import atomic_private
from deployment import shared_combined_delivery as combined


class CombinedDeliveryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.runtime=self.root/"runtime";self.runtime.mkdir(mode=0o700)
        self.resident=self.root/"resident.json";self.resource=self.root/"resource.json"
        self.parent=self.root/"combined.json";self.frame=self.root/"frame.json"
        self.base={"version":2,"network":"192.168.1.0/24","address":"192.168.1.10",
            "peerAddress":"192.168.1.11","port":5001,"peerPort":5001}
        self.resident_cfg={**self.base,"offer":{}}
        self.resource_cfg={**self.base,"port":5002,"peerPort":5002,"resourceOffer":{}}
        atomic_private(self.parent,tx.canonical({"version":2,"residentConfig":str(self.resident),"resourceConfig":str(self.resource)}))
        self.write_configs()

    def write_configs(self):
        atomic_private(self.resident,tx.canonical(self.resident_cfg))
        atomic_private(self.resource,tx.canonical(self.resource_cfg))

    def test_configuration_requires_distinct_ports_and_same_peer(self):
        _,r,x=combined.configurations(self.parent,self.frame)
        self.assertEqual(r[0],self.resident_cfg)
        self.assertEqual(x[0],self.resource_cfg)
        self.resource_cfg["port"]=5001;self.write_configs()
        with self.assertRaises(ValueError): combined.configurations(self.parent,self.frame)
        self.resource_cfg["port"]=5002;self.resource_cfg["peerAddress"]="192.168.1.12";self.write_configs()
        with self.assertRaises(ValueError): combined.configurations(self.parent,self.frame)

    def test_mailbox_owns_lane_until_engine_removes_request(self):
        active={0:object(),1:object()}
        self.assertEqual(combined.choose_lane(self.runtime,active,0),0)
        self.assertEqual(combined.choose_lane(self.runtime,active,1),1)
        request=self.runtime/"v2-frame-request.json"
        self.assertTrue(frame.enqueue(self.runtime,{"kind":"resource_debit","offer":{}}))
        self.assertEqual(combined.choose_lane(self.runtime,active,0),1)
        self.assertIsNone(combined.choose_lane(self.runtime,{0:object()},0))
        self.assertFalse(frame.enqueue(self.runtime,{"kind":"export","offer":{}}))
        request.unlink()
        self.assertTrue(frame.enqueue(self.runtime,{"kind":"export","offer":{}}))
        self.assertEqual(combined.choose_lane(self.runtime,active,1),0)
        request.unlink()
        self.assertTrue(frame.enqueue(self.runtime,{"kind":"unknown"}))
        self.assertIsNone(combined.choose_lane(self.runtime,active,0))
