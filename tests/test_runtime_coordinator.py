import unittest
import threading

from services.runtime_coordinator import CommandEnvelope, DueScheduler, ErrorReporter, SingleFlight


class RuntimeCoordinatorTests(unittest.TestCase):
    def test_due_scheduler_is_fair_and_backoff_is_bounded(self):
        now = [0.0]
        scheduler = DueScheduler(clock=lambda: now[0])
        scheduler.register("science", 1.0, priority=2)
        scheduler.register("mesh", 1.0, priority=2)
        self.assertEqual(scheduler.due(), ["science", "mesh"])
        scheduler.success("science")
        scheduler.success("mesh")
        now[0] = 1.0
        self.assertEqual(scheduler.due(), ["science", "mesh"])
        scheduler.failure("science", "network", now=now[0])
        self.assertGreaterEqual(scheduler.snapshot(now[0])["tasks"][0]["failures"], 1)
        scheduler.cancel("science")
        self.assertFalse(scheduler.due(now[0]))

    def test_scheduler_running_claim_prevents_duplicate_claim(self):
        scheduler = DueScheduler(clock=lambda: 10.0)
        scheduler.register("job", 5.0)
        self.assertEqual(scheduler.due(), ["job"])
        self.assertEqual(scheduler.due(), [])
        scheduler.success("job", now=10.0)
        self.assertEqual(scheduler.due(14.9), [])
        self.assertEqual(scheduler.due(15.0), ["job"])

    def test_error_reporter_is_bounded_and_aggregated(self):
        reporter = ErrorReporter(clock=lambda: 1.0, max_errors=1)
        reporter.record("mesh", "timeout", "secret\nvalue")
        reporter.record("mesh", "timeout", "again")
        reporter.record("science", "parse", "bad")
        value = reporter.snapshot()
        self.assertEqual(value["total"], 3)
        self.assertEqual(len(value["errors"]), 1)
        self.assertEqual(value["errors"][0]["code"], "parse")

    def test_command_envelope_fails_closed(self):
        value = CommandEnvelope.validate({"schemaVersion": 1, "requestId": "req-1", "op": "tick", "revision": 2}, required=True)
        self.assertEqual(value["op"], "tick")
        with self.assertRaises(ValueError):
            CommandEnvelope.validate({"schemaVersion": 2, "requestId": "req-1", "op": "tick"}, required=True)
        with self.assertRaises(ValueError):
            CommandEnvelope.validate({"schemaVersion": 1, "requestId": "bad id", "op": "tick"}, required=True)
        with self.assertRaises(ValueError):
            CommandEnvelope.validate({"schemaVersion": 1, "requestId": "req-1", "op": "tick", "payload": []}, required=True)

    def test_single_flight(self):
        flight = SingleFlight()
        self.assertTrue(flight.try_acquire("science"))
        self.assertFalse(flight.try_acquire("science"))
        self.assertTrue(flight.release("science"))
        self.assertFalse(flight.release("science"))

    def test_diagnostics_snapshot_is_safe_during_worker_errors(self):
        reporter = ErrorReporter(clock=lambda: 1.0)
        worker = threading.Thread(target=lambda: [reporter.record("science", "retry", str(i)) for i in range(256)])
        worker.start()
        while worker.is_alive():
            snapshot = reporter.snapshot()
            self.assertLessEqual(len(snapshot["errors"]), 128)
        worker.join()
        self.assertEqual(reporter.snapshot()["total"], 256)


if __name__ == "__main__":
    unittest.main()
