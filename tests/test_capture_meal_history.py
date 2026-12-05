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

    def test_share_receipts_bind_all_signed_transfer_legs(self):
        from services import shared_resource_journal as journal
        body=offer(20);body["mass"]=6.5
        group={}
        for n,kind in enumerate(("resource_debit","resource_refund")):
            event={"id":h(100+n),"kind":kind}
            receipt=journal.capture_receipt(event,body)
            self.assertEqual(receipt.share_id,meal.share_identity(body["rows"][0]["before"]["sharedMeal"]))
            meal.project_history(group,body,kind,receipt)
        meal.verify_history(group)
        row=next(iter(group.values()))
        self.assertEqual(len(row["receipts"][body["id"]]),2)
        retry=offer(21);retry["mass"]=5.0
        event={"id":h(102),"kind":"resource_debit"}
        receipt=journal.capture_receipt(event,retry)
        self.assertEqual(receipt.share_id,row["shareId"])
        meal.project_history(group,retry,event["kind"],receipt)
        meal.verify_history(group)

    def test_terminal_share_mass_and_identity_rejected(self):
        from services import shared_resource_journal as journal
        body=offer(20);body["mass"]=6.5
        group={}
        debit=journal.capture_receipt({"id":h(100),"kind":"resource_debit"},body)
        meal.project_history(group,body,"resource_debit",debit)
        changed=deepcopy(body);changed["mass"]=7
        refund=journal.capture_receipt({"id":h(101),"kind":"resource_refund"},changed)
        with self.assertRaisesRegex(ValueError,"terminal mass mismatch"):
            meal.project_history(group,changed,"resource_refund",refund)
        refund=journal.capture_receipt({"id":h(101),"kind":"resource_refund"},body)
        with self.assertRaisesRegex(ValueError,"share receipt binding"):
            meal.project_history(group,body,"resource_refund",refund._replace(share_id=h(900)))

    def test_duplicate_role_rejected(self):
        groups={};meal.project_history(groups,offer(20),"resource_credit")
        with self.assertRaisesRegex(ValueError,"duplicate history role"): meal.project_history(groups,offer(20),"resource_credit")

class NativeMealAllocationTests(unittest.TestCase):
    def event(self,slots=0):
        return {"type":"creature.life.death","sharedOutcome":"killed",
                "sharedMeal":offer(20)["rows"][0]["before"]["sharedMeal"],
                "sharedCooperation":{"members":["local"]},
                "sharedMealAllocation":{"version":1,"openingBody":20.0,"localCaptured":6.5,
                    "retained":13.5,"directed":6.5,"ordinary":7.0,"slotsBefore":slots}}

    def test_weighted_allocation_matches_actual_strike_units(self):
        e=self.event()
        tag=e["sharedMeal"];local="00000000-0000-4000-8000-000000000003"
        e["sharedCooperation"]["members"]=[local]
        remote={"owner":tag["recipient"],"scope":tag["recipientScope"],"subject":tag["actor"],
                "actionDigest":h(123),"shareId":meal.share_identity(tag)}
        e["sharedMealAllocation"].update(version=2,localCaptured=3.714286,retained=16.285714,
            directed=9.285714,ordinary=7.0,contributions=[{"subject":tag["actor"],"units":5},
                {"subject":local,"units":2}],remoteParticipant=remote,remoteUnits=9285714)
        meal.validate_allocation(e)
        e["sharedMealAllocation"]["remoteUnits"]+=1
        with self.assertRaises(ValueError): meal.validate_allocation(e)

    def test_actual_retained_split(self):
        self.assertEqual(meal.validate_allocation(self.event())["directed"],6.5)

    def test_one_slot_preserves_unclaimed_material(self):
        e=self.event(95)
        with self.assertRaises(ValueError): meal.validate_allocation(e)
        e["sharedMealAllocation"].update(directed=0.,ordinary=13.5)
        meal.validate_allocation(e)

    def test_no_overcredit_or_synthetic_material(self):
        e=self.event()
        for directed,ordinary in ((13.5,0.),(6.5,8.),(6.,7.5)):
            e["sharedMealAllocation"].update(directed=directed,ordinary=ordinary)
            with self.assertRaises(ValueError): meal.validate_allocation(e)

    def test_nonlethal_cannot_allocate(self):
        e=self.event();e["sharedOutcome"]="injured"
        with self.assertRaises(ValueError): meal.validate_allocation(e)

    def test_zero_capacity_retained_rejected(self):
        with self.assertRaises(ValueError): meal.validate_allocation(self.event(96))

class RetainedNativeSettlementTests(unittest.TestCase):
    def receipt(self):
        event=NativeMealAllocationTests().event()
        subject="00000000-0000-4000-8000-000000000003"
        event["sharedCooperation"]["members"]=[subject]
        event["sharedLocalNutrition"]=[{"subject":subject,"consumed":6.5,"assimilated":4.0,"gut":2.0,"overflow":0.5}]
        return event

    def test_committed_material_legs(self):
        event=self.receipt()
        value=meal.settlement_from_event(event)
        self.assertEqual(value["localNutrition"][0]["consumed"],6.5)
        self.assertEqual(meal.validate_settlement(value),value)

    def test_reject_changed_assimilation_or_total(self):
        for field in ("assimilated","consumed","overflow"):
            event=self.receipt();event["sharedLocalNutrition"][0][field]+=1
            with self.assertRaises(ValueError): meal.settlement_from_event(event)

    def test_reject_unobserved_participant(self):
        event=self.receipt()
        event["sharedCooperation"]["members"]=["00000000-0000-4000-8000-000000000004"]
        with self.assertRaises(ValueError): meal.settlement_from_event(event)

    def test_certified_settlement_retains_request_and_participant_binding(self):
        from services.shared_v2_capsule import hash_value
        event=self.receipt()
        tag=event["sharedMeal"]
        binding={"certificate":hash_value({"domain":"cooperative-plan-journal-v1","request":tag["request"]}),
                 "planDigest":"b"*64,"localMembers":event["sharedCooperation"]["members"],"expiresAt":1020}
        event["sharedCertifiedCapture"]=binding
        value=meal.settlement_from_event(event)
        self.assertEqual(value["certifiedCapture"],binding)
        invalid=deepcopy(value);invalid["certifiedCapture"]["certificate"]="c"*64
        with self.assertRaises(ValueError): meal.validate_settlement(invalid)
        invalid=deepcopy(value);invalid["certifiedCapture"]["localMembers"]=[]
        with self.assertRaises(ValueError): meal.validate_settlement(invalid)

    def test_legacy_receipt_has_no_fabricated_measurement(self):
        event=self.receipt();event.pop("sharedLocalNutrition")
        self.assertIsNone(meal.settlement_from_event(event))

if __name__=="__main__": unittest.main()
