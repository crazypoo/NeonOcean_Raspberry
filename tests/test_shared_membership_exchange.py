import tempfile
import unittest
from pathlib import Path
from services import shared_identity as keys, shared_membership as m, shared_membership_exchange as exchange
from services import shared_contract as w, shared_term_journal as journal


class MembershipExchangeTests(unittest.TestCase):
    def test_reconcile_policy_approved_transition_with_unused_join_genesis(self):
        with tempfile.TemporaryDirectory() as tmp:
            devices=[keys.device(Path(tmp)/str(i)) for i in range(4)]
            a,b,c,d=[row[1] for row in devices]
            old={a,b,c};new={b,c,d}
            for key,owner,pub in devices[:3]:
                m.active_epoch(key.parent,owner,old)
            m.active_epoch(devices[3][0].parent,d,new) # no vote yet
            first=exchange.step(devices[1],new)
            self.assertEqual(set(first["votes"]),{b})
            # Same proposal cannot force a still-old-policy owner to sign.
            self.assertIsNone(exchange.step(devices[2],old,first))
            self.assertIsNone(m.read(devices[2][0].parent,c)["pending"])
            second=exchange.step(devices[2],new,first)
            self.assertTrue(m.joint_majority(second))
            # Simulate restart by rereading retained partial/certificate.
            self.assertTrue(m.joint_majority(exchange.step(devices[2],new)))
            installed=exchange.step(devices[1],new,second)
            self.assertTrue(m.joint_majority(installed))
            joined=exchange.step(devices[3],new,installed)
            self.assertTrue(m.joint_majority(joined))
            for key,owner,pub in devices[1:]:
                state=m.require(key.parent,owner,new)
                self.assertEqual(state["epoch"],m.digest(second["proposal"]))
            self.assertEqual(exchange.step(devices[3],new),joined)
            with self.assertRaises(ValueError):
                exchange.step(devices[1],new,{"proposal":{**first["proposal"],"parent":"f"*64},"votes":first["votes"]})

    def test_voted_join_genesis_is_not_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            devices=[keys.device(Path(tmp)/str(i)) for i in range(4)]
            a,b,c,d=[row[1] for row in devices];old={a,b,c};new={b,c,d}
            for key,owner,pub in devices[:3]: m.active_epoch(key.parent,owner,old)
            mesh=w.mesh_digest(w.roster_digest(new))
            journal.vote(devices[3][0].parent,d,new,mesh,{x:{"epoch":"a"*64,"revision":1} for x in new},1)
            first=exchange.step(devices[1],new)
            second=exchange.step(devices[2],new,first)
            self.assertTrue(m.joint_majority(second))
            self.assertIsNone(exchange.step(devices[3],new,second))
            self.assertEqual(m.require(devices[3][0].parent,d,new)["epoch"],m.genesis(new))


if __name__=="__main__": unittest.main()
