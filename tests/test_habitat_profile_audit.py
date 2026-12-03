"""Offline reference audit, not a Godot execution or biological validation."""
import json
import re
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]/"godot"
def data(name):
    return json.loads((ROOT/"data"/name).read_text())
def constant(path,name):
    source=(ROOT/"core"/path).read_text()
    return json.loads(re.search(r"const "+name+r"\s*(?::=|=)\s*(\[[^\n]*\]|\{[\s\S]*?\n\})",source).group(1))
def clamp(value,lo,hi):
    return min(hi,max(lo,value))
def baseline_layer(spec,bm,profile,relaxed):
    """Independent piecewise-linear interval reference, no Godot dependency."""
    if not bm["runtime"]["surfaceAccess"] and (profile["airRequired"] or profile["lightRequired"]):
        return False
    zlo,zhi=bm["depthMeters"]
    lo,hi=max(35,spec["min_y"]),min(690,spec["max_y"])
    if "depthMeters" in profile:
        lower=max(zlo,profile["depthMeters"][0])
        upper=min(zhi,profile["depthMeters"][1])
        if upper<lower:
            return False
        lo,hi=(35+(z-zlo)/(zhi-zlo)*655 for z in (lower,upper))
    if hi<lo:
        return False
    env=bm["environment"]
    temp=sum(env["temperatureC"])/2
    salt=sum(env["salinityPSU"])/2
    def values(y):
        f=clamp((y-35)/655,0,1)
        z=zlo+(zhi-zlo)*f
        if bm["id"]=="indian_deep":
            t=clamp(temp+10.5*clamp((450-z)/250,0,1),-2,40)
        elif bm["runtime"]["surfaceAccess"]:
            t=clamp(temp+(0.5-f)*(env["temperatureC"][1]-env["temperatureC"][0])*0.25,env["temperatureC"][0]-3,env["temperatureC"][1]+3)
        else:
            t=temp
        return t,clamp(salt+(f-0.5)*(env["salinityPSU"][1]-env["salinityPSU"][0])*0.25,0,45)
    points=[lo,hi]
    knot=35+(450-zlo)/(zhi-zlo)*655
    if lo<knot<hi:
        points.append(knot)
    points.sort()
    crossings=[]
    for a,b in zip(points,points[1:]):
        av,bv=values(a),values(b)
        for i,limits in enumerate((profile["temperatureC"],profile["salinityPSU"])):
            if abs(bv[i]-av[i])<1e-9:
                continue
            for value in limits:
                ratio=(value-av[i])/(bv[i]-av[i])
                if 0<ratio<1:
                    crossings.append(a+(b-a)*ratio)
    points=sorted(points+crossings)
    points+= [(a+b)*0.5 for a,b in zip(points,points[1:])]
    return any(profile["salinityPSU"][0]-1e-6<=s<=profile["salinityPSU"][1]+1e-6 and (relaxed or profile["temperatureC"][0]-1e-6<=t<=profile["temperatureC"][1]+1e-6) for t,s in map(values,points))

class HabitatProfileAudit(unittest.TestCase):
    def test_profile_catalog_and_reference_matrix(self):
        species=data("species.json")
        rows=data("habitat_profile_audit_v1.json")["entries"]
        life=data("life_model_audit_v1.json")["entries"]
        regions=constant("food_web.gd","REGIONS")
        breathers=constant("ocean_behavior.gd","BREATHERS")
        ice=constant("regional_environment.gd","ICE_NURSERY")
        shore=constant("regional_environment.gd","SHORE_NURSERY")
        biomes=[b for b in data("ocean_catalog_v1.json")["biomes"] if b["runtime"]["ready"]]
        self.assertEqual(len(species),120)
        self.assertEqual(len(biomes),15)
        self.assertEqual(set(rows),{s["id"] for s in species})
        counts=dict(strict=0,free=0,fantasy=0)
        strict_pairs=set()
        no_recommendation=[]
        cases=0
        for spec in species:
            sid=spec["id"]
            row=rows[sid]
            self.assertEqual(row["temperatureC"],life[sid]["temperatureC"])
            lo,hi=row["temperatureC"]
            for actual,expected in zip(row["preferredTemperatureC"],[lo+(hi-lo)*0.2,hi-(hi-lo)*0.2]):
                self.assertAlmostEqual(actual,expected)
            self.assertEqual(row["activityY"],[spec["min_y"],spec["max_y"]])
            self.assertEqual(row["airRequired"],spec["shape"] in breathers)
            self.assertEqual(row["lightRequired"],spec["shape"] in ("phyto","seaweed"))
            self.assertEqual(row["nursery"],"ice" if sid in ice else "shore" if sid in shore else "water")
            self.assertEqual(row["evidence"],"game_approximation")
            recommendations=0
            for bm in biomes:
                member=sid in regions[bm["id"]]
                self.assertEqual(member,sid in bm["availableSpecies"] or sid in bm["visitorSpecies"] or sid in bm["seedPopulation"])
                fit=baseline_layer(spec,bm,row,False)
                relaxed=baseline_layer(spec,bm,row,True)
                strict=member and fit
                counts["strict"]+=strict
                if strict:
                    strict_pairs.add(sid+"/"+bm["id"])
                counts["free"]+=fit
                counts["fantasy"]+=relaxed
                self.assertTrue(not strict or fit)
                self.assertTrue(not fit or relaxed)
                if sid in bm["seedPopulation"]:
                    self.assertTrue(strict,(sid,bm["id"]))
                recommendations+=strict
                cases+=3
            if not recommendations:
                no_recommendation.append(sid)
        self.assertEqual(cases,5400)
        reference=json.loads((ROOT/"tests"/"fixtures"/"regional_admission_reference_v1.json").read_text())
        historical=reference["baselineStrictPairs"]
        additions=reference["addedStrictPairs"]
        self.assertEqual(len(historical),249)
        self.assertEqual(len(set(historical)),249)
        self.assertEqual(len(additions),7)
        self.assertFalse(set(historical)&set(additions))
        self.assertEqual(strict_pairs,set(historical)|set(additions))
        self.assertEqual(counts,reference["expectedTotals"])
        self.assertEqual(reference["expectedTotals"],dict(strict=256,free=692,fantasy=1621))
        catalog=data("ocean_catalog_v1.json")
        for pair,source in additions.items():
            sid,biome_id=pair.split("/")
            biome=next(b for b in biomes if b["id"]==biome_id)
            self.assertIn(source,biome["sourceIds"],pair)
            self.assertTrue(catalog["sources"][source].startswith("https://"),pair)
            self.assertIn(sid,regions[biome_id],pair)
        self.assertEqual(no_recommendation,[])
        coel=rows["west_indian_ocean_coelacanth"]
        self.assertEqual(coel["depthMeters"],[150,700])
        self.assertEqual(coel["depthEvidence"],"source_context")
        self.assertTrue(coel["depthSource"].startswith("https://"))
        self.assertEqual(coel["depthModel"],"reviewed_depth_projection")

if __name__=="__main__":
    unittest.main()
