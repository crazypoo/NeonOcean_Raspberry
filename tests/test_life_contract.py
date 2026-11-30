import copy
import unittest
from services.life_contract import validate_life_extensions, validate_life_summary

class LifeContractTests(unittest.TestCase):
    def sample(self):
        return {"companion_name":"蓝鲸","favorite":True,"environment_risk":False,
                "companion_seconds":86400,"reproductive_ready_at":3600,
                "health_history":{"damage":{"heat":5.5,"hypoxia":3},"burden":{"heat":2},"recovery":1,"last":"heat"}}
    def test_legacy(self):
        validate_life_extensions({})
    def test_current(self):
        validate_life_extensions(self.sample())
    def test_memorial(self):
        row=self.sample()
        row["age_at_death"]=31_557_600*85
        validate_life_extensions(row)
    def test_invalid_names(self):
        for name in (None,1," x","x ","a\n","a\x7f","x"*33):
            with self.subTest(name=name),self.assertRaises(ValueError):
                validate_life_extensions(dict(self.sample(),companion_name=name))
    def test_invalid_flags(self):
        for value in (1,0,"true",None):
            with self.subTest(value=value),self.assertRaises(ValueError):
                validate_life_extensions(dict(self.sample(),favorite=value))
    def test_invalid_numbers(self):
        for value in (-1,True,float("nan"),float("inf"),10**1000):
            with self.assertRaises(ValueError):
                validate_life_extensions(dict(self.sample(),companion_seconds=value))
    def test_bad_causes(self):
        for cause in ("unknown",None,[]):
            row=self.sample()
            row["health_history"]["last"]=cause
            with self.assertRaises(ValueError): validate_life_extensions(row)
    def test_bad_ledger(self):
        for key,value in (("damage",{"heat":-1}),("damage",{"alien":1}),("burden",{"cold":101}),("recovery",float("nan")),("damage",[])):
            row=self.sample()
            row["health_history"][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                validate_life_extensions(row)

class LifeSummaryTests(unittest.TestCase):
    def sample(self):
        return {"stage":"subadult","ageScale":365,"reproductionScale":30,
                "remainingLow":100,"remainingHigh":200,"referenceKind":"species_model",
                "dietStage":"juvenile_mixed"}
    def test_legacy_summary(self):
        validate_life_summary(self.sample())
    def test_current_summary(self):
        validate_life_summary(dict(self.sample(),ageEvidence="game_approximation",
            temperatureEvidence="game_approximation",dietEvidence="stage_proxy",
            stageFoodStocks=["forage","krill"],stageHuntAllowed=True))
    def test_bad_provenance(self):
        for key,value in (("ageEvidence","verified_all"),("dietEvidence","unknown"),("temperatureEvidence","exact")):
            with self.subTest(key=key),self.assertRaises(ValueError):
                validate_life_summary(dict(self.sample(),**{key:value}))
    def test_bad_stocks_and_flags(self):
        for value in (["zoo","zoo"],["unknown"],[{}],None,"zoo"):
            with self.assertRaises(ValueError): validate_life_summary(dict(self.sample(),stageFoodStocks=value))
        with self.assertRaises(ValueError): validate_life_summary(dict(self.sample(),stageHuntAllowed=1))
    def test_milk_dependency(self):
        row=dict(self.sample(),stage="juvenile",milkDependent=True,stageFoodStocks=[],stageHuntAllowed=False)
        validate_life_summary(row)
        validate_life_summary(dict(row,milkDependent=False))
        for key,value in (("milkDependent",1),("stage","adult"),("stageFoodStocks",["krill"]),("stageHuntAllowed",True)):
            with self.subTest(key=key),self.assertRaises(ValueError):
                validate_life_summary(dict(row,**{key:value}))
    def test_nursing_transition(self):
        row=dict(self.sample(),milkDependent=False,stageFoodStocks=["krill"],stageHuntAllowed=True,nursingFraction=0.5)
        validate_life_summary(row)
        validate_life_summary(dict(row,nursingFraction=0))
        for val in (-1,1.1,1,True,float("nan"),None):
            with self.subTest(value=val),self.assertRaises(ValueError):
                validate_life_summary(dict(row,nursingFraction=val))
        with self.assertRaises(ValueError):
            validate_life_summary(dict(row,stage="adult"))
        validate_life_summary(dict(row,milkDependent=True,nursingFraction=1,stageFoodStocks=[],stageHuntAllowed=False))
    def test_bad_clock_or_range(self):
        for key,value in (("ageScale",366),("reproductionScale",365),("remainingLow",300),("remainingHigh",float("inf")),("stage","larva")):
            with self.subTest(key=key),self.assertRaises(ValueError):
                validate_life_summary(dict(self.sample(),**{key:value}))

if __name__=="__main__":
    unittest.main()
