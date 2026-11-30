import unittest
from unittest.mock import patch
from services.liveview_budget import MediaBudget,reduced_fps

class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.row={"stale":False,"timestamp":1,"fps":30,"temperatureTenths":650,
                  "thermalLevel":0,"memoryLevel":0,"memoryAvailableKiB":512000,
                  "throttled":0,"simDebtSeconds":0,"droppedSimSeconds":0}
        self.budget=MediaBudget("/unused",lambda:self.now,lambda:dict(self.row))
        self.budget._cpu=lambda:None

    def next(self,active=False,**values):
        self.now+=2
        self.row.update(values)
        self.row["timestamp"]+=1
        return self.budget.sample(active)

    def test_baseline_and_three_distinct_slow_samples(self):
        for _ in range(5): self.next()
        self.assertEqual(self.budget.snapshot()["baselineFps"],30)
        for _ in range(2): self.assertEqual(self.next(True,fps=25),0)
        self.assertEqual(self.next(True,fps=25),1)
        self.assertEqual(reduced_fps(320,5),3)
        self.assertEqual(reduced_fps(640,10),5)
        self.assertEqual(reduced_fps(320,2),2)

    def test_thermal_pause_and_hysteresis(self):
        self.assertEqual(self.next(True,temperatureTenths=810),2)
        for _ in range(7): self.assertEqual(self.next(False,temperatureTenths=650),2)
        self.assertEqual(self.next(False),0)

    def test_historical_throttle_not_current_fault(self):
        self.assertEqual(self.next(True,throttled=0x80000),0)
        self.assertEqual(self.next(True,throttled=0x80001),2)

    def test_stale_health_fails_closed_during_viewing(self):
        self.assertEqual(self.next(False,stale=True),0)
        self.assertEqual(self.next(True,stale=True),2)

    def test_ecological_debt_reduces_media_only(self):
        for _ in range(2): self.assertEqual(self.next(True,simDebtSeconds=.4),0)
        self.assertEqual(self.next(True,simDebtSeconds=.4),1)
        self.assertEqual(self.row["simDebtSeconds"],.4)

    def test_repeated_sample_does_not_advance_hysteresis(self):
        self.next(True,temperatureTenths=750)
        for _ in range(5):
            self.now+=2
            self.assertEqual(self.budget.sample(True),0)
        self.assertEqual(self.budget.bad,1)
