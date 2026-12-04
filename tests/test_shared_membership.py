import tempfile
import unittest
from pathlib import Path
from services import shared_contract as w, shared_identity as keys, shared_membership as membership
from services import shared_term_journal as journal


class MembershipTests(unittest.TestCase):
    def test_joint_majority_transition_requires_durable_promises(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            devices=[keys.device(root/str(i)) for i in range(4)]
            a,b,c,d=[x[1] for x in devices]
            old=sorted([a,b,c]);new=sorted([b,c,d])
            body={"version":1,"old":old,"new":new,"parent":membership.genesis(old)}
            mesh=w.mesh_digest(w.roster_digest(old))
            gen={owner:{"epoch":"a"*64,"revision":1} for owner in old}
            for key,owner,pub in devices[:3]:
                journal.vote(key.parent,owner,old,mesh,gen,1)
                with self.assertRaises(ValueError):
                    journal.vote(key.parent,owner,new,w.mesh_digest(w.roster_digest(new)),
                                 {m:{"epoch":"b"*64,"revision":1} for m in new},1)
            votes={}
            for key,owner,pub in devices[1:3]:
                votes[owner]=membership.promise(key.parent,key,owner,pub,body,old)
                with self.assertRaises(ValueError): journal.vote(key.parent,owner,old,mesh,gen,1)
            with self.assertRaises(ValueError):
                membership.verify_certificate({"proposal":body,"votes":{b:votes[b]}})
            certificate={"proposal":body,"votes":votes}
            self.assertEqual(membership.verify_certificate(certificate),body)
            for key,owner,pub in devices:
                policy=old if owner==a else new
                state=membership.activate(key.parent,owner,certificate,policy)
                self.assertEqual(state["epoch"],membership.digest(body))
                self.assertEqual(membership.activate(key.parent,owner,certificate,policy),state)
                self.assertEqual(membership.retained_certificate(key.parent,state["epoch"]),certificate)
                if owner==a:
                    with self.assertRaises(ValueError): membership.require(key.parent,owner,old)
                else:
                    membership.require(key.parent,owner,new)
            with self.assertRaises(ValueError):
                membership.verify_certificate({"proposal":{**body,"parent":"f"*64},"votes":votes})
            key,owner,pub=devices[1]
            with self.assertRaises(ValueError): membership.promise(key.parent,key,owner,pub,body,new)

    def test_epoch_changes_round_even_with_identical_roster(self):
        a,b="a"*64,"b"*64
        roster=w.roster_digest([a,b]);mesh=w.mesh_digest(roster)
        gen={m:{"epoch":m,"revision":1} for m in (a,b)}
        first=w.topology_round(roster,mesh,gen,membership_epoch="1"*64)
        self.assertNotEqual(first,w.topology_round(roster,mesh,gen,membership_epoch="2"*64))
        self.assertNotEqual(first,w.topology_round(roster,mesh,gen))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            retained=journal.vote(root,a,{a,b},mesh,gen,1)
            self.assertEqual(retained["membershipEpoch"],membership.genesis([a,b]))
            self.assertEqual(retained["digest"],w.topology_round(roster,mesh,gen,membership_epoch=retained["membershipEpoch"])["digest"])
        new=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,epochs=True)
        old=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,membership=True)
        self.assertTrue(w.agreed_capabilities(new["capabilities"]))
        self.assertIn(w.EPOCH_CAP,w.negotiate(new,new)["capabilities"])
        self.assertNotIn(w.EPOCH_CAP,w.negotiate(new,old)["capabilities"])

    def test_first_activation_requires_full_cohort_and_survives_majority_round(self):
        from unittest.mock import patch
        a,b,c,d,e=[x*64 for x in "abcde"]
        approved={a,b,c,d,e};mesh=w.mesh_digest(w.roster_digest(approved))
        gen={x:{"epoch":x,"revision":1} for x in approved}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            partial=journal.vote(root,a,approved,mesh,{x:gen[x] for x in (a,b,c)},1)
            epoch=partial["membershipEpoch"]
            self.assertFalse(journal.activated(root,a,approved,epoch))
            with self.assertRaises(ValueError): journal.activate_cohort(root,a,approved,partial,{})
            full=journal.vote(root,a,approved,mesh,gen,2)
            reports={x:{**gen[x],"membershipEpoch":epoch,"term":2,"digest":full["digest"],"voteDigest":full["digest"]} for x in approved-{a}}
            with patch.object(journal,"boot_id",return_value="11111111-1111-1111-1111-111111111111"),patch.object(journal.time,"monotonic_ns",return_value=100*10**9):
                journal.grant(root,a,approved,full)
                with self.assertRaises(ValueError): journal.activate_cohort(root,a,approved,full,{b:reports[b]})
                with self.assertRaises(ValueError): journal.activate_cohort(root,a,approved,full,{**reports,b:{**reports[b],"digest":None}})
                self.assertFalse(journal.activated(root,a,approved,epoch))
                self.assertTrue(journal.activate_cohort(root,a,approved,full,reports))
            with patch.object(journal,"boot_id",return_value="11111111-1111-1111-1111-111111111111"),patch.object(journal.time,"monotonic_ns",return_value=125*10**9):
                later=journal.vote(root,a,approved,mesh,{x:gen[x] for x in (a,b,c)},3)
                journal.grant(root,a,approved,later)
                self.assertTrue(journal.activated(root,a,approved,epoch))
                self.assertFalse(journal.activated(root,a,approved,"f"*64))
        current=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,activation=True)
        previous=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,epochs=True)
        self.assertTrue(w.agreed_capabilities(current["capabilities"]))
        self.assertIn(w.ACTIVATION_CAP,w.negotiate(current,current)["capabilities"])
        self.assertNotIn(w.ACTIVATION_CAP,w.negotiate(current,previous)["capabilities"])
        self.assertNotIn(w.EPOCH_CAP,w.negotiate(current,previous)["capabilities"])

    def test_unanimous_sealed_choices_can_roll_parent_without_reusing_votes(self):
        with tempfile.TemporaryDirectory() as tmp:
            devices=[keys.device(Path(tmp)/str(i)) for i in range(3)]
            a,b,c=[r[1] for r in devices];old=sorted([a,b,c])
            parent=membership.genesis(old)
            left={"version":1,"old":old,"new":sorted([a,b]),"parent":parent}
            right={"version":1,"old":old,"new":sorted([b,c]),"parent":parent}
            choices={a:membership.digest(left),b:None,c:membership.digest(right)}
            for key,owner,pub in devices:
                membership.active_epoch(key.parent,owner,old)
                if owner in (a,c):
                    membership.promise(key.parent,key,owner,pub,left if owner==a else right,old)
            votes={}
            for key,owner,pub in devices:
                membership.seal(key.parent,owner,old,parent,choices[owner])
                with self.assertRaises(ValueError): membership.require(key.parent,owner,old)
                with self.assertRaises(ValueError): membership.promise(key.parent,key,owner,pub,right if owner==a else left,old)
                status=membership.recovery_status(key.parent,key,owner,pub)
                self.assertTrue(status["sealed"])
                votes[owner]=status["vote"]
            body={"version":2,"old":old,"new":old,"parent":parent,"abandoned":choices}
            cert={"proposal":body,"votes":votes}
            self.assertEqual(membership.verify_certificate(cert),body)
            with self.assertRaises(ValueError): membership.verify_certificate({"proposal":body,"votes":{a:votes[a],b:votes[b]}})
            with self.assertRaises(ValueError): membership.proposal({**body,"abandoned":{a:choices[a],b:choices[a],c:choices[c]}})
            for key,owner,pub in devices:
                state=membership.activate(key.parent,owner,cert,old)
                self.assertNotEqual(state["epoch"],parent)
                self.assertIsNone(state["pending"])
                self.assertEqual(membership.require(key.parent,owner,old),state)
                self.assertEqual(membership.recovery_status(key.parent,key,owner,pub)["certificate"],cert)
                with self.assertRaises(ValueError): membership.promise(key.parent,key,owner,pub,left,old)

    def test_membership_capability_downgrades_to_observation(self):
        new=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,membership=True)
        old=w.offer(True,True,roster=True,tile=True,view=True,mesh=True,leased_rounds=True)
        self.assertTrue(w.agreed_capabilities(new["capabilities"]))
        self.assertIn(w.MEMBERSHIP_CAP,w.negotiate(new,new)["capabilities"])
        self.assertNotIn(w.MEMBERSHIP_CAP,w.negotiate(new,old)["capabilities"])
        self.assertNotIn(w.LEASE_ROUND_CAP,w.negotiate(new,old)["capabilities"])


if __name__=="__main__": unittest.main()
