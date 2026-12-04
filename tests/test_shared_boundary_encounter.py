import unittest
from copy import deepcopy
from services.shared_boundary_encounter import preview
from test_shared_transfer_lab import data,snapshot,REPO,UID

OTHER="12345678-1234-4234-8234-123456789abd"

class BoundaryEncounterTests(unittest.TestCase):
    def pair(self,kind):
        a,b=data(True),data(True)
        x,y=a["world"]["creatures"][0],b["world"]["creatures"][0]
        y["uuid"]=OTHER
        b["life"]["lineage"][OTHER]=b["life"]["lineage"].pop(UID)
        b["life"]["lineage"][OTHER]["uuid"]=OTHER
        b["balance"]["bodyShadowMasses"][OTHER]=b["balance"]["bodyShadowMasses"].pop(UID)
        species=("orca","humpback_whale") if kind=="pursuit" else ("common_octopus","common_octopus")
        for d,c,s,p in ((a,x,species[0],[1240,300]),(b,y,species[1],[30,300])):
            c["spec"]["id"]=s
            c["spec"]["shape"]="octopus" if kind=="territory" else "orca" if s=="orca" else "humpback"
            c["pos"]={"$vec2":p}
            # Match the production snapshot's explicit reproductive and
            # combat readiness state; absence is not an affirmative permit.
            c.update(brooding=False,partner_uuid="",combat_recover_until=0)
            d["life"]["lineage"][c["uuid"]]["species_id"]=s
            d["ecology"]["predation_enabled"]=True
        if kind=="territory":
            b["territory"]["sites"]=[{"id":"cave_edge","owner":OTHER,"kind":"cave","pos":{"$vec2":[40,300]},"radius":80,"source":"","away_since":-1}]
        return snapshot(a,1),snapshot(b,2)

    def test_arrival_drops_stale_hunt_without_mutating_either_resident(self):
        from services.shared_boundary_encounter import arrival_rendezvous
        a,b=self.pair("pursuit")
        d=b["data"];prey=d["world"]["creatures"][0]
        prey["spec"].update(id="seal",shape="seal")
        d["life"]["lineage"][OTHER]["species_id"]="seal"
        actor=deepcopy(a["data"]["world"]["creatures"][0])
        actor.update(pos={"$vec2":[24,300]},satiety=70,action="cruise")
        offer={"id":"a"*64,"pursuitTarget":OTHER,"entrySide":"left"}
        before=deepcopy((d,actor))
        self.assertEqual(arrival_rendezvous(d,offer,actor),
            {"version":1,"kind":"pursuit","target":OTHER,"request":"a"*64,"until":d["ecology"]["clock"]+30.})
        self.assertEqual((d,actor),before)
        for changes in ({"pos":{"$vec2":[640,300]}},{"pos":{"$vec2":[30,700]}},
                        {"protected":True},{"combat_recover_until":d["ecology"]["clock"]+1},
                        {"brooding":True},{"partner_uuid":UID}):
            changed=deepcopy(d);changed["world"]["creatures"][0].update(changes)
            self.assertIsNone(arrival_rendezvous(changed,offer,actor))
        d["ecology"]["predation_enabled"]=False
        self.assertIsNone(arrival_rendezvous(d,offer,actor))

    def test_pursuit_candidate_preserves_both_heads_and_rejects_protected(self):
        a,b=self.pair("pursuit");before=deepcopy((a,b))
        p=preview(a,b,UID,OTHER,REPO,kind="pursuit",now=1001)
        self.assertTrue(p["candidate"],p["reasons"])
        self.assertEqual(p["distance"],70)
        self.assertFalse(p["ecologyWrites"]);self.assertFalse(p["damageAllowed"])
        self.assertEqual((a,b),before)
        b["data"]["world"]["creatures"][0]["protected"]=True
        with self.assertRaisesRegex(ValueError,"protected"):
            preview(a,b,UID,OTHER,REPO,kind="pursuit",now=1001)

    def test_territory_requires_existing_edge_site_owner_and_preference(self):
        a,b=self.pair("territory");before=deepcopy((a,b))
        p=preview(a,b,UID,OTHER,REPO,kind="territory",site_id="cave_edge",now=1001)
        self.assertTrue(p["candidate"],p["reasons"])
        self.assertFalse(p["territoryTransferAllowed"])
        self.assertFalse(p["handoffCandidate"]) # octopus not in the migration pilot
        self.assertEqual((a,b),before)
        b["data"]["territory"]["sites"][0]["kind"]="weed"
        p=preview(a,b,UID,OTHER,REPO,kind="territory",site_id="cave_edge",now=1001)
        self.assertIn("shelter_incompatible",p["reasons"])
        b["data"]["territory"]["sites"][0]["owner"]=""
        self.assertIn("territory_owner_unavailable",preview(a,b,UID,OTHER,REPO,kind="territory",site_id="cave_edge",now=1001)["reasons"])

    def test_wrong_edge_and_disabled_predation_never_grant_candidate(self):
        a,b=self.pair("pursuit")
        a["data"]["world"]["creatures"][0]["pos"]={"$vec2":[10,300]}
        b["data"]["ecology"]["predation_enabled"]=False
        p=preview(a,b,UID,OTHER,REPO,kind="pursuit",now=1001)
        self.assertIn("outside_facing_boundary",p["reasons"])
        self.assertIn("predation_disabled",p["reasons"])
        self.assertFalse(p["handoffCandidate"])
        with self.assertRaisesRegex(ValueError,"stale snapshot"):
            preview(a,b,UID,OTHER,REPO,kind="pursuit",now=1201)


    def test_signed_interaction_shape_and_stale_target(self):
        from services.shared_boundary_encounter import interaction, interaction_arrival
        a,b=self.pair("pursuit")
        prey=b["data"]["world"]["creatures"][0]
        prey["spec"].update(id="seal",shape="seal")
        b["data"]["life"]["lineage"][OTHER]["species_id"]="seal"
        actor=deepcopy(a["data"]["world"]["creatures"][0])
        actor.update(pos={"$vec2":[24,300]},satiety=70,action="cruise")
        value={"kind":"pursuit","target":OTHER,"actorSpecies":"orca","targetSpecies":"seal"}
        self.assertEqual(interaction(value,UID),value)
        with self.assertRaises(ValueError): interaction({**value,"damage":50},UID)
        with self.assertRaises(ValueError): interaction({**value,"target":UID},UID)
        offer={"id":"a"*64,"subject":UID,"interaction":value,"entrySide":"left",
               "descriptor":{"biome":__import__("services.shared_runtime",fromlist=["project"]).project(b,REPO,1001)[1]["biome"]}}
        before=deepcopy((b["data"],actor))
        hint=interaction_arrival(b["data"],offer,actor,REPO)
        self.assertIsNotNone(hint)
        self.assertEqual(hint["target"],OTHER)
        self.assertEqual((b["data"],actor),before)
        prey["protected"]=True
        self.assertIsNone(interaction_arrival(b["data"],offer,actor,REPO))

    def test_completed_interaction_outbox_binds_actual_actor_and_outcome(self):
        from services import background_events as events
        base={"sharedRequest":"a"*64,"sharedActor":UID,"sharedTarget":OTHER}
        for kind,uid,outcome,extra in (
            ("creature.eco.defense",UID,"defended",{"target":OTHER}),
            ("creature.social.school",UID,"school_joined",{"target":OTHER}),
            ("creature.territory.clash",UID,"territory_won",{"opponent":OTHER}),
            ("creature.territory.clash",OTHER,"territory_lost",{"opponent":UID})):
            event={**base,"type":kind,"uuid":uid,"sharedOutcome":outcome,**extra}
            raw=events.encounter_payload(event)
            self.assertIsNotNone(raw)
            self.assertEqual(events.decode_encounter(raw,kind,uid)["outcome"],outcome)
            self.assertIsNone(events.encounter_payload({**event,"sharedOutcome":"killed"}))
        self.assertIsNone(events.encounter_payload({**base,"type":"creature.territory.clash","uuid":OTHER,"opponent":OTHER,"sharedOutcome":"territory_lost"}))

    def test_regional_pinniped_selection_and_protection(self):
        from services.shared_boundary_encounter import pursuit_target
        a,b=self.pair("pursuit")
        actor=a["data"]["world"]["creatures"][0]
        actor.update(satiety=70,action="cruise")
        prey=b["data"]["world"]["creatures"][0]
        for species,expected in (("seal",OTHER),("gray_seal",OTHER),("harp_seal",OTHER),
                ("ringed_seal",None),("humpback_whale",None)):
            prey["spec"].update(id=species,shape="seal" if species!="humpback_whale" else "humpback")
            b["data"]["life"]["lineage"][OTHER]["species_id"]=species
            self.assertEqual(pursuit_target(a,b,UID,REPO,side="left",now=1001),expected,species)
        prey["spec"].update(id="gray_seal",shape="seal")
        b["data"]["life"]["lineage"][OTHER]["species_id"]="gray_seal"
        prey["protected"]=True
        self.assertIsNone(pursuit_target(a,b,UID,REPO,side="left",now=1001))

    def test_extended_thermal_profiles_match_audited_model(self):
        import json
        from services.shared_eligibility import TRANSFER_THERMAL
        profiles=json.loads((REPO/"godot/data/habitat_profile_audit_v1.json").read_text())["entries"]
        for species,bounds in TRANSFER_THERMAL.items():
            self.assertEqual(list(bounds),profiles[species]["temperatureC"],species)

    def test_pack_member_evidence_uses_own_arrival(self):
        from services import background_events as events
        event={"type":"creature.eco.shared_capture","uuid":UID,"target":OTHER,
               "sharedRequest":"c"*64,"sharedActor":UID,"sharedTarget":OTHER,"sharedOutcome":"killed"}
        raw=events.encounter_payload(event)
        self.assertIsNotNone(raw)
        self.assertEqual(events.decode_encounter(raw,event["type"],UID)["outcome"],"killed")
        self.assertIsNone(events.encounter_payload({**event,"uuid":OTHER}))
