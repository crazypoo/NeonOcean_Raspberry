import unittest
from tools.ci_queue import eligible, ROUTINE


class QueuePolicyTests(unittest.TestCase):
    def setUp(self):
        self.workflow = "python-tests.yml"
        self.run = dict(id=1, status="queued", event="push", head_branch="main",
                        head_sha="old", path=".github/workflows/python-tests.yml")
        self.policy = dict(head="new", keep={9}, newest_id=2, workflow=self.workflow)

    def check(self, **updates):
        return eligible({**self.run, **updates}, **self.policy)

    def test_only_superseded_ordinary_queue_is_eligible(self):
        self.assertTrue(self.check())
        for change in ({"status": "in_progress"}, {"status": "completed"},
                       {"event": "workflow_dispatch"}, {"event": "schedule"},
                       {"head_branch": "feature"}, {"head_sha": "new"},
                       {"head_sha": None}, {"id": 2}, {"id": 9},
                       {"path": ".github/workflows/master-runtime-regression.yml"}):
            with self.subTest(change=change):
                self.assertFalse(self.check(**change))

    def test_science_and_release_are_never_eligible(self):
        for workflow in ("ecobalance-soak.yml", "ecology-resilience.yml",
                         "life-soak.yml", "master-runtime-regression.yml",
                         "software-release.yml", "software-test-release.yml",
                         "shared-poses-export.yml"):
            self.assertNotIn(workflow, ROUTINE)
            self.assertFalse(eligible({**self.run, "path": f".github/workflows/{workflow}"},
                                      **{**self.policy, "workflow": workflow}))


if __name__ == "__main__":
    unittest.main()
