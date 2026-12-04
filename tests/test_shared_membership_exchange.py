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

    def test_paged_history_recovers_two_missed_transitions_without_intermediate_activation(self):
        with tempfile.TemporaryDirectory() as tmp:
            devices=[keys.device(Path(tmp)/str(i)) for i in range(4)]
            a,b,c,d=[row[1] for row in devices]
            old=sorted([a,b,c]);middle=sorted([a,b,c,d]);new=sorted([a,b,d])
            anchor={"version":1,"owner":a,"members":old,"epoch":m.genesis(old),"pending":None}
            m.store(devices[0][0].parent,anchor)
            first={"version":1,"old":old,"new":middle,"parent":anchor["epoch"]}
            second={"version":1,"old":middle,"new":new,"parent":m.digest(first)}
            def certificate(body,indices):
                votes={}
                for i in indices:
                    key,owner,pub=devices[i]
                    votes[owner]={"public":pub.hex(),"signature":keys.sign(key,m.transcript(body)).hex()}
                result={"proposal":body,"votes":votes};m.verify_certificate(result);return result
            one=certificate(first,[0,1,2]);two=certificate(second,[0,1,3])
            source=devices[1][0].parent
            m.retain_certificate(source,one,first);m.retain_certificate(source,two,second)
            m.store(source,{"version":1,"owner":b,"members":new,"epoch":m.digest(second),"pending":None})
            page=m.history_page(source,b,anchor["epoch"],limit=1)
            self.assertEqual(page["certificates"],[one])
            self.assertTrue(exchange.accept_history(devices[0],set(new),page))
            self.assertEqual(m.read(devices[0][0].parent,a),anchor)
            with self.assertRaises(ValueError): m.require(devices[0][0].parent,a,old)
            with self.assertRaises(ValueError): journal.vote(devices[0][0].parent,a,old,w.mesh_digest(w.roster_digest(old)),{x:{"epoch":"a"*64,"revision":1} for x in old},1)
            self.assertIsNone(exchange.step(devices[0],set(new))) # no direct competing promise
            cursor=exchange.history_cursor(devices[0])
            self.assertEqual(cursor,m.digest(first))
            page=m.history_page(source,b,cursor,limit=1)
            self.assertTrue(exchange.accept_history(devices[0],set(new),page))
            self.assertEqual(m.require(devices[0][0].parent,a,new)["epoch"],m.digest(second))
            self.assertEqual(m.retained_certificate(devices[0][0].parent,m.digest(first)),one)
            with self.assertRaises(ValueError): m.validate_history(anchor,[two,one])
            self.assertEqual(m.history_page(source,b,"f"*64)["certificates"],[])

    def test_retired_identity_rejoins_with_parent_bound_joint_majority(self):
        with tempfile.TemporaryDirectory() as tmp:
            devices=[keys.device(Path(tmp)/str(i)) for i in range(4)]
            a,b,c,d=[row[1] for row in devices]
            old=sorted([a,b,c,d]);reduced=sorted([b,c,d])
            root=devices[0][0].parent;mesh=w.mesh_digest(w.roster_digest(old))
            gen={x:{"epoch":"a"*64,"revision":1} for x in old}
            retained=journal.vote(root,a,old,mesh,gen,1)
            for key,owner,pub in devices[1:]: m.active_epoch(key.parent,owner,old)
            remove={"version":1,"old":old,"new":reduced,"parent":m.genesis(old)}
            votes={owner:m.promise(key.parent,key,owner,pub,remove,reduced)
                   for key,owner,pub in devices[1:]}
            certificate={"proposal":remove,"votes":votes}
            for key,owner,pub in devices[1:]: m.activate(key.parent,owner,certificate,reduced)
            # The absent owner can recover its tombstone via history even
            # before its policy has been updated for the later rejoin.
            page=m.history_page(devices[1][0].parent,b,retained["membershipEpoch"])
            self.assertTrue(exchange.accept_history(devices[0],set(old),page))
            retired=m.read(root,a)
            self.assertEqual(retired["members"],reduced)
            self.assertEqual(retired["epoch"],m.digest(remove))
            with self.assertRaises(ValueError): m.require(root,a,old)
            with self.assertRaises(ValueError): journal.vote(root,a,old,mesh,gen,2)
            first=exchange.step(devices[1],set(old))
            partial=exchange.step(devices[2],set(old),first)
            self.assertFalse(m.joint_majority(partial)) # new roster needs three
            joined=exchange.step(devices[0],set(old),partial)
            self.assertTrue(m.joint_majority(joined))
            state=m.require(root,a,old)
            self.assertEqual(state["epoch"],m.digest(joined["proposal"]))
            self.assertNotEqual(state["epoch"],retained["membershipEpoch"])
            self.assertEqual(m.retained_certificate(root,retired["epoch"]),certificate)
            with self.assertRaises(ValueError): journal.grant(root,a,old,retained)
            with self.assertRaises(ValueError): journal.vote(root,a,old,mesh,gen,1)
            new_vote=journal.vote(root,a,old,mesh,gen,2)
            self.assertEqual(new_vote["membershipEpoch"],state["epoch"])

    def test_missed_retirement_and_rejoin_chain_does_not_activate_intermediate_roster(self):
        with tempfile.TemporaryDirectory() as tmp:
            devices=[keys.device(Path(tmp)/str(i)) for i in range(4)]
            a,b,c,d=[row[1] for row in devices]
            old=sorted([a,b,c,d]);reduced=sorted([b,c,d])
            root=devices[0][0].parent
            epoch=m.active_epoch(root,a,old);anchor=m.read(root,a)
            remove={"version":1,"old":old,"new":reduced,"parent":epoch}
            rejoin={"version":1,"old":reduced,"new":old,"parent":m.digest(remove)}
            def signed(body):
                return {"proposal":body,"votes":{owner:{"public":pub.hex(),"signature":keys.sign(key,m.transcript(body)).hex()}
                        for key,owner,pub in devices[1:]}}
            first=signed(remove);second=signed(rejoin)
            head=m.digest(rejoin)
            self.assertTrue(exchange.accept_history(devices[0],set(old),{"head":head,"certificates":[first]}))
            self.assertEqual(m.read(root,a),anchor)
            with self.assertRaises(ValueError): m.require(root,a,old)
            with self.assertRaises(ValueError): m.activate(root,a,first,old)
            self.assertTrue(exchange.accept_history(devices[0],set(old),{"head":head,"certificates":[second]}))
            self.assertEqual(m.require(root,a,old)["epoch"],head)
            self.assertEqual(m.retained_certificate(root,m.digest(remove)),first)

    def test_certified_successor_displaces_minority_promise_without_double_vote(self):
        with tempfile.TemporaryDirectory() as tmp:
            devices=[keys.device(Path(tmp)/str(i)) for i in range(5)]
            a,b,c,d,e=[row[1] for row in devices]
            old=sorted([a,b,c,d,e]);losing=sorted([a,b,c,d]);winning=sorted([a,c,d,e])
            root=devices[0][0].parent
            for key,owner,pub in devices: m.active_epoch(key.parent,owner,old)
            parent=m.genesis(old)
            loser={"version":1,"old":old,"new":losing,"parent":parent}
            winner={"version":1,"old":old,"new":winning,"parent":parent}
            key,owner,pub=devices[0]
            m.promise(root,key,owner,pub,loser,losing)
            with self.assertRaises(ValueError): m.promise(root,key,owner,pub,winner,winning)
            votes={owner:m.promise(key.parent,key,owner,pub,winner,winning)
                   for key,owner,pub in devices[2:]}
            cert={"proposal":winner,"votes":votes}
            self.assertTrue(m.joint_majority(cert))
            # A local conflicting signature is evidence of equivocation or
            # rollback, not permission to clear the old promise.
            forged_local={**cert,"votes":{**votes,a:{"public":pub.hex(),"signature":keys.sign(key,m.transcript(winner)).hex()}}}
            with self.assertRaises(ValueError): m.validate_history(m.read(root,a),[forged_local])
            self.assertEqual(m.read(root,a)["pending"],loser)
            exchange.step(devices[0],set(losing),cert)
            self.assertEqual(m.read(root,a)["pending"],loser)
            with self.assertRaises(ValueError): m.require(root,a,old)
            # After policy approval, the complete durable staged certificate
            # can activate without another vote or downloading a new page.
            self.assertTrue(exchange.accept_history(devices[0],set(winning),{"head":m.digest(winner),"certificates":[]}))
            state=m.require(root,a,winning)
            self.assertEqual(state["epoch"],m.digest(winner))
            self.assertEqual(m.retained_certificate(root,state["epoch"]),cert)
            from services import shared_settlement as settlement
            audit=settlement.private_read(root/"membership-displaced"/(parent+".json"))
            self.assertEqual(audit["promise"],loser)
            self.assertEqual(audit["successor"],state["epoch"])
            with self.assertRaises(ValueError): m.promise(root,key,owner,pub,loser,losing)
            self.assertEqual(m.require(root,a,winning),state)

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
