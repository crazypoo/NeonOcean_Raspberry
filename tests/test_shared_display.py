import copy
import json
import tempfile
import unittest
from pathlib import Path
from services import shared_display as d

A,B,C="a"*64,"b"*64,"c"*64

def screen(peer,origin,active=None,bezel=None,pixels=None):
    return {"peer":peer,"originMm":origin,"activeMm":active or [160,90],
            "bezelMm":bezel or [5,5,5,5],"pixels":pixels or [1280,720]}

def config(*rows):
    return {"version":1,"screens":list(rows)}

def topology(*peers):
    return {"regions":[{"peer":p,"compatible":True} for p in peers]}

class SharedDisplayTests(unittest.TestCase):
    def test_horizontal_and_bezel_gap(self):
        m=d.layout(config(screen(A,[0,0]),screen(B,[170,0])))
        self.assertEqual(m["edges"],[[A,B,"horizontal"]])
        a,b=m["screens"]
        self.assertAlmostEqual(b["rect"][0]-sum(a["rect"][::2]),10/340)
        self.assertAlmostEqual(a["worldUnitsPerPixel"][0],a["worldUnitsPerPixel"][1])
        self.assertEqual(d.point(a,0,0),a["rect"][:2])
        self.assertAlmostEqual(d.point(a,1280,720)[0],a["rect"][0]+a["rect"][2])
    def test_vertical_negative_and_mixed_size(self):
        rows=[screen(A,[-170,-100]),screen(B,[0,-100]),screen(C,[0,0],[80,45],[5,5,5,5],[640,360])]
        m=d.layout(config(*rows))
        self.assertIn([A,B,"horizontal"],m["edges"])
        self.assertIn([B,C,"vertical"],m["edges"])
        self.assertEqual(m,d.layout(config(*reversed(rows))))
        a,b,c=m["screens"]
        self.assertAlmostEqual(c["worldUnitsPerPixel"][0],a["worldUnitsPerPixel"][0])
    def test_exact_facing_seams_with_offset_and_wide_bezel(self):
        cfg=config(screen(B,[0,0],bezel=[5,5,80,5]),
                   screen(A,[245,20],bezel=[80,5,5,5]),
                   screen(C,[245,120]))
        view=d.preview(cfg,topology(A,B,C),B)
        result=d.seams(cfg,view)
        self.assertEqual(result["revision"],view["revision"])
        edges={(e["first"],e["second"]):e for e in result["edges"]}
        self.assertEqual(edges[(B,A)]["axis"],"horizontal")
        self.assertEqual(edges[(A,C)]["axis"],"vertical")
        self.assertNotIn((B,C),edges)
        rects={r["peer"]:r["rect"] for r in view["screens"]}
        self.assertEqual(edges[(B,A)]["span"],[max(rects[B][1],rects[A][1]),
            min(rects[B][1]+rects[B][3],rects[A][1]+rects[A][3])])
        bad=copy.deepcopy(view);bad["revision"]="f"*64
        with self.assertRaises(ValueError): d.seams(cfg,bad)
        reverse=config(*reversed(cfg["screens"]))
        self.assertEqual(d.seams(reverse,view),result)
        redacted=d.redacted_seams(result,view)
        self.assertEqual(len(redacted),2)
        self.assertEqual(redacted[0]["axis"],result["edges"][0]["axis"])
        for peer in (A,B,C): self.assertNotIn(peer,json.dumps(redacted))
        wrong=copy.deepcopy(result);wrong["edges"][0]["span"]=[0,1]
        with self.assertRaises(ValueError): d.redacted_seams(wrong,view)
        wrong=copy.deepcopy(result);wrong["edges"].append(wrong["edges"][0])
        with self.assertRaises(ValueError): d.redacted_seams(wrong,view)

    def test_touching_chassis_without_active_overlap(self):
        cfg=config(screen(A,[0,0],bezel=[5,5,5,100]),
                   screen(B,[170,100],bezel=[5,5,5,5]))
        view=d.preview(cfg,topology(A,B),A)
        self.assertEqual(d.layout(cfg)["edges"],[[A,B,"horizontal"]])
        self.assertEqual(d.seams(cfg,view)["edges"],[])

    def test_invalid_geometry(self):
        for value in (config(screen(A,[0,0]),screen(B,[169,0])),
                      config(screen(A,[0,0]),screen(B,[171,0])),
                      config(screen(A,[0,0]),screen(A,[170,0])),
                      config(screen(A,[0,0],pixels=[640,640])),
                      config(screen(A,[0,0]),screen(B,[170,100])),
                      config(screen(A,[False,0]))):
            with self.assertRaises(ValueError): d.layout(value)
        with self.assertRaises(ValueError): d.point(d.layout(config(screen(A,[0,0])))["screens"][0],float("nan"),1)
    def test_exact_authenticated_set_and_fallback(self):
        cfg=config(screen(A,[0,0]),screen(B,[170,0]))
        self.assertIsNotNone(d.preview(cfg,topology(A,B),A))
        self.assertIsNone(d.preview(cfg,topology(A),A))
        self.assertIsNone(d.preview(cfg,topology(A,B,C),A))
        t=topology(A,B);t["regions"][1]["compatible"]=False
        self.assertIsNone(d.preview(cfg,t,A))
    def test_tile_agreement_requires_all_current_authenticated_members(self):
        cfg=config(screen(A,[0,0]),screen(B,[170,0]),screen(C,[340,0]))
        view=d.preview(cfg,topology(A,B,C),A)
        revision=view["revision"];roster="e"*64
        status={"members":2,"authenticatedEndpoints":{B:{},C:{}},
                "authenticatedRosters":{B:roster,C:roster},
                "authenticatedTileRevisions":{B:revision,C:revision}}
        self.assertTrue(d.tile_agreement(view,status,roster,revision))
        for key in ("authenticatedEndpoints","authenticatedRosters","authenticatedTileRevisions"):
            missing=copy.deepcopy(status);missing[key].pop(C)
            self.assertFalse(d.tile_agreement(view,missing,roster,revision))
        mismatch=copy.deepcopy(status);mismatch["authenticatedTileRevisions"][C]="f"*64
        self.assertFalse(d.tile_agreement(view,mismatch,roster,revision))
        self.assertFalse(d.tile_agreement(view,{**status,"members":3},roster,revision))
        self.assertFalse(d.tile_agreement(view,status,roster,"f"*64))

    def test_recent_tile_presentation_is_not_calibration_alone(self):
        from services.shared_status import rendered_tile
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            scope={"worldId":"legacy","worldEpoch":2}
            status={"displayLayout":{"revision":A},"epoch":B,"controlRevision":3}
            tile={"revision":A,"managerEpoch":B,"controlRevision":3,
                  "scope":scope,"presentedAt":1000}
            health={"worldScope":scope,"frameWorldScope":scope,"timestamp":1001,
                    "displayV1":{"headless":False,"renderSuspended":False,"sharedTile":tile}}
            def write(value):
                (root/"health.json").write_text(json.dumps(value))
            write(health)
            self.assertTrue(rendered_tile(root,scope,status,1001))
            self.assertFalse(rendered_tile(root,scope,status,1004))
            for field,value in (("revision",C),("managerEpoch",C),("controlRevision",4)):
                bad=copy.deepcopy(health);bad["displayV1"]["sharedTile"][field]=value
                write(bad);self.assertFalse(rendered_tile(root,scope,status,1001))
            bad=copy.deepcopy(health);bad["displayV1"]["renderSuspended"]=True
            write(bad);self.assertFalse(rendered_tile(root,scope,status,1001))
            bad=copy.deepcopy(health);bad["displayV1"].pop("sharedTile")
            write(bad);self.assertFalse(rendered_tile(root,scope,status,1001))

    def test_private_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"layout.json"
            value=config(screen(A,[0,0]))
            p.write_text(json.dumps(value));p.chmod(0o600)
            self.assertEqual(d.read_config(p),value)
            p.chmod(0o644)
            with self.assertRaises(ValueError): d.read_config(p)
            p.chmod(0o600)
            p.write_text('{"version":1,"version":1,"screens":[]}')
            with self.assertRaises(ValueError): d.read_config(p)
            p.write_text(json.dumps(value))
            link=p.with_name("link");link.symlink_to(p)
            with self.assertRaises(OSError): d.read_config(link)

    def test_atomic_save_and_revision_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"layout.json"
            first=config(screen(A,[0,0]),screen(B,[170,0]))
            original=d.save_config(p,first,None)
            self.assertEqual(d.read_config(p),first)
            self.assertEqual(p.stat().st_mode&0o777,0o600)
            second=config(screen(A,[0,0]),screen(B,[0,100]))
            changed=d.save_config(p,second,original["revision"])
            self.assertNotEqual(changed["revision"],original["revision"])
            with self.assertRaises(ValueError): d.save_config(p,first,original["revision"])
            self.assertEqual(d.read_config(p),second)
            with self.assertRaises(ValueError): d.save_config(p,config(screen(A,[0,0]),screen(B,[1,0])),changed["revision"])
            self.assertEqual(d.read_config(p),second)
            link=p.with_name("link");link.symlink_to(p)
            with self.assertRaises(OSError): d.save_config(link,first,changed["revision"])
            self.assertEqual(d.read_config(p),second)

    def test_redacted_preview_rejects_overlap_and_unknown_local(self):
        cfg=config(screen(A,[0,0]),screen(B,[170,0]))
        raw=d.preview(cfg,topology(A,B),A)
        result=d.redacted_preview(raw)
        self.assertEqual(set(result),{"extent","screens"})
        self.assertEqual(sum(s["local"] for s in result["screens"]),1)
        self.assertNotIn(A,json.dumps(result))
        self.assertNotIn(B,json.dumps(result))
        bad=copy.deepcopy(raw);bad["localPeer"]=C
        with self.assertRaises(ValueError): d.redacted_preview(bad)
        bad=copy.deepcopy(raw);bad["screens"][1]["rect"]=bad["screens"][0]["rect"]
        with self.assertRaises(ValueError): d.redacted_preview(bad)
        bad=copy.deepcopy(raw);bad["screens"][0]["rect"][2]=float("inf")
        with self.assertRaises(ValueError): d.redacted_preview(bad)
