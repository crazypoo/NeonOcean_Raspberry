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
    if not bm["runtime"]["surfaceAccess"] and (profile["airRequired"] or profile["lightRequired"]):
        return False
    lo,hi=max(35,spec["min_y"]),min(690,spec["max_y"])
    if hi<lo:
        return False
    env=bm["environment"]
    temp=sum(env["temperatureC"])/2
    salt=sum(env["salinityPSU"])/2
    for i in range(9):
        f=clamp((lo+(hi-lo)*i/8-35)/655,0,1)
        local_temp=clamp(temp+(0.5-f)*(env["temperatureC"][1]-env["temperatureC"][0])*0.25,env["temperatureC"][0]-3,env["temperatureC"][1]+3) if bm["runtime"]["surfaceAccess"] else temp
        local_salt=clamp(salt+(f-0.5)*(env["salinityPSU"][1]-env["salinityPSU"][0])*0.25,0,45)
        if profile["salinityPSU"][0]<=local_salt<=profile["salinityPSU"][1] and (relaxed or profile["temperatureC"][0]<=local_temp<=profile["temperatureC"][1]):
            return True
    return False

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
        self.assertEqual(counts,dict(strict=248,free=692,fantasy=1628))
        # Explicitly preserve the known catalog/temperature mismatch; no fake recommendation.
        self.assertEqual(no_recommendation,["west_indian_ocean_coelacanth"])

if __name__=="__main__":
    unittest.main()
