import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from services import shared_enrollment as enrollment, shared_tls as tls
from services import shared_trust_policy as policy, shared_transaction as tx
from services.shared_independent_release import atomic_private


class SharedEnrollmentTests(unittest.TestCase):
    def test_batch_bootstrap_consumed_bundle_cannot_restore_revoked_peer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            own=root/"own";other=root/"peer";third=root/"third"
            _,_,_,cert,_=tls.certificate(other)
            _,_,_,cert3,_=tls.certificate(third)
            policy_path=root/"policy.json";bundle=root/"bundle.json"
            enrollment.prepare(own,policy_path,bundle,"192.168.1.10","192.168.1.0/24",5000,[cert,cert3])
            self.assertTrue(enrollment.apply(own,policy_path,bundle))
            original=policy.inspect(policy_path)
            self.assertEqual(len(original["peers"]),2)
            self.assertFalse(enrollment.apply(own,policy_path,bundle))
            changed=policy.change(policy_path,original["revision"],"revoke",peer=original["peers"][0])
            self.assertFalse(enrollment.apply(own,policy_path,bundle))
            self.assertEqual(policy.inspect(policy_path),changed)
            with self.assertRaises(ValueError): enrollment.apply(other,policy_path,bundle)

    def test_interrupted_policy_publication_resumes_and_stale_bundle_rejects(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);own=root/"own"
            _,_,_,cert,_=tls.certificate(root/"peer")
            path=root/"policy.json";bundle=root/"bundle.json"
            value=enrollment.prepare(own,path,bundle,"192.168.1.10","192.168.1.0/24",5000,[cert])
            real=enrollment.atomic_private
            def fail_once(location,raw):
                if location==path: raise OSError("interrupted before policy publication")
                return real(location,raw)
            with patch.object(enrollment,"atomic_private",side_effect=fail_once):
                with self.assertRaises(OSError): enrollment.apply(own,path,bundle)
            self.assertFalse(path.exists())
            self.assertTrue(enrollment.apply(own,path,bundle))
            stale=root/"stale.json"
            atomic_private(stale,tx.canonical({**value,"port":5001}))
            with self.assertRaises(ValueError): enrollment.apply(own,path,stale)
            self.assertEqual(enrollment.policy_at(path)["port"],5000)

    def test_owner_command_collects_and_applies_only_public_peer_certificates(self):
        from services import shared_enrollment_owner as owner
        from services import lan
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);identity=root/"own";path=root/"policy"/"policy.json"
            _,_,_,cert,_=tls.certificate(root/"other")
            env={"NEONOCEAN_SHARED_OWNER_ENROLLMENT":"1",
                 "NEONOCEAN_SHARED_ENROLLMENT_ROOT":str(identity),
                 "NEONOCEAN_SHARED_ENROLLMENT_POLICY":str(path)}
            scope={"worldId":"legacy","worldEpoch":3}
            actor="public:AA:BB:CC:DD:EE:01"
            rows=[{"ifname":"wlan0","address":"02:11:22:33:44:55","flags":["UP","LOWER_UP"],
                   "addr_info":[{"family":"inet","scope":"global","local":"192.168.1.10","prefixlen":24}]}]
            info={"op":"shared_enrollment_info_v1",**scope}
            with self.assertRaises(ValueError): owner.command(info,scope,"/legacy",env,rows=rows)
            with self.assertRaises(ValueError): owner.command(info,scope,actor,{**env,"NEONOCEAN_SHARED_OBSERVATION":"0"},rows=rows)
            result=owner.command(info,scope,actor,env,rows=rows)
            self.assertIsNone(result["policyRevision"])
            self.assertIn("BEGIN CERTIFICATE",result["certificate"])
            self.assertNotIn("PRIVATE KEY",json.dumps(result))
            apply={"op":"shared_enrollment_apply_v1",**scope,"owner":result["owner"],
                   "expectedPolicyRevision":None,"certificates":[cert.read_text()]}
            self.assertTrue(owner.command(apply,scope,actor,env,rows=rows)["changed"])
            self.assertFalse(owner.command(apply,scope,actor,env,rows=rows)["changed"])
            self.assertEqual(enrollment.policy_at(path)["certificates"],[cert.read_text()])
            with self.assertRaises(ValueError): owner.command({**apply,"worldEpoch":4},scope,actor,env,rows=rows)
            with self.assertRaises(ValueError): lan.validate_request("scene",json.dumps(info).encode())
            with self.assertRaises(ValueError): lan.validate_request("scene-write",json.dumps({"requestId":"00000000-0000-4000-8000-000000000000","command":apply}).encode())


if __name__=="__main__": unittest.main()
