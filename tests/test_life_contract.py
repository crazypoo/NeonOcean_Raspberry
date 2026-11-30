import copy
import unittest
from services.life_contract import validate_life_extensions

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

if __name__=="__main__":
    unittest.main()
