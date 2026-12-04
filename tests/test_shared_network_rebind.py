import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from services import shared_network_rebind as n, shared_transaction as tx
from services.shared_independent_release import atomic_private

MAC="02:11:22:33:44:55"
POLICY={"enabled":True,"address":"192.168.1.10","network":"192.168.1.0/24","port":5000,"certificates":["retained-pin"]}


def row(address,*,name="wlan0",mac=MAC,prefix=24,up=True):
    return {"ifname":name,"address":mac,"flags":["UP","LOWER_UP"] if up else [],
            "addr_info":[{"family":"inet","scope":"global","local":address,"prefixlen":prefix}]}


class NetworkRebindTests(unittest.TestCase):
    def test_learns_exact_address_and_rebinds_without_changing_trust(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"policy.json";atomic_private(path,tx.canonical(POLICY))
            self.assertFalse(n.refresh(path,rows=[row(POLICY["address"])]))
            record=n.binding(path)
            self.assertEqual(record["interface"],"wlan0")
            self.assertEqual(record["mac"],MAC)
            self.assertTrue(n.refresh(path,rows=[row("192.168.1.20")]))
            self.assertEqual(n.shared_auto.read_policy(path)[0],{**POLICY,"address":"192.168.1.20"})
            self.assertEqual(n.binding(path),record)
            self.assertTrue(n.configured_available(path,{**POLICY,"address":"192.168.1.20"},[row("192.168.1.20")]))
            self.assertFalse(n.configured_available(path,POLICY,[row("192.168.1.20")]))

    def test_does_not_guess_interface_or_widen_network(self):
        self.assertEqual(n.select(POLICY,None,[row("192.168.1.20")]),(None,None))
        _,record=n.select(POLICY,None,[row(POLICY["address"])])
        for rows in ([],[row("192.168.2.10")],[row("192.168.1.20",prefix=16)],
                     [row("192.168.1.20",name="eth0")],[row("192.168.1.20",mac="02:aa:bb:cc:dd:ee")],
                     [row("192.168.1.20",up=False)],[row("192.168.1.20"),row("192.168.1.21")],
                     [row("192.168.1.20"),row(POLICY["address"],name="eth0")]):
            self.assertEqual(n.select(POLICY,record,rows),(None,record))
        self.assertEqual(n.select(POLICY,record,[row(POLICY["address"]),row("192.168.1.20")]),(POLICY["address"],record))

    def test_disabled_policy_not_reenabled_or_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"policy.json"
            disabled={**POLICY,"enabled":False,"certificates":[]}
            atomic_private(path,tx.canonical(disabled))
            self.assertFalse(n.refresh(path,rows=[row("192.168.1.20")]))
            self.assertEqual(n.shared_auto.read_policy(path)[0],disabled)
            self.assertIsNone(n.binding(path))
            with patch.object(n,"inventory",side_effect=AssertionError("manual topology must not probe")):
                self.assertFalse(n.refresh(path,allow=False))


if __name__=="__main__": unittest.main()
