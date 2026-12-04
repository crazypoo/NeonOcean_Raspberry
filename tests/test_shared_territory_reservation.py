import unittest
from copy import deepcopy
from services import shared_territory_contact as t

A="a"*64;B="b"*64;S="c"*64;D="d"*64;R="e"*64;T="f"*64
U="00000000-0000-4000-8000-000000000001"
V="00000000-0000-4000-8000-000000000002"

class ReservedTerritoryTests(unittest.TestCase):
    def opening(self):
        lease={"version":2,"request":R,"device":A,"subject":U,"sourceScope":S,"targetScope":D,
               "defender":V,"species":"octopus","until":160.0,"expiresAt":1060.0}
        site={"id":"cave1","owner":"","kind":"cave","pos":{"$vec2":[40,300]},"radius":80,"remoteLease":lease}
        actor={"uuid":U,"spec":{"id":"octopus","shape":"octopus"},"pos":{"$vec2":[24,300]}}
        data={"life":{"mode":"natural"},"balance":{"boundaryMode":"open"},"ecology":{"environment_enabled":True,"territory_enabled":True},
              "territory":{"clock":101.0,"sites":[site],"contests":{}},"world":{"creatures":[]}}
        return data,actor
    def test_paid_reservation_exact_import(self):
        data,actor=self.opening()
        value=t.claim_candidate(data,actor,"left",1001.0)
        self.assertIsNotNone(value)
        offer={"id":T,"interaction":value,"source":A,"target":B,"targetScope":D,"subject":U}
        self.assertTrue(t.offer_binding(data,offer,S))
        self.assertFalse(t.offer_binding(data,offer,"0"*64))
        marker=t.arrival_claim(data,offer,S)
        self.assertEqual(marker["transfer"],T)
        after=deepcopy(data);after["world"]["creatures"]=[{**actor,"sharedTerritoryClaim":marker}]
        with self.assertRaises(ValueError): t.validate_claims(data,after,None)
        event={"kind":"import","subject":U,"capsule":{"body":{"offer":{"body":offer},"sourceScope":S}}}
        t.validate_claims(data,after,event)
        after["world"]["creatures"][0]["sharedTerritoryClaim"]["transfer"]="1"*64
        with self.assertRaises(ValueError): t.validate_claims(data,after,event)
    def test_expiry_scope_or_occupied_site(self):
        data,actor=self.opening()
        self.assertIsNone(t.claim_candidate(data,actor,"left",1060.0))
        self.assertIsNone(t.claim_candidate(data,actor,"right",1001.0))
        data["territory"]["sites"][0]["owner"]=V
        self.assertIsNone(t.claim_candidate(data,actor,"left",1001.0))

if __name__=="__main__": unittest.main()
