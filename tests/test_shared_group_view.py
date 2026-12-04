import unittest
from services import shared_group_view as view, shared_group as group

A,B,C="a"*64,"b"*64,"c"*64
U,V,W=("00000000-0000-4000-8000-00000000000"+str(i) for i in (1,2,3))
S="d"*64
RV={"digest":"e"*64,"term":1,"membershipEpoch":"f"*64,"members":[A,B,C]}

def edge(a,z,uid,peer,request,local,remote):
    b={"source":a,"sourceScope":S,"actor":uid,"target":z,"targetScope":S,"victim":peer,"actorSpecies":"atlantic_herring"}
    return {"subject":uid,"peer":peer,"peerOwner":z,"peerScope":S,"species":b["actorSpecies"],
            "group":group.identity(b),"request":request,"localRank":local,"peerRank":remote,"expiresAt":1040.0}

def body(owner,rows):
    return {"owner":owner,"scope":S,"round":RV,"issuedAt":1000.0,"truncated":False,"rows":rows}

class GroupViewTests(unittest.TestCase):
    def opening(self):
        return {A:body(A,[edge(A,B,U,V,"1"*64,90,120)]),
                B:body(B,[edge(B,A,V,U,"1"*64,120,90),edge(B,C,V,W,"2"*64,120,160)]),
                C:body(C,[edge(C,B,W,V,"2"*64,160,120)])}
    def test_reciprocal_graph_and_deterministic_leader(self):
        opening=self.opening();result=view.project(opening,RV,1010)
        self.assertTrue(result["complete"]);self.assertFalse(result["writes"])
        self.assertEqual(len(result["components"]),1)
        component=result["components"][0]
        self.assertEqual((component["members"],component["owners"],component["leader"]),(3,3,W))
        self.assertEqual(result,view.project(dict(reversed(list(opening.items()))),RV,1010))
    def test_routes_use_reciprocal_path_to_global_leader(self):
        result=view.project(self.opening(),RV,1010)
        routes={row["subject"]:row for row in result["routes"]}
        self.assertEqual(routes[U]["peer"],V)
        self.assertEqual(routes[V]["peer"],W)
        self.assertEqual(routes[W]["peer"],V)
        self.assertTrue(all(row["leader"]==W for row in routes.values()))
        self.assertEqual(routes[U]["request"],"1"*64)
    def test_missing_expired_and_conflicting_receipt(self):
        opening=self.opening();opening.pop(C)
        result=view.project(opening,RV,1010)
        self.assertFalse(result["complete"]);self.assertEqual(result["components"][0]["leader"],V)
        opening=self.opening();opening[C]["rows"][0]["request"]="3"*64
        self.assertEqual(view.project(opening,RV,1010)["components"][0]["members"],2)
        self.assertEqual(view.project(self.opening(),RV,1041)["components"],[])
    def test_duplicate_uuid_conflict_fails_closed(self):
        opening=self.opening()
        opening[C]["rows"]=[edge(C,B,U,V,"2"*64,160,120)]
        opening[B]["rows"][1]=edge(B,C,V,U,"2"*64,120,160)
        result=view.project(opening,RV,1010)
        self.assertFalse(result["consistent"])
        self.assertEqual(result["components"],[])
    def test_truncated_is_not_complete(self):
        opening=self.opening();opening[B]["truncated"]=True
        self.assertFalse(view.project(opening,RV,1010)["complete"])

if __name__=="__main__": unittest.main()
