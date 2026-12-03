"""Owner-worker scheduling tests; no remote frame writes."""
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from deployment import shared_v2_delivery as delivery


class SharedDeliverySchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.runtime=Path(self.tmp.name)
        self.scope={"worldId":"world","epoch":1}
        self.worlds=SimpleNamespace(context=lambda:self.scope)
        self.endpoint=Mock()
        self.endpoint.scope=self.scope
        self.endpoint.master=self.runtime
        self.endpoint.role="source"
        self.endpoint.offer={"expiresAt":time.time()+60,"targetActivation":"a"}
        self.endpoint.pins={}
        self.endpoint.policy_guard.return_value=True
        self.endpoint.state.return_value={"phase":"waiting"}
        self.cfg={"peerAddress":"127.0.0.1","peerPort":1234,"offer":{"body":self.endpoint.offer},
                  "refundRefused":True}
        self.control={"paused":False,"revision":2}

    def step(self):
        return delivery.delivery_step(self.endpoint,self.cfg,None,{},self.runtime,self.worlds)

    def test_receipt_first_no_refund_after_delivery(self):
        self.endpoint.state.return_value={"phase":"in_transit","capsule":{"body":"committed"}}
        self.endpoint.tick.return_value={"phase":"delivered"}
        with patch.object(delivery,"advance_completed_cycle",return_value=False), patch.object(delivery.frame,"enqueue") as enqueue:
            self.assertFalse(self.step())
            self.endpoint.tick.assert_called_once()
            self.endpoint.fetch_refusal.assert_not_called()
            enqueue.assert_not_called()

    def test_refund_only_after_durable_refusal_and_same_state(self):
        state={"phase":"in_transit","capsule":{"body":"committed"}}
        self.endpoint.state.return_value=state
        self.endpoint.tick.return_value=state
        self.endpoint.fetch_refusal.return_value={"proof":"signed"}
        with patch.object(delivery,"advance_completed_cycle",return_value=False), patch.object(delivery.frame,"enqueue") as enqueue:
            self.step()
            enqueue.assert_called_once_with(self.runtime,{"kind":"refund","capsule":state["capsule"],"proof":{"proof":"signed"}})
            enqueue.reset_mock()
            self.endpoint.state.side_effect=[state,{"phase":"delivered"},{"phase":"delivered"}]
            self.step()
            enqueue.assert_not_called()

    def test_target_busy_does_not_pull_or_rotate(self):
        self.endpoint.role="target"
        (self.runtime/"v2-frame-request.json").touch()
        with patch.object(delivery,"advance_completed_cycle") as rotate:
            self.step()
            self.endpoint.tick.assert_not_called()
            rotate.assert_not_called()

    def test_expiry_clears_lease_and_schedules_cancellation_once_slot_free(self):
        self.endpoint.offer["expiresAt"]=time.time()-1
        lease=self.runtime/delivery.frame.EXPORT_LEASE
        lease.touch()
        mailbox=self.runtime/"v2-frame-request.json"
        mailbox.touch()
        with patch.object(delivery.shared_control,"read",return_value=self.control), patch.object(delivery.frame,"enqueue") as enqueue:
            self.step()
            self.assertFalse(lease.exists())
            enqueue.assert_not_called()
            mailbox.unlink()
            self.step()
            enqueue.assert_called_once_with(self.runtime,{"kind":"cancel_expired","offer":self.cfg["offer"]})
            self.endpoint.probe_admission.assert_not_called()

    def test_pending_export_renews_lease_without_fetching_snapshot(self):
        (self.runtime/"v2-frame-request.json").touch()
        self.endpoint.probe_admission.return_value={"proof":"signed"}
        pending={"kind":"export","offer":self.cfg["offer"]}
        with patch.object(delivery.shared_control,"read",return_value=self.control), \
             patch.object(delivery.frame,"read_private",return_value=pending), \
             patch.object(delivery.frame,"publish_export_lease") as publish, \
             patch.object(delivery,"queue_provisioned_export") as queue:
            self.step()
            publish.assert_called_once()
            queue.assert_not_called()

    def test_policy_revoke_clears_lease_without_peer_io(self):
        lease=self.runtime/delivery.frame.EXPORT_LEASE
        lease.touch()
        self.endpoint.policy_guard.return_value=False
        self.step()
        self.assertFalse(lease.exists())
        self.endpoint.state.assert_not_called()
        self.endpoint.probe_admission.assert_not_called()
