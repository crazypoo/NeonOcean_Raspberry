"""Regression of capture-ID history projection, not a native-engine fixture."""
import unittest
from copy import deepcopy
from services import shared_capture_meal as meal


def h(n): return f"{n:064x}"


def offer(n):
    tag={"version":1,"request":h(9),"actor":"00000000-0000-4000-8000-000000000001",
         "victim":"00000000-0000-4000-8000-000000000002","recipient":h(1),"recipientScope":h(11),
         "donor":h(2),"donorScope":h(12),"expiresAt":1122.0,"phase":"donor"}
    return {"id":h(n),"kind":"organic","rows":[{"kind":"carcass","before":{"sharedMeal":tag}}],
            "source":h(2),"sourceScope":h(12),"target":h(1),"targetScope":h(11),"issuedAt":1004}


class CaptureMealHistoryTests(unittest.TestCase):
    def test_credit_cannot_use_new_resource_id(self):
        groups={};meal.project_history(groups,offer(20),"resource_credit")
        meal.verify_history(groups)
        meal.project_history(groups,offer(21),"resource_credit")
        with self.assertRaisesRegex(ValueError,"multiple credits"): meal.verify_history(groups)

    def test_unsettled_and_settled_debit_reserve_capture(self):
        for settled in (False,True):
            with self.subTest(settled=settled):
                groups={};meal.project_history(groups,offer(20),"resource_debit")
                if settled: meal.project_history(groups,offer(20),"resource_settle")
                meal.project_history(groups,offer(21),"resource_debit")
                with self.assertRaisesRegex(ValueError,"multiple unrefunded"): meal.verify_history(groups)

    def test_refunded_debit_can_retry(self):
        groups={}
        for id,kind in ((20,"resource_debit"),(20,"resource_refund"),(21,"resource_debit"),(21,"resource_settle")):
            meal.project_history(groups,offer(id),kind)
        meal.verify_history(groups)

    def test_cancellation_and_refusal_do_not_create_material(self):
        groups={}
        for id,kind in ((20,"resource_cancel"),(21,"resource_refuse"),(22,"resource_credit")):
            meal.project_history(groups,offer(id),kind)
        meal.verify_history(groups)

    def test_changed_provenance_rejected(self):
        groups={};meal.project_history(groups,offer(20),"resource_debit")
        changed=deepcopy(offer(21));changed["rows"][0]["before"]["sharedMeal"]["expiresAt"]+=1
        with self.assertRaisesRegex(ValueError,"provenance conflict"): meal.project_history(groups,changed,"resource_debit")

    def test_unrelated_capture_independent(self):
        groups={};meal.project_history(groups,offer(20),"resource_credit")
        other=offer(21);other["rows"][0]["before"]["sharedMeal"]["request"]=h(10)
        meal.project_history(groups,other,"resource_credit");meal.verify_history(groups)

    def test_generic_organic_not_capture(self):
        groups={};generic=offer(20);generic["rows"][0]["before"].clear()
        meal.project_history(groups,generic,"resource_debit");self.assertEqual(groups,{})

    def test_duplicate_role_rejected(self):
        groups={};meal.project_history(groups,offer(20),"resource_credit")
        with self.assertRaisesRegex(ValueError,"duplicate history role"): meal.project_history(groups,offer(20),"resource_credit")

if __name__=="__main__": unittest.main()
