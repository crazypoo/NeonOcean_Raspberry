import tempfile
import unittest
from pathlib import Path
from services import shared_group_decision as decision, shared_group_view as view, shared_identity as keys
from test_shared_group_view import GroupViewTests,RV

class GroupDecisionTests(unittest.TestCase):
    def test_incomplete_or_one_sided_view_cannot_be_endorsed(self):
        opening=GroupViewTests().opening()
        self.assertIsNotNone(decision.candidate(view.project(opening,RV,1010),RV,1010))
        opening.pop(RV["members"][-1])
        self.assertIsNone(decision.candidate(view.project(opening,RV,1010),RV,1010))
        opening=GroupViewTests().opening()
        opening[RV["members"][-1]]["rows"][0]["request"]="9"*64
        self.assertIsNone(decision.candidate(view.project(opening,RV,1010),RV,1010))

    def test_vote_is_durable_and_certificate_requires_all_owners(self):
        with tempfile.TemporaryDirectory() as tmp:
            local=[keys.device(Path(tmp)/str(i)) for i in range(3)]
            pins={owner:pub for _,owner,pub in local}
            rv={"digest":"a"*64,"term":1,"membershipEpoch":"b"*64,"members":sorted(pins)}
            value={"version":1,"round":rv,"slot":16,"expiresAt":1019.0,"digest":"c"*64}
            votes={owner:decision.issue(key,pins,value,1010.0) for key,owner,_ in local}
            self.assertEqual(decision.matching_voters(value,votes),sorted(pins))
            self.assertFalse(decision.verify_certificate(value,votes,pins,1010.0)["writes"])
            key,owner,_=local[0]
            self.assertEqual(decision.issue(key,pins,value,1011.0),votes[owner])
            self.assertIsNone(decision.issue(key,pins,{**value,"digest":"d"*64},1011.0))
            with self.assertRaises(ValueError): decision.verify_certificate(value,{o:p for o,p in votes.items() if o!=owner},pins,1011.0)
            with self.assertRaises(ValueError): decision.verify_certificate(value,votes,pins,1020.0)
            later={**value,"slot":17,"expiresAt":1079.0,"digest":"d"*64}
            self.assertIsNotNone(decision.issue(key,pins,later,1030.0))

if __name__=="__main__": unittest.main()
